//! Windows process supervisor for the 4 Mooie services and Desktop Pet Tauri rebuilds.
//!
//! Guarantees:
//! - Does NOT auto-start any service on initialization.
//! - Assigns every spawned process to the Windows Job Object (`KILL_ON_JOB_CLOSE`).
//! - Uses `CREATE_NO_WINDOW`, Drive-D env paths, and removes `__COMPAT_LAYER` & `ELECTRON_RUN_AS_NODE`.
//! - Streams stdout/stderr into a 2,000-line per-service ring buffer and emits Tauri `service-log` events.

use std::collections::{HashMap, HashSet, VecDeque};
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

#[cfg(windows)]
use std::os::windows::process::CommandExt;

use serde::{Deserialize, Serialize};
use sysinfo::{Pid, ProcessRefreshKind, ProcessesToUpdate, System, UpdateKind};
use tauri::{AppHandle, Emitter};

use crate::bridge_client;
use crate::env_store;
use crate::win_job::JobGuard;

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x08000000;

const LOG_BUFFER_LIMIT: usize = 2000;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ServiceId {
    Server,
    DesktopPet,
    GameWatcher,
    DiscordBot,
}

impl ServiceId {
    pub const ALL: [ServiceId; 4] = [
        ServiceId::Server,
        ServiceId::DesktopPet,
        ServiceId::GameWatcher,
        ServiceId::DiscordBot,
    ];

    pub fn as_str(&self) -> &'static str {
        match self {
            ServiceId::Server => "server",
            ServiceId::DesktopPet => "desktop_pet",
            ServiceId::GameWatcher => "game_watcher",
            ServiceId::DiscordBot => "discord_bot",
        }
    }

    pub fn label(&self) -> &'static str {
        match self {
            ServiceId::Server => "Mooie Server",
            ServiceId::DesktopPet => "Desktop Pet",
            ServiceId::GameWatcher => "Game Watcher",
            ServiceId::DiscordBot => "Discord Bot",
        }
    }

    pub fn port(&self) -> Option<u16> {
        match self {
            ServiceId::Server => Some(8000),
            ServiceId::DesktopPet => None,
            ServiceId::GameWatcher => Some(8001),
            ServiceId::DiscordBot => None,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ServiceStatus {
    Stopped,
    Starting,
    Running,
    Restarting,
    Crashed,
}

#[derive(Debug, Clone, Serialize)]
pub struct ServiceSnapshot {
    pub id: ServiceId,
    pub label: String,
    pub status: ServiceStatus,
    pub pid: Option<u32>,
    pub uptime_secs: u64,
    pub memory_mb: f64,
    pub port: Option<u16>,
    pub last_exit_code: Option<i32>,
}

#[derive(Debug, Clone, Serialize)]
pub struct LogEntry {
    pub service: String,
    pub stream: String,
    pub line: String,
    pub ts_ms: u64,
    pub level: String,
}

struct ServiceSlot {
    status: ServiceStatus,
    pid: Option<u32>,
    started_at: Option<Instant>,
    memory_mb: f64,
    last_exit_code: Option<i32>,
    stop_requested: bool,
    generation: u64,
}

impl Default for ServiceSlot {
    fn default() -> Self {
        Self {
            status: ServiceStatus::Stopped,
            pid: None,
            started_at: None,
            memory_mb: 0.0,
            last_exit_code: None,
            stop_requested: false,
            generation: 0,
        }
    }
}

struct LogStore {
    buffers: HashMap<String, VecDeque<(u64, LogEntry)>>,
}

impl LogStore {
    fn new() -> Self {
        let mut buffers = HashMap::new();
        for key in ["server", "desktop_pet", "game_watcher", "discord_bot", "build"] {
            buffers.insert(key.to_string(), VecDeque::with_capacity(256));
        }
        Self { buffers }
    }

    fn push(&mut self, seq: u64, entry: LogEntry) {
        let buf = self
            .buffers
            .entry(entry.service.clone())
            .or_insert_with(|| VecDeque::with_capacity(256));
        if buf.len() >= LOG_BUFFER_LIMIT {
            buf.pop_front();
        }
        buf.push_back((seq, entry));
    }

    fn get(&self, id: Option<&str>, limit: Option<usize>) -> Vec<LogEntry> {
        let max_rows = limit.unwrap_or(LOG_BUFFER_LIMIT);
        if max_rows == 0 {
            return Vec::new();
        }

        let target = id.map(|s| s.trim()).filter(|s| !s.is_empty() && *s != "all");
        match target {
            Some(svc) => {
                if let Some(buf) = self.buffers.get(svc) {
                    let skip = buf.len().saturating_sub(max_rows);
                    buf.iter().skip(skip).map(|(_, e)| e.clone()).collect()
                } else {
                    Vec::new()
                }
            }
            None => {
                let mut combined: Vec<(u64, LogEntry)> = self
                    .buffers
                    .values()
                    .flat_map(|buf| buf.iter().cloned())
                    .collect();
                combined.sort_by_key(|(seq, _)| *seq);
                let skip = combined.len().saturating_sub(max_rows);
                combined.into_iter().skip(skip).map(|(_, e)| e).collect()
            }
        }
    }

    fn clear(&mut self, id: Option<&str>) {
        let target = id.map(|s| s.trim()).filter(|s| !s.is_empty() && *s != "all");
        match target {
            Some(svc) => {
                if let Some(buf) = self.buffers.get_mut(svc) {
                    buf.clear();
                }
            }
            None => {
                for buf in self.buffers.values_mut() {
                    buf.clear();
                }
            }
        }
    }
}

pub struct ProcessManager {
    workspace_root: PathBuf,
    job_guard: Option<JobGuard>,
    slots: Mutex<HashMap<ServiceId, ServiceSlot>>,
    logs: Mutex<LogStore>,
    log_seq: AtomicU64,
    pet_runtime: Mutex<String>,
    build_in_progress: AtomicBool,
    app_handle: Mutex<Option<AppHandle>>,
    secret_values: Mutex<Vec<String>>,
}

/// Walks up from `exe_path.parent()` until a directory containing `server.py` is found.
pub fn resolve_workspace_root_from_exe(exe_path: &Path) -> Option<PathBuf> {
    let mut dir = exe_path.parent();
    for _ in 0..8 {
        if let Some(d) = dir {
            if d.join("server.py").is_file() {
                return Some(d.to_path_buf());
            }
            dir = d.parent();
        } else {
            break;
        }
    }
    None
}

/// Resolves the Mooie repository root by walking up from the executable directory
/// until a directory containing `server.py` is found (fallback: `current_dir`).
pub fn resolve_workspace_root() -> PathBuf {
    if let Ok(exe) = std::env::current_exe() {
        if let Some(root) = resolve_workspace_root_from_exe(&exe) {
            return root;
        }
    }

    if let Ok(cwd) = std::env::current_dir() {
        let mut dir: Option<&Path> = Some(cwd.as_path());
        for _ in 0..5 {
            if let Some(d) = dir {
                if d.join("server.py").is_file() {
                    return d.to_path_buf();
                }
                dir = d.parent();
            } else {
                break;
            }
        }
        return cwd;
    }

    PathBuf::from(".")
}

pub fn classify_log_level(line: &str) -> &'static str {
    let lower = line.to_ascii_lowercase();
    if lower.contains("error") || lower.contains("traceback") || lower.contains("exception") {
        "error"
    } else if lower.contains("warn") {
        "warn"
    } else {
        "info"
    }
}

pub fn parse_listening_pids(netstat_output: &str, port: u16, self_pid: u32) -> Vec<u32> {
    let port_str = port.to_string();
    let mut seen = HashSet::new();
    let mut pids = Vec::new();

    for line in netstat_output.lines() {
        let parts: Vec<&str> = line.split_whitespace().collect();
        if parts.len() < 5 {
            continue;
        }
        if !parts[0].eq_ignore_ascii_case("TCP") {
            continue;
        }
        if !parts[3].eq_ignore_ascii_case("LISTENING") {
            continue;
        }
        if let Some((_, local_port)) = parts[1].rsplit_once(':') {
            if local_port == port_str {
                if let Ok(pid) = parts[4].parse::<u32>() {
                    if pid != 0 && pid != self_pid && seen.insert(pid) {
                        pids.push(pid);
                    }
                }
            }
        }
    }

    pids
}

fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis() as u64)
        .unwrap_or(0)
}

