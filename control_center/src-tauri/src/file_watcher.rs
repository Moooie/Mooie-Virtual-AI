//! Optional Developer Auto-Reload watcher for `.py` source files (off by default, 1.2s debounce).

use std::collections::HashSet;
use std::path::{Component, Path, PathBuf};
use std::sync::mpsc::{self, RecvTimeoutError};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

use notify::{Event, EventKind, RecommendedWatcher, RecursiveMode, Watcher};
use serde::{Deserialize, Serialize};

use crate::process_manager::{ProcessManager, ServiceId};

const DEBOUNCE_DURATION: Duration = Duration::from_millis(1200);

const IGNORED_DIRS: &[&str] = &[
    ".venv",
    "__pycache__",
    "database",
    "storage",
    "tests",
    ".git",
    "control_center",
    "node_modules",
    ".cargo_cache",
    ".npm_cache",
    ".playwright_browsers",
    ".browser_profile",
    ".browser_cache",
    "desktop_pet_unity",
];

#[derive(Debug, Clone, Default, Serialize, Deserialize, PartialEq, Eq)]
pub struct DevWatcherConfig {
    pub enabled: bool,
    pub server: bool,
    pub game_watcher: bool,
    pub discord_bot: bool,
}

impl DevWatcherConfig {
    pub fn allows(&self, service: ServiceId) -> bool {
        if !self.enabled {
            return false;
        }
        match service {
            ServiceId::Server => self.server,
            ServiceId::GameWatcher => self.game_watcher,
            ServiceId::DiscordBot => self.discord_bot,
            ServiceId::DesktopPet => false,
        }
    }

    fn any_service_enabled(&self) -> bool {
        self.enabled && (self.server || self.game_watcher || self.discord_bot)
    }
}

/// Maps a changed path under `workspace_root` to the Mooie service(s) affected.
/// Only `.py` files outside ignored directories trigger reloads.
pub fn classify_changed_py_path(workspace_root: &Path, path: &Path) -> Vec<ServiceId> {
    let is_py = path
        .extension()
        .and_then(|e| e.to_str())
        .map(|e| e.eq_ignore_ascii_case("py"))
        .unwrap_or(false);
    if !is_py {
        return Vec::new();
    }

    let rel = match path.strip_prefix(workspace_root) {
        Ok(r) => r,
        Err(_) => return Vec::new(),
    };

    let mut parts: Vec<String> = Vec::new();
    for comp in rel.components() {
        if let Component::Normal(os_str) = comp {
            let s = os_str.to_string_lossy().to_ascii_lowercase();
            if IGNORED_DIRS.iter().any(|ignored| *ignored == s) {
                return Vec::new();
            }
            parts.push(s);
        }
    }

    if parts.is_empty() {
        return Vec::new();
    }

    match parts[0].as_str() {
        "server.py" if parts.len() == 1 => vec![ServiceId::Server],
        "modules" => vec![ServiceId::Server, ServiceId::GameWatcher],
        "skills" => vec![ServiceId::Server],
        "game_watcher" => vec![ServiceId::GameWatcher],
        "discord_bot.py" if parts.len() == 1 => vec![ServiceId::DiscordBot],
        _ => Vec::new(),
    }
}

struct ActiveWatcher {
    _watcher: RecommendedWatcher,
    stop_tx: mpsc::Sender<WatcherSignal>,
}

enum WatcherSignal {
    Changed(Vec<PathBuf>),
    Stop,
}

pub struct FileWatcherManager {
    workspace_root: PathBuf,
    process_manager: Arc<ProcessManager>,
    config: Arc<Mutex<DevWatcherConfig>>,
    active: Mutex<Option<ActiveWatcher>>,
}

impl FileWatcherManager {
    pub fn new(
        workspace_root: PathBuf,
        process_manager: Arc<ProcessManager>,
        initial_config: DevWatcherConfig,
    ) -> Self {
        let mgr = Self {
            workspace_root,
            process_manager,
            config: Arc::new(Mutex::new(initial_config.clone())),
            active: Mutex::new(None),
        };
        if initial_config.any_service_enabled() {
            let _ = mgr.start_watcher();
        }
        mgr
    }

    pub fn get_config(&self) -> DevWatcherConfig {
        self.config
            .lock()
            .map(|g| g.clone())
            .unwrap_or_default()
    }

    pub fn update_config(&self, next: DevWatcherConfig) -> Result<(), String> {
        let should_run = next.any_service_enabled();
        if let Ok(mut cfg) = self.config.lock() {
            *cfg = next;
        }

        if should_run {
            let already_active = self
                .active
                .lock()
                .map(|g| g.is_some())
                .unwrap_or(false);
            if !already_active {
                self.start_watcher()?;
            }
        } else {
            self.stop_watcher();
        }
        Ok(())
    }

    pub fn stop_watcher(&self) {
        if let Ok(mut guard) = self.active.lock() {
            if let Some(active) = guard.take() {
                let _ = active.stop_tx.send(WatcherSignal::Stop);
            }
        }
    }