fn new_hidden_command(program: &Path) -> Command {
    let mut cmd = Command::new(program);
    #[cfg(windows)]
    {
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
}

fn is_token_char(b: u8) -> bool {
    b.is_ascii_alphanumeric() || matches!(b, b'_' | b'-' | b'.')
}

fn mask_prefixed_tokens(input: &str, prefix: &str, min_suffix_len: usize) -> String {
    let bytes = input.as_bytes();
    let p_bytes = prefix.as_bytes();
    let mut out = String::with_capacity(input.len());
    let mut i = 0;

    while i < bytes.len() {
        let at_boundary = i == 0 || !bytes[i - 1].is_ascii_alphanumeric();
        if at_boundary && bytes[i..].starts_with(p_bytes) {
            let suffix_start = i + p_bytes.len();
            let mut j = suffix_start;
            while j < bytes.len() && is_token_char(bytes[j]) {
                j += 1;
            }
            if j - suffix_start >= min_suffix_len {
                out.push_str("[REDACTED]");
                i = j;
                continue;
            }
        }
        let ch = input[i..].chars().next().unwrap();
        out.push(ch);
        i += ch.len_utf8();
    }
    out
}

fn mask_bearer_tokens(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out = String::with_capacity(input.len());
    let mut i = 0;

    while i < bytes.len() {
        let at_boundary = i == 0 || !bytes[i - 1].is_ascii_alphanumeric();
        if at_boundary
            && i + 7 <= bytes.len()
            && bytes[i..i + 6].eq_ignore_ascii_case(b"bearer")
            && bytes[i + 6].is_ascii_whitespace()
        {
            let mut tok_start = i + 6;
            while tok_start < bytes.len() && bytes[tok_start].is_ascii_whitespace() {
                tok_start += 1;
            }
            let mut tok_end = tok_start;
            while tok_end < bytes.len()
                && !bytes[tok_end].is_ascii_whitespace()
                && !matches!(bytes[tok_end], b'"' | b'\'' | b',' | b')' | b']' | b'}')
            {
                tok_end += 1;
            }
            if tok_end - tok_start >= 4 {
                out.push_str(&input[i..tok_start]);
                out.push_str("[REDACTED]");
                i = tok_end;
                continue;
            }
        }
        let ch = input[i..].chars().next().unwrap();
        out.push(ch);
        i += ch.len_utf8();
    }
    out
}

/// Redacts exact configured secret values (len >= 8) and common token patterns (`Bearer ...`, `sk-...`, `gsk_...`).
pub fn redact_secrets(line: &str, secret_values: &[String]) -> String {
    let mut redacted = line.to_string();
    for secret in secret_values {
        if secret.len() >= 8 && redacted.contains(secret.as_str()) {
            redacted = redacted.replace(secret.as_str(), "[REDACTED]");
        }
    }
    redacted = mask_bearer_tokens(&redacted);
    redacted = mask_prefixed_tokens(&redacted, "sk-", 8);
    redacted = mask_prefixed_tokens(&redacted, "gsk_", 8);
    redacted
}

fn load_configured_secrets(workspace_root: &Path) -> Vec<String> {
    let mut secrets = Vec::new();
    for &key in env_store::SECRET_KEYS {
        if let Ok(val) = env_store::reveal_secret_from_dir(workspace_root, key) {
            let trimmed = val.trim();
            if trimmed.len() >= 8 {
                secrets.push(trimmed.to_string());
            }
        }
    }
    secrets.sort_by_key(|s| std::cmp::Reverse(s.len()));
    secrets.dedup();
    secrets
}

#[cfg(windows)]
fn system32_exe(exe_name: &str) -> PathBuf {
    let sys_root = std::env::var_os("SystemRoot")
        .filter(|v| !v.is_empty())
        .unwrap_or_else(|| std::ffi::OsString::from(r"C:\Windows"));
    PathBuf::from(sys_root).join("System32").join(exe_name)
}

/// Checks whether a process matches a Python interpreter running the expected Mooie service script.
pub fn is_mooie_service_process(proc_name: &str, cmd_args: &[String], expected_script: &str) -> bool {
    let name_lower = proc_name.to_ascii_lowercase();
    let is_python = matches!(
        name_lower.as_str(),
        "python.exe" | "pythonw.exe" | "python" | "python3"
    );
    if !is_python {
        return false;
    }
    let expected_lower = expected_script.to_ascii_lowercase();
    let suffix = format!("/{}", expected_lower);
    cmd_args.iter().any(|arg| {
        let norm = arg.replace('\\', "/").to_ascii_lowercase();
        norm == expected_lower || norm.ends_with(&suffix)
    })
}

fn kill_pid_tree(pid: u32) {
    #[cfg(windows)]
    {
        let mut cmd = Command::new(system32_exe("taskkill.exe"));
        cmd.args(["/PID", &pid.to_string(), "/T", "/F"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW);
        let _ = cmd.status();
    }
    #[cfg(not(windows))]
    {
        let _ = pid;
    }
}

fn kill_stale_port_listeners(port: u16, expected_script: &str) {
    #[cfg(windows)]
    {
        let mut cmd = Command::new(system32_exe("netstat.exe"));
        cmd.args(["-ano"])
            .stdin(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW);
        if let Ok(output) = cmd.output() {
            let stdout = String::from_utf8_lossy(&output.stdout);
            let pids = parse_listening_pids(&stdout, port, std::process::id());
            if pids.is_empty() {
                return;
            }
            let mut sys = System::new();
            let refresh_kind = ProcessRefreshKind::nothing()
                .with_cmd(UpdateKind::Always)
                .with_exe(UpdateKind::Always);
            sys.refresh_processes_specifics(ProcessesToUpdate::All, true, refresh_kind);

            for pid in pids {
                if let Some(proc_info) = sys.process(Pid::from_u32(pid)) {
                    let proc_name = proc_info.name().to_string_lossy().into_owned();
                    let cmd_args: Vec<String> = proc_info
                        .cmd()
                        .iter()
                        .map(|s| s.to_string_lossy().into_owned())
                        .collect();
                    if is_mooie_service_process(&proc_name, &cmd_args, expected_script) {
                        kill_pid_tree(pid);
                    }
                }
            }
        }
    }
    #[cfg(not(windows))]
    {
        let _ = (port, expected_script);
    }
}

fn kill_stale_desktop_pet() {
    #[cfg(windows)]
    {
        let mut cmd = Command::new(system32_exe("taskkill.exe"));
        cmd.args(["/F", "/IM", "mooie-desktop-pet.exe"])
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .creation_flags(CREATE_NO_WINDOW);
        let _ = cmd.status();
    }
}

/// Computes total memory (bytes) of `root_pid` and all its descendant processes.
fn compute_subtree_memory_bytes(sys: &System, root_pid: u32) -> Option<u64> {
    let root = Pid::from_u32(root_pid);
    if sys.process(root).is_none() {
        return None;
    }

    let mut children_by_parent: HashMap<Pid, Vec<Pid>> = HashMap::new();
    for (pid, proc_info) in sys.processes() {
        if let Some(parent) = proc_info.parent() {
            children_by_parent.entry(parent).or_default().push(*pid);
        }
    }

    let mut visited = HashSet::new();
    let mut stack = vec![root];
    let mut total_bytes: u64 = 0;

    while let Some(pid) = stack.pop() {
        if !visited.insert(pid) {
            continue;
        }
        if let Some(proc_info) = sys.process(pid) {
            total_bytes = total_bytes.saturating_add(proc_info.memory());
        }
        if let Some(kids) = children_by_parent.get(&pid) {
            stack.extend(kids.iter().copied());
        }
    }

    Some(total_bytes)
}

impl ProcessManager {
    pub fn new(initial_pet_runtime: String) -> Arc<Self> {
        let workspace_root = resolve_workspace_root();
        let job_guard = match JobGuard::new() {
            Ok(g) => Some(g),
            Err(err) => {
                eprintln!("[JobGuard] {}", err);
                None
            }
        };

        let mut slots = HashMap::new();
        for id in ServiceId::ALL {
            slots.insert(id, ServiceSlot::default());
        }

        let normalized_runtime = if initial_pet_runtime == "electron" {
            "electron".to_string()
        } else {
            "tauri".to_string()
        };

        let secret_values = load_configured_secrets(&workspace_root);

        Arc::new(Self {
            workspace_root,
            job_guard,
            slots: Mutex::new(slots),
            logs: Mutex::new(LogStore::new()),
            log_seq: AtomicU64::new(1),
            pet_runtime: Mutex::new(normalized_runtime),
            build_in_progress: AtomicBool::new(false),
            app_handle: Mutex::new(None),
            secret_values: Mutex::new(secret_values),
        })
    }

    pub fn refresh_redacted_secrets(&self) {
        let updated = load_configured_secrets(&self.workspace_root);
        if let Ok(mut guard) = self.secret_values.lock() {
            *guard = updated;
        }
    }

    fn redact_log_line(&self, line: &str) -> String {
        let secrets = self
            .secret_values
            .lock()
            .map(|g| g.clone())
            .unwrap_or_default();
        redact_secrets(line, &secrets)
    }

    pub fn attach_app_handle(self: &Arc<Self>, handle: AppHandle) {
        if let Ok(mut guard) = self.app_handle.lock() {
            *guard = Some(handle);
        }
        self.start_metrics_loop();
    }

    pub fn workspace_root(&self) -> &Path {
        &self.workspace_root
    }

    pub fn set_pet_runtime(&self, runtime: &str) -> Result<(), String> {
        if runtime != "tauri" && runtime != "electron" {
            return Err("Runtime Desktop Pet harus 'tauri' atau 'electron'.".to_string());
        }
        if let Ok(mut guard) = self.pet_runtime.lock() {
            *guard = runtime.to_string();
        }
        Ok(())
    }

    pub fn get_pet_runtime(&self) -> String {
        self.pet_runtime
            .lock()
            .map(|g| g.clone())
            .unwrap_or_else(|_| "tauri".to_string())
    }

    fn resolve_python_exe(&self) -> PathBuf {
        let venv_python = self
            .workspace_root
            .join(".venv")
            .join("Scripts")
            .join("python.exe");
        if venv_python.is_file() {
            venv_python
        } else {
            PathBuf::from("python")
        }
    }

    pub fn snapshot(&self) -> Vec<ServiceSnapshot> {
        let slots = match self.slots.lock() {
            Ok(g) => g,
            Err(_) => return Vec::new(),
        };

        ServiceId::ALL
            .iter()
            .map(|&id| {
                let slot = slots.get(&id);
                let status = slot.map(|s| s.status).unwrap_or(ServiceStatus::Stopped);
                let pid = slot.and_then(|s| s.pid);
                let uptime_secs = slot
                    .and_then(|s| s.started_at)
                    .map(|t| t.elapsed().as_secs())
                    .unwrap_or(0);
                let memory_mb = slot.map(|s| s.memory_mb).unwrap_or(0.0);
                let last_exit_code = slot.and_then(|s| s.last_exit_code);

                ServiceSnapshot {
                    id,
                    label: id.label().to_string(),
                    status,
                    pid,
                    uptime_secs,
                    memory_mb,
                    port: id.port(),
                    last_exit_code,
                }
            })
            .collect()
    }

    pub fn emit_status(&self) {
        let handle = self.app_handle.lock().ok().and_then(|g| g.clone());
        if let Some(app) = handle {
            let snap = self.snapshot();
            let _ = app.emit("service-status", snap);
        }
    }

    pub fn push_log(&self, service: &str, stream: &str, line: String) {
        let safe_line = self.redact_log_line(&line);
        let level = classify_log_level(&safe_line).to_string();
        let entry = LogEntry {
            service: service.to_string(),
            stream: stream.to_string(),
            line: safe_line,
            ts_ms: now_ms(),
            level,
        };
        let seq = self.log_seq.fetch_add(1, Ordering::Relaxed);
        if let Ok(mut store) = self.logs.lock() {
            store.push(seq, entry.clone());
        }
        let handle = self.app_handle.lock().ok().and_then(|g| g.clone());
        if let Some(app) = handle {
            let _ = app.emit("service-log", entry);
        }
    }

    pub fn get_logs(&self, id: Option<String>, limit: Option<usize>) -> Vec<LogEntry> {
        self.logs
            .lock()
            .map(|store| store.get(id.as_deref(), limit))
            .unwrap_or_default()
    }

    pub fn clear_logs(&self, id: Option<String>) {
        if let Ok(mut store) = self.logs.lock() {
            store.clear(id.as_deref());
        }
    }

    pub fn has_running_services(&self) -> bool {
        self.slots
            .lock()
            .map(|slots| {
                slots.values().any(|s| {
                    matches!(
                        s.status,
                        ServiceStatus::Starting
                            | ServiceStatus::Running
                            | ServiceStatus::Restarting
                    )
                })
            })
            .unwrap_or(false)
    }

    pub fn is_service_running(&self, id: ServiceId) -> bool {
        self.slots
            .lock()
            .ok()
            .and_then(|slots| slots.get(&id).map(|s| s.status))
            .map(|st| matches!(st, ServiceStatus::Running | ServiceStatus::Starting))
            .unwrap_or(false)
    }

    pub fn is_service_watch_reloadable(&self, id: ServiceId) -> bool {
        self.slots
            .lock()
            .ok()
            .and_then(|slots| slots.get(&id).map(|s| s.status))
            .map(|st| {
                matches!(
                    st,
                    ServiceStatus::Running | ServiceStatus::Starting | ServiceStatus::Crashed
                )
            })
            .unwrap_or(false)
    }

    pub fn start_service(self: &Arc<Self>, id: ServiceId) -> Result<(), String> {
        let generation = {
            let mut slots = self
                .slots
                .lock()
                .map_err(|_| "Gagal mengunci state layanan".to_string())?;
            let slot = slots.entry(id).or_default();
            if matches!(slot.status, ServiceStatus::Running | ServiceStatus::Starting)
                && slot.pid.is_some()
            {
                return Ok(());
            }
            slot.generation = slot.generation.wrapping_add(1);
            slot.status = ServiceStatus::Starting;
            slot.stop_requested = false;
            slot.last_exit_code = None;
            slot.memory_mb = 0.0;
            slot.pid = None;
            slot.started_at = None;
            slot.generation
        };
        self.emit_status();

        // Pre-start cleanup of stale listeners / desktop pet instances
        match id {
            ServiceId::Server => kill_stale_port_listeners(8000, "server.py"),
            ServiceId::GameWatcher => kill_stale_port_listeners(8001, "game_watcher.py"),
            ServiceId::DesktopPet => kill_stale_desktop_pet(),
            ServiceId::DiscordBot => {}
        }

        let python_exe = self.resolve_python_exe();
        let mut cmd = new_hidden_command(&python_exe);
        cmd.current_dir(&self.workspace_root)
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUNBUFFERED", "1")
            .env(
                "PLAYWRIGHT_BROWSERS_PATH",
                self.workspace_root.join(".playwright_browsers"),
            )
            .env("PIP_CACHE_DIR", self.workspace_root.join(".pip_cache"))
            .env_remove("__COMPAT_LAYER")
            .env_remove("ELECTRON_RUN_AS_NODE")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());

        match id {
            ServiceId::Server => {
                cmd.arg("server.py");
            }
            ServiceId::DesktopPet => {
                cmd.arg(Path::new("desktop_pet").join("desktop_pet.py"));
                if self.get_pet_runtime() == "electron" {
                    cmd.arg("--electron");
                }
            }
            ServiceId::GameWatcher => {
                cmd.arg(Path::new("game_watcher").join("game_watcher.py"));
            }
            ServiceId::DiscordBot => {
                cmd.arg("discord_bot.py");
            }
        }

        let mut child = match cmd.spawn() {
            Ok(c) => c,
            Err(err) => {
                if let Ok(mut slots) = self.slots.lock() {
                    if let Some(slot) = slots.get_mut(&id) {
                        if slot.generation == generation {
                            slot.status = ServiceStatus::Crashed;
                            slot.pid = None;
                            slot.started_at = None;
                        }
                    }
                }
                self.emit_status();
                let msg = format!("Gagal menjalankan {}: {}", id.label(), err);
                self.push_log(id.as_str(), "stderr", msg.clone());
                return Err(msg);
            }
        };

        if let Some(ref job) = self.job_guard {
            if let Err(err) = job.assign_child(&child) {
                self.push_log(
                    id.as_str(),
                    "stderr",
                    format!("[Warning] {}", err),
                );
            }
        }

        let pid = child.id();
        let stdout = child.stdout.take();
        let stderr = child.stderr.take();

        {
            if let Ok(mut slots) = self.slots.lock() {
                if let Some(slot) = slots.get_mut(&id) {
                    if slot.generation == generation {
                        slot.pid = Some(pid);
                        slot.started_at = Some(Instant::now());
                        // Server transitions from Starting -> Running once /api/health passes
                        if id != ServiceId::Server {
                            slot.status = ServiceStatus::Running;
                        }
                    }
                }
            }
        }
        self.emit_status();

        self.push_log(
            id.as_str(),
            "stdout",
            format!("[ControlCenter] {} dimulai (PID {}).", id.label(), pid),
        );

        // Stream stdout
        if let Some(out) = stdout {
            let mgr = Arc::clone(self);
            let svc_name = id.as_str().to_string();
            thread::spawn(move || {
                stream_pipe_lines(out, mgr, svc_name, "stdout");
            });
        }

        // Stream stderr
        if let Some(err_pipe) = stderr {
            let mgr = Arc::clone(self);
            let svc_name = id.as_str().to_string();
            thread::spawn(move || {
                stream_pipe_lines(err_pipe, mgr, svc_name, "stderr");
            });
        }

        // Probe server health asynchronously so individual Start Server flips Starting -> Running
        if id == ServiceId::Server {
            let mgr = Arc::clone(self);
            thread::spawn(move || {
                let deadline = Instant::now() + Duration::from_secs(20);
                while Instant::now() < deadline {
                    let still_starting = mgr
                        .slots
                        .lock()
                        .ok()
                        .and_then(|s| s.get(&ServiceId::Server).map(|sl| {
                            sl.generation == generation && sl.status == ServiceStatus::Starting
                        }))
                        .unwrap_or(false);
                    if !still_starting {
                        return;
                    }
                    if bridge_client::check_server_health_once() {
                        mgr.mark_server_running_if_generation(generation);
                        return;
                    }
                    thread::sleep(Duration::from_millis(500));
                }
                // If process is still alive after 20s, transition out of Starting
                mgr.mark_server_running_if_generation(generation);
            });
        }

        // Child exit waiter thread
        let mgr = Arc::clone(self);
        thread::spawn(move || {
            let exit_status = child.wait();
            let exit_code = exit_status.as_ref().ok().and_then(|s| s.code());
            let exited_cleanly = exit_status.as_ref().map(|s| s.success()).unwrap_or(false);

            let should_emit = if let Ok(mut slots) = mgr.slots.lock() {
                if let Some(slot) = slots.get_mut(&id) {
                    if slot.generation == generation {
                        slot.pid = None;
                        slot.started_at = None;
                        slot.memory_mb = 0.0;
                        slot.last_exit_code = exit_code;
                        if slot.stop_requested {
                            slot.status = ServiceStatus::Stopped;
                        } else if slot.status == ServiceStatus::Restarting {
                            // Leave status as Restarting until new process spawns
                        } else if exited_cleanly {
                            slot.status = ServiceStatus::Stopped;
                        } else {
                            slot.status = ServiceStatus::Crashed;
                        }
                        true
                    } else {
                        false
                    }
                } else {
                    false
                }
            } else {
                false
            };

            if should_emit {
                let msg = format!(
                    "[ControlCenter] {} berhenti (exit code: {}).",
                    id.label(),
                    exit_code
                        .map(|c| c.to_string())
                        .unwrap_or_else(|| "unknown".to_string())
                );
                let stream = if exited_cleanly { "stdout" } else { "stderr" };
                mgr.push_log(id.as_str(), stream, msg);
                mgr.emit_status();
            }
        });

        Ok(())
    }

    fn mark_server_running_if_generation(&self, generation: u64) {
        let changed = if let Ok(mut slots) = self.slots.lock() {
            if let Some(slot) = slots.get_mut(&ServiceId::Server) {
                if slot.generation == generation
                    && slot.status == ServiceStatus::Starting
                    && slot.pid.is_some()
                {
                    slot.status = ServiceStatus::Running;
                    true
                } else {
                    false
                }
            } else {
                false
            }
        } else {
            false
        };
        if changed {
            self.emit_status();
        }
    }

    pub fn stop_service(&self, id: ServiceId) -> Result<(), String> {
        let pid_to_kill = {
            let mut slots = self
                .slots
                .lock()
                .map_err(|_| "Gagal mengunci state layanan".to_string())?;
            let slot = slots.entry(id).or_default();
            slot.stop_requested = true;
            let pid = slot.pid;
            if pid.is_none() {
                slot.status = ServiceStatus::Stopped;
                slot.started_at = None;
                slot.memory_mb = 0.0;
            }
            pid
        };

        if let Some(pid) = pid_to_kill {
            self.push_log(
                id.as_str(),
                "stdout",
                format!("[ControlCenter] Menghentikan {} (PID {})...", id.label(), pid),
            );
            kill_pid_tree(pid);
            if id == ServiceId::DesktopPet {
                kill_stale_desktop_pet();
            }

            // Wait briefly for the waiter thread to reap the process
            let deadline = Instant::now() + Duration::from_secs(3);
            while Instant::now() < deadline {
                let done = self
                    .slots
                    .lock()
                    .ok()
                    .and_then(|s| s.get(&id).map(|sl| sl.pid.is_none()))
                    .unwrap_or(true);
                if done {
                    break;
                }
                thread::sleep(Duration::from_millis(50));
            }
        }

        if let Ok(mut slots) = self.slots.lock() {
            if let Some(slot) = slots.get_mut(&id) {
                if slot.stop_requested {
                    slot.status = ServiceStatus::Stopped;
                    slot.pid = None;
                    slot.started_at = None;
                    slot.memory_mb = 0.0;
                }
            }
        }
        self.emit_status();
        Ok(())
    }

    pub fn restart_service(self: &Arc<Self>, id: ServiceId) -> Result<(), String> {
        {
            if let Ok(mut slots) = self.slots.lock() {
                let slot = slots.entry(id).or_default();
                slot.status = ServiceStatus::Restarting;
            }
        }
        self.emit_status();

        self.stop_service(id)?;
        thread::sleep(Duration::from_millis(250));
        self.start_service(id)
    }

    /// Starts `server` first, polls `http://127.0.0.1:8000/api/health` up to 20s,
    /// then starts `desktop_pet`, `game_watcher`, and `discord_bot`.
    pub fn start_all_services(self: &Arc<Self>) -> Result<(), String> {
        if !self.is_service_running(ServiceId::Server) {
            self.start_service(ServiceId::Server)?;
        }

        // Poll server /api/health up to 20 seconds
        let deadline = Instant::now() + Duration::from_secs(20);
        while Instant::now() < deadline {
            if bridge_client::check_server_health_once() {
                if let Ok(mut slots) = self.slots.lock() {
                    if let Some(slot) = slots.get_mut(&ServiceId::Server) {
                        if slot.status == ServiceStatus::Starting && slot.pid.is_some() {
                            slot.status = ServiceStatus::Running;
                        }
                    }
                }
                self.emit_status();
                break;
            }

            let server_dead = self
                .slots
                .lock()
                .ok()
                .and_then(|s| s.get(&ServiceId::Server).map(|sl| {
                    matches!(sl.status, ServiceStatus::Stopped | ServiceStatus::Crashed)
                }))
                .unwrap_or(false);
            if server_dead {
                return Err("Mooie Server berhenti sebelum /api/health siap.".to_string());
            }

            thread::sleep(Duration::from_millis(500));
        }

        for id in [
            ServiceId::DesktopPet,
            ServiceId::GameWatcher,
            ServiceId::DiscordBot,
        ] {
            if !self.is_service_running(id) {
                let _ = self.start_service(id);
                thread::sleep(Duration::from_millis(300));
            }
        }

        Ok(())
    }

    pub fn stop_all_services(&self) -> Result<(), String> {
        for id in [
            ServiceId::DiscordBot,
            ServiceId::GameWatcher,
            ServiceId::DesktopPet,
            ServiceId::Server,
        ] {
            let _ = self.stop_service(id);
        }
        Ok(())
    }

    fn run_build_command(
        self: &Arc<Self>,
        mut cmd: Command,
        step_label: &str,
    ) -> Result<(), String> {
        let mut child = cmd.spawn().map_err(|e| {
            let msg = format!("[Build] Gagal menjalankan {}: {}", step_label, e);
            self.push_log("build", "stderr", msg.clone());
            msg
        })?;

        if let Some(ref job) = self.job_guard {
            let _ = job.assign_child(&child);
        }

        let stdout = child.stdout.take();
        let stderr = child.stderr.take();

        let out_handle = stdout.map(|pipe| {
            let mgr = Arc::clone(self);
            thread::spawn(move || stream_pipe_lines(pipe, mgr, "build".to_string(), "stdout"))
        });
        let err_handle = stderr.map(|pipe| {
            let mgr = Arc::clone(self);
            thread::spawn(move || stream_pipe_lines(pipe, mgr, "build".to_string(), "stderr"))
        });

        let status = child
            .wait()
            .map_err(|e| format!("[Build] Gagal menunggu {}: {}", step_label, e))?;
        if let Some(h) = out_handle {
            let _ = h.join();
        }
        if let Some(h) = err_handle {
            let _ = h.join();
        }

        if status.success() {
            Ok(())
        } else {
            let code = status.code().unwrap_or(-1);
            let msg = format!("[Build] {} gagal (exit code: {}).", step_label, code);
            self.push_log("build", "stderr", msg.clone());
            Err(msg)
        }
    }

    /// Rebuilds the Desktop Pet Tauri v2 binary directly via Python (`sync_tauri_ui.py`)
    /// and `cargo build --release` without invoking `cmd.exe /C`.
    pub fn rebuild_desktop_pet(self: &Arc<Self>) -> Result<(), String> {
        if self
            .build_in_progress
            .compare_exchange(false, true, Ordering::SeqCst, Ordering::SeqCst)
            .is_err()
        {
            return Err("Rebuild Desktop Pet sedang berlangsung.".to_string());
        }

        struct BuildReset<'a>(&'a AtomicBool);
        impl<'a> Drop for BuildReset<'a> {
            fn drop(&mut self) {
                self.0.store(false, Ordering::SeqCst);
            }
        }
        let _guard = BuildReset(&self.build_in_progress);

        let sync_script = self
            .workspace_root
            .join("desktop_pet")
            .join("sync_tauri_ui.py");
        if !sync_script.is_file() {
            let msg = format!("Skrip sync UI tidak ditemukan: {}", sync_script.display());
            self.push_log("build", "stderr", msg.clone());
            return Err(msg);
        }

        let tauri_dir = self.workspace_root.join("desktop_pet").join("src-tauri");
        if !tauri_dir.join("Cargo.toml").is_file() {
            let msg = format!("Cargo.toml Desktop Pet tidak ditemukan di {}", tauri_dir.display());
            self.push_log("build", "stderr", msg.clone());
            return Err(msg);
        }

        self.push_log(
            "build",
            "stdout",
            "[Build] [1/2] Sinkronisasi aset UI ke desktop_pet/src-tauri/ui_dist...".to_string(),
        );

        let python_exe = self.resolve_python_exe();
        let mut sync_cmd = new_hidden_command(&python_exe);
        sync_cmd
            .arg(&sync_script)
            .current_dir(&self.workspace_root)
            .env("PYTHONIOENCODING", "utf-8")
            .env("PYTHONUNBUFFERED", "1")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        self.run_build_command(sync_cmd, "sync_tauri_ui.py")?;

        let cargo_home = self.workspace_root.join(".cargo_cache");
        let cargo_tmp = cargo_home.join("tmp");
        std::fs::create_dir_all(&cargo_tmp).map_err(|e| {
            let msg = format!("[Build] Gagal membuat direktori cache Cargo: {}", e);
            self.push_log("build", "stderr", msg.clone());
            msg
        })?;

        let user_profile = std::env::var_os("USERPROFILE")
            .map(PathBuf::from)
            .unwrap_or_default();
        let cargo_bin_dir = user_profile.join(".cargo").join("bin");
        let cargo_exe = {
            let candidate = cargo_bin_dir.join("cargo.exe");
            if candidate.is_file() {
                candidate
            } else {
                PathBuf::from("cargo")
            }
        };

        let sys_root = std::env::var_os("SystemRoot")
            .filter(|v| !v.is_empty())
            .map(PathBuf::from)
            .unwrap_or_else(|| PathBuf::from(r"C:\Windows"));
        let mut path_entries: Vec<PathBuf> = vec![
            PathBuf::from(r"C:\TDM-GCC-64\bin"),
            cargo_bin_dir,
            sys_root.join("System32"),
            sys_root,
        ];
        if let Some(existing_path) = std::env::var_os("PATH") {
            path_entries.extend(std::env::split_paths(&existing_path));
        }
        let joined_path = std::env::join_paths(path_entries)
            .unwrap_or_else(|_| std::env::var_os("PATH").unwrap_or_default());

        self.push_log(
            "build",
            "stdout",
            "[Build] [2/2] Compile release binary Desktop Pet Tauri v2 (cargo build --release)..."
                .to_string(),
        );

        let mut cargo_cmd = new_hidden_command(&cargo_exe);
        cargo_cmd
            .args(["build", "--release"])
            .current_dir(&tauri_dir)
            .env("CARGO_HOME", &cargo_home)
            .env("TEMP", &cargo_tmp)
            .env("TMP", &cargo_tmp)
            .env("PATH", joined_path)
            .env("RUSTFLAGS", "-C link-self-contained=yes")
            .stdin(Stdio::null())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        self.run_build_command(cargo_cmd, "cargo build --release")?;

        self.push_log(
            "build",
            "stdout",
            "[Build] Rebuild Desktop Pet Tauri v2 selesai dengan sukses.".to_string(),
        );
        Ok(())
    }

    fn start_metrics_loop(self: &Arc<Self>) {
        let mgr = Arc::clone(self);
        thread::spawn(move || {
            let mut sys = System::new();
            let refresh_kind = ProcessRefreshKind::nothing().with_memory();

            loop {
                thread::sleep(Duration::from_secs(1));

                let active_pids: Vec<(ServiceId, u32)> = mgr
                    .slots
                    .lock()
                    .map(|slots| {
                        ServiceId::ALL
                            .iter()
                            .filter_map(|&id| slots.get(&id).and_then(|s| s.pid.map(|p| (id, p))))
                            .collect()
                    })
                    .unwrap_or_default();

                if !active_pids.is_empty() {
                    sys.refresh_processes_specifics(ProcessesToUpdate::All, true, refresh_kind);

                    if let Ok(mut slots) = mgr.slots.lock() {
                        for (id, pid) in active_pids {
                            if let Some(slot) = slots.get_mut(&id) {
                                if slot.pid == Some(pid) {
                                    if let Some(bytes) = compute_subtree_memory_bytes(&sys, pid) {
                                        let mb = (bytes as f64) / (1024.0 * 1024.0);
                                        slot.memory_mb = (mb * 10.0).round() / 10.0;
                                    }
                                }
                            }
                        }
                    }
                }

                mgr.emit_status();
            }
        });
    }
}

fn stream_pipe_lines<R: std::io::Read>(
    pipe: R,
    mgr: Arc<ProcessManager>,
    service: String,
    stream_name: &'static str,
) {
    let mut reader = BufReader::new(pipe);
    let mut buf = Vec::with_capacity(512);

    loop {
        buf.clear();
        match reader.read_until(b'\n', &mut buf) {
            Ok(0) => break,
            Ok(_) => {
                while matches!(buf.last(), Some(b'\n' | b'\r')) {
                    buf.pop();
                }
                let line = String::from_utf8_lossy(&buf).into_owned();
                mgr.push_log(&service, stream_name, line);
            }
            Err(_) => break,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn classifies_log_levels_correctly() {
        assert_eq!(classify_log_level("Server started on 127.0.0.1:8000"), "info");
        assert_eq!(classify_log_level("[Warning] Audio device busy"), "warn");
        assert_eq!(classify_log_level("WARN: slow response"), "warn");
        assert_eq!(classify_log_level("Traceback (most recent call last):"), "error");
        assert_eq!(classify_log_level("ValueError: invalid port"), "error");
        assert_eq!(classify_log_level("Unhandled Exception in worker"), "error");
    }

    #[test]
    fn parses_netstat_listening_pids_without_partial_port_matches() {
        let sample = concat!(
            "  Proto  Local Address          Foreign Address        State           PID\r\n",
            "  TCP    0.0.0.0:8000           0.0.0.0:0              LISTENING       4321\r\n",
            "  TCP    127.0.0.1:8000         0.0.0.0:0              LISTENING       4321\r\n",
            "  TCP    [::]:8000              [::]:0                 LISTENING       9876\r\n",
            "  TCP    127.0.0.1:80001        0.0.0.0:0              LISTENING       5555\r\n",
            "  TCP    127.0.0.1:8000         127.0.0.1:54321        ESTABLISHED     7777\r\n",
            "  TCP    127.0.0.1:8000         0.0.0.0:0              LISTENING       1111\r\n",
        );

        let pids = parse_listening_pids(sample, 8000, 1111);
        assert_eq!(pids, vec![4321, 9876]);
    }

    #[test]
    fn log_store_enforces_ring_buffer_and_filters_by_service() {
        let mut store = LogStore::new();
        for i in 0..(LOG_BUFFER_LIMIT + 50) {
            store.push(
                i as u64,
                LogEntry {
                    service: "server".to_string(),
                    stream: "stdout".to_string(),
                    line: format!("line-{}", i),
                    ts_ms: i as u64,
                    level: "info".to_string(),
                },
            );
        }
        store.push(
            99999,
            LogEntry {
                service: "build".to_string(),
                stream: "stdout".to_string(),
                line: "build-ok".to_string(),
                ts_ms: 99999,
                level: "info".to_string(),
            },
        );

        let server_logs = store.get(Some("server"), None);
        assert_eq!(server_logs.len(), LOG_BUFFER_LIMIT);
        assert_eq!(server_logs.first().unwrap().line, "line-50");
        assert_eq!(
            server_logs.last().unwrap().line,
            format!("line-{}", LOG_BUFFER_LIMIT + 49)
        );

        let all_tail = store.get(None, Some(2));
        assert_eq!(all_tail.len(), 2);
        assert_eq!(all_tail[1].service, "build");
        assert_eq!(all_tail[1].line, "build-ok");

        store.clear(Some("build"));
        assert!(store.get(Some("build"), None).is_empty());
        assert_eq!(store.get(Some("server"), None).len(), LOG_BUFFER_LIMIT);
    }

    #[test]
    fn new_process_manager_does_not_autostart_services() {
        let pm = ProcessManager::new("tauri".to_string());
        assert!(!pm.has_running_services());
        let snap = pm.snapshot();
        assert_eq!(snap.len(), 4);
        assert!(snap.iter().all(|s| s.status == ServiceStatus::Stopped && s.pid.is_none()));
    }

    #[test]
    fn resolves_workspace_root_when_exe_is_in_repo_root() {
        let root = resolve_workspace_root();
        let fake_root_exe = root.join("Mooie AI.exe");
        let resolved = resolve_workspace_root_from_exe(&fake_root_exe);
        assert_eq!(resolved.as_deref(), Some(root.as_path()));
    }

    #[test]
    fn identifies_mooie_python_processes_strictly() {
        assert!(is_mooie_service_process(
            "python.exe",
            &[
                r"c:\workspace\mooie\.venv\Scripts\python.exe".to_string(),
                "server.py".to_string()
            ],
            "server.py"
        ));
        assert!(is_mooie_service_process(
            "python.exe",
            &[
                r"c:\workspace\mooie\.venv\Scripts\python.exe".to_string(),
                r"game_watcher\game_watcher.py".to_string()
            ],
            "game_watcher.py"
        ));
        // Unrelated processes listening on 8000/8001 must NEVER match
        assert!(!is_mooie_service_process(
            "node.exe",
            &["node".to_string(), "server.py".to_string()],
            "server.py"
        ));
        assert!(!is_mooie_service_process(
            "python.exe",
            &["python.exe".to_string(), "other_app.py".to_string()],
            "server.py"
        ));
    }

    #[test]
    fn redacts_configured_secrets_and_token_patterns() {
        let configured = vec![
            "super_secret_key_999".to_string(),
            "short".to_string(), // < 8 chars ignored
        ];
        assert_eq!(
            redact_secrets("Auth failed for super_secret_key_999 ok", &configured),
            "Auth failed for [REDACTED] ok"
        );
        assert_eq!(
            redact_secrets("Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.abc", &configured),
            "Authorization: Bearer [REDACTED]"
        );
        assert_eq!(
            redact_secrets("key=sk-proj1234567890 and gsk_abcdef12345678", &configured),
            "key=[REDACTED] and [REDACTED]"
        );
        // Non-tokens and short values should not be mangled
        assert_eq!(
            redact_secrets("disk-check-12345678 short value ok", &configured),
            "disk-check-12345678 short value ok"
        );
    }
}