    fn start_watcher(&self) -> Result<(), String> {
        let (tx, rx) = mpsc::channel::<WatcherSignal>();
        let event_tx = tx.clone();

        let mut watcher = notify::recommended_watcher(move |res: notify::Result<Event>| {
            if let Ok(event) = res {
                let relevant_kind = matches!(
                    event.kind,
                    EventKind::Modify(_) | EventKind::Create(_) | EventKind::Remove(_)
                );
                if relevant_kind && !event.paths.is_empty() {
                    let _ = event_tx.send(WatcherSignal::Changed(event.paths));
                }
            }
        })
        .map_err(|e| format!("Gagal menginisialisasi file watcher: {}", e))?;

        watcher
            .watch(&self.workspace_root, RecursiveMode::Recursive)
            .map_err(|e| format!("Gagal memantau folder workspace: {}", e))?;

        let workspace_root = self.workspace_root.clone();
        let pm = Arc::clone(&self.process_manager);
        let cfg_arc = Arc::clone(&self.config);

        thread::spawn(move || {
            let mut pending: HashSet<ServiceId> = HashSet::new();
            let mut last_change: Option<Instant> = None;

            loop {
                let wait = match last_change {
                    Some(ts) => DEBOUNCE_DURATION.saturating_sub(ts.elapsed()),
                    None => Duration::from_secs(60),
                };

                match rx.recv_timeout(wait) {
                    Ok(WatcherSignal::Stop) => break,
                    Ok(WatcherSignal::Changed(paths)) => {
                        let cfg = cfg_arc.lock().map(|g| g.clone()).unwrap_or_default();
                        let mut matched_any = false;
                        for path in paths {
                            for svc in classify_changed_py_path(&workspace_root, &path) {
                                if cfg.allows(svc) {
                                    pending.insert(svc);
                                    matched_any = true;
                                }
                            }
                        }
                        if matched_any {
                            last_change = Some(Instant::now());
                        }
                    }
                    Err(RecvTimeoutError::Timeout) => {
                        if let Some(ts) = last_change {
                            if ts.elapsed() >= DEBOUNCE_DURATION && !pending.is_empty() {
                                let cfg = cfg_arc.lock().map(|g| g.clone()).unwrap_or_default();
                                let to_restart: Vec<ServiceId> = pending.drain().collect();
                                last_change = None;

                                for svc in to_restart {
                                    if cfg.allows(svc) && pm.is_service_watch_reloadable(svc) {
                                        let pm_clone = Arc::clone(&pm);
                                        thread::spawn(move || {
                                            pm_clone.push_log(
                                                svc.as_str(),
                                                "stdout",
                                                "[DevWatcher] Perubahan file .py terdeteksi, melakukan auto-reload...".to_string(),
                                            );
                                            let _ = pm_clone.restart_service(svc);
                                        });
                                    }
                                }
                            }
                        }
                    }
                    Err(RecvTimeoutError::Disconnected) => break,
                }
            }
        });

        if let Ok(mut guard) = self.active.lock() {
            *guard = Some(ActiveWatcher {
                _watcher: watcher,
                stop_tx: tx,
            });
        }

        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn routes_python_file_changes_to_correct_services() {
        let root = Path::new("repo_root");
        assert_eq!(
            classify_changed_py_path(root, &root.join("server.py")),
            vec![ServiceId::Server]
        );
        assert_eq!(
            classify_changed_py_path(root, &root.join("modules").join("config.py")),
            vec![ServiceId::Server, ServiceId::GameWatcher]
        );
        assert_eq!(
            classify_changed_py_path(root, &root.join("skills").join("backup.py")),
            vec![ServiceId::Server]
        );
        assert_eq!(
            classify_changed_py_path(root, &root.join("game_watcher").join("local_api.py")),
            vec![ServiceId::GameWatcher]
        );
        assert_eq!(
            classify_changed_py_path(root, &root.join("discord_bot.py")),
            vec![ServiceId::DiscordBot]
        );
    }

    #[test]
    fn ignores_non_py_and_excluded_directories() {
        let root = Path::new("repo_root");
        assert!(classify_changed_py_path(root, &root.join("README.md")).is_empty());
        assert!(classify_changed_py_path(root, &root.join(".env")).is_empty());
        assert!(classify_changed_py_path(root, &root.join(".venv").join("lib.py")).is_empty());
        assert!(classify_changed_py_path(root, &root.join("modules").join("__pycache__").join("a.py")).is_empty());
        assert!(classify_changed_py_path(root, &root.join("tests").join("test_foo.py")).is_empty());
        assert!(classify_changed_py_path(root, &root.join("database").join("mig.py")).is_empty());
        assert!(classify_changed_py_path(root, &root.join("storage").join("x.py")).is_empty());
        assert!(classify_changed_py_path(root, &root.join(".git").join("hook.py")).is_empty());
        assert!(classify_changed_py_path(root, &root.join("control_center").join("a.py")).is_empty());
    }

    #[test]
    fn default_dev_watcher_config_is_all_false() {
        let cfg = DevWatcherConfig::default();
        assert!(!cfg.enabled);
        assert!(!cfg.server);
        assert!(!cfg.game_watcher);
        assert!(!cfg.discord_bot);
    }
}
