#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod bridge_client;
mod env_store;
mod file_watcher;
mod process_manager;
mod win_job;

use std::collections::HashMap;
use std::fs;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::Duration;

use serde::{Deserialize, Serialize};
use tauri::image::Image;
use tauri::menu::{MenuBuilder, MenuItemBuilder};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{AppHandle, Manager, RunEvent, State, WindowEvent};

use bridge_client::{ProxyResponse, TestConnectionResult};
use env_store::LoadConfigResponse;
use file_watcher::{DevWatcherConfig, FileWatcherManager};
use process_manager::{LogEntry, ProcessManager, ServiceId, ServiceSnapshot};

const SETTINGS_FILE_NAME: &str = "control_center_settings.json";

fn default_pet_runtime() -> String {
    "tauri".to_string()
}

fn default_auto_start_on_launch() -> bool {
    true
}

#[derive(Debug, Clone, Serialize, Deserialize)]
struct PersistedSettings {
    #[serde(default)]
    dev_watcher: DevWatcherConfig,
    #[serde(default = "default_pet_runtime")]
    pet_runtime: String,
    #[serde(default = "default_auto_start_on_launch")]
    auto_start_on_launch: bool,
}

impl Default for PersistedSettings {
    fn default() -> Self {
        Self {
            dev_watcher: DevWatcherConfig::default(),
            pet_runtime: default_pet_runtime(),
            auto_start_on_launch: default_auto_start_on_launch(),
        }
    }
}

#[derive(Debug, Clone, Serialize)]
struct SaveConfigResponse {
    written: Vec<String>,
    hot_reloaded: Vec<String>,
    restart_required: Vec<String>,
}

#[derive(Debug, Clone, Serialize)]
struct SystemFlags {
    is_admin: bool,
    workspace_root: String,
    dev_watcher: DevWatcherConfig,
    pet_runtime: String,
    auto_start_on_launch: bool,
}

struct AppState {
    process_manager: Arc<ProcessManager>,
    file_watcher: Arc<FileWatcherManager>,
    auto_start_on_launch: Arc<AtomicBool>,
    settings_path: Option<PathBuf>,
    settings_lock: Mutex<()>,
    env_lock: Arc<Mutex<()>>,
}

impl AppState {
    fn save_settings(&self, settings: &PersistedSettings) -> Result<(), String> {
        let Some(ref path) = self.settings_path else {
            return Ok(());
        };
        let _guard = self
            .settings_lock
            .lock()
            .map_err(|_| "Gagal mengunci penyimpanan pengaturan.".to_string())?;
        if let Some(parent) = path.parent() {
            fs::create_dir_all(parent)
                .map_err(|e| format!("Gagal membuat folder konfigurasi: {}", e))?;
        }
        let json = serde_json::to_string_pretty(settings)
            .map_err(|e| format!("Gagal serialisasi pengaturan: {}", e))?;
        let tmp_path = path.with_extension("json.tmp");
        fs::write(&tmp_path, json)
            .map_err(|e| format!("Gagal menulis file pengaturan sementara: {}", e))?;
        fs::rename(&tmp_path, path)
            .map_err(|e| format!("Gagal menyimpan file pengaturan: {}", e))?;
        Ok(())
    }

    fn current_persisted_settings(&self) -> PersistedSettings {
        PersistedSettings {
            dev_watcher: self.file_watcher.get_config(),
            pet_runtime: self.process_manager.get_pet_runtime(),
            auto_start_on_launch: self.auto_start_on_launch.load(Ordering::Relaxed),
        }
    }
}

fn load_persisted_settings(path: &Option<PathBuf>) -> PersistedSettings {
    let Some(ref file_path) = path else {
        return PersistedSettings::default();
    };
    if !file_path.is_file() {
        return PersistedSettings::default();
    }
    let Ok(raw) = fs::read_to_string(file_path) else {
        return PersistedSettings::default();
    };
    let mut parsed: PersistedSettings = serde_json::from_str(&raw).unwrap_or_default();
    if parsed.pet_runtime != "tauri" && parsed.pet_runtime != "electron" {
        parsed.pet_runtime = default_pet_runtime();
    }
    parsed
}

fn show_main_window(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.unminimize();
        let _ = win.show();
        let _ = win.set_focus();
    }
}

fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let open_item = MenuItemBuilder::with_id("open", "Buka Control Center").build(app)?;
    let start_all_item = MenuItemBuilder::with_id("start_all", "Start All").build(app)?;
    let stop_all_item = MenuItemBuilder::with_id("stop_all", "Stop All").build(app)?;
    let quit_item = MenuItemBuilder::with_id("quit", "Keluar").build(app)?;

    let menu = MenuBuilder::new(app)
        .item(&open_item)
        .separator()
        .item(&start_all_item)
        .item(&stop_all_item)
        .separator()
        .item(&quit_item)
        .build()?;

    let icon = Image::from_bytes(include_bytes!("../icons/32x32.png"))?;

    TrayIconBuilder::with_id("mooie-control-center-tray")
        .icon(icon)
        .tooltip("Mooie AI")
        .menu(&menu)
        .show_menu_on_left_click(false)
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                show_main_window(tray.app_handle());
            }
        })
        .on_menu_event(|app_handle, event| match event.id().as_ref() {
            "open" => show_main_window(app_handle),
            "start_all" => {
                let pm = Arc::clone(&app_handle.state::<AppState>().process_manager);
                thread::spawn(move || {
                    let _ = pm.start_all_services();
                });
            }
            "stop_all" => {
                let pm = Arc::clone(&app_handle.state::<AppState>().process_manager);
                thread::spawn(move || {
                    let _ = pm.stop_all_services();
                });
            }
            "quit" => {
                let handle = app_handle.clone();
                let state = app_handle.state::<AppState>();
                let pm = Arc::clone(&state.process_manager);
                let watcher = Arc::clone(&state.file_watcher);
                thread::spawn(move || {
                    watcher.stop_watcher();
                    let _ = pm.stop_all_services();
                    handle.exit(0);
                });
            }
            _ => {}
        })
        .build(app)?;

    Ok(())
}

// =========================================================================
// IPC COMMANDS (contract-locked)
// =========================================================================

#[tauri::command]
fn get_services_snapshot(state: State<'_, AppState>) -> Vec<ServiceSnapshot> {
    state.process_manager.snapshot()
}

#[tauri::command]
async fn start_service(state: State<'_, AppState>, id: ServiceId) -> Result<(), String> {
    let pm = Arc::clone(&state.process_manager);
    tauri::async_runtime::spawn_blocking(move || pm.start_service(id))
        .await
        .map_err(|e| format!("Task start_service gagal: {}", e))?
}

#[tauri::command]
async fn stop_service(state: State<'_, AppState>, id: ServiceId) -> Result<(), String> {
    let pm = Arc::clone(&state.process_manager);
    tauri::async_runtime::spawn_blocking(move || pm.stop_service(id))
        .await
        .map_err(|e| format!("Task stop_service gagal: {}", e))?
}

#[tauri::command]
async fn restart_service(state: State<'_, AppState>, id: ServiceId) -> Result<(), String> {
    let pm = Arc::clone(&state.process_manager);
    tauri::async_runtime::spawn_blocking(move || pm.restart_service(id))
        .await
        .map_err(|e| format!("Task restart_service gagal: {}", e))?
}

#[tauri::command]
async fn start_all_services(state: State<'_, AppState>) -> Result<(), String> {
    let pm = Arc::clone(&state.process_manager);
    tauri::async_runtime::spawn_blocking(move || pm.start_all_services())
        .await
        .map_err(|e| format!("Task start_all_services gagal: {}", e))?
}

#[tauri::command]
async fn stop_all_services(state: State<'_, AppState>) -> Result<(), String> {
    let pm = Arc::clone(&state.process_manager);
    tauri::async_runtime::spawn_blocking(move || pm.stop_all_services())
        .await
        .map_err(|e| format!("Task stop_all_services gagal: {}", e))?
}

#[tauri::command]
fn get_service_logs(
    state: State<'_, AppState>,
    id: Option<String>,
    limit: Option<usize>,
) -> Vec<LogEntry> {
    state.process_manager.get_logs(id, limit)
}

#[tauri::command]
fn clear_service_logs(state: State<'_, AppState>, id: Option<String>) {
    state.process_manager.clear_logs(id);
}

#[tauri::command]
async fn rebuild_desktop_pet(state: State<'_, AppState>) -> Result<(), String> {
    let pm = Arc::clone(&state.process_manager);
    tauri::async_runtime::spawn_blocking(move || pm.rebuild_desktop_pet())
        .await
        .map_err(|e| format!("Task rebuild_desktop_pet gagal: {}", e))?
}

#[tauri::command]
fn load_config(state: State<'_, AppState>) -> Result<LoadConfigResponse, String> {
    env_store::load_config_from_dir(state.process_manager.workspace_root())
}

#[tauri::command]
fn reveal_secret(state: State<'_, AppState>, key: String) -> Result<String, String> {
    env_store::reveal_secret_from_dir(state.process_manager.workspace_root(), &key)
}

#[tauri::command]
async fn save_config(
    state: State<'_, AppState>,
    updates: HashMap<String, String>,
) -> Result<SaveConfigResponse, String> {
    let pm = Arc::clone(&state.process_manager);
    let env_lock = Arc::clone(&state.env_lock);
    tauri::async_runtime::spawn_blocking(move || {
        let written = {
            let _guard = env_lock
                .lock()
                .map_err(|_| "Gagal mengunci penulisan .env.".to_string())?;
            env_store::save_env_updates(pm.workspace_root(), &updates)?
        };
        pm.refresh_redacted_secrets();
        let restart_required = env_store::compute_restart_required(&written);

        let mut hot_reloaded = Vec::new();
        if pm.is_service_running(ServiceId::Server)
            && bridge_client::trigger_config_reload("server")
        {
            hot_reloaded.push("server".to_string());
        }
        if pm.is_service_running(ServiceId::GameWatcher)
            && bridge_client::trigger_config_reload("game_watcher")
        {
            hot_reloaded.push("game_watcher".to_string());
        }

        Ok(SaveConfigResponse {
            written,
            hot_reloaded,
            restart_required,
        })
    })
    .await
    .map_err(|e| format!("Task save_config gagal: {}", e))?
}

#[tauri::command]
fn list_vrm_files(state: State<'_, AppState>) -> Result<Vec<String>, String> {
    let root = state.process_manager.workspace_root();
    let entries = fs::read_dir(root)
        .map_err(|e| format!("Gagal membaca direktori workspace: {}", e))?;

    let mut files = Vec::new();
    for entry in entries.flatten() {
        let Ok(ft) = entry.file_type() else {
            continue;
        };
        if !ft.is_file() {
            continue;
        }
        let name = entry.file_name().to_string_lossy().into_owned();
        if name.to_ascii_lowercase().ends_with(".vrm") {
            files.push(name);
        }
    }
    files.sort();
    Ok(files)
}

#[tauri::command]
async fn test_ninerouter_connection(state: State<'_, AppState>) -> Result<TestConnectionResult, String> {
    let root = state.process_manager.workspace_root().to_path_buf();
    tauri::async_runtime::spawn_blocking(move || bridge_client::test_ninerouter_connection(&root))
        .await
        .map_err(|e| format!("Task test_ninerouter_connection gagal: {}", e))
}

#[tauri::command]
async fn proxy_mooie_request(
    target: String,
    method: String,
    path: String,
    body: Option<serde_json::Value>,
) -> Result<ProxyResponse, String> {
    tauri::async_runtime::spawn_blocking(move || {
        bridge_client::proxy_mooie_request(&target, &method, &path, body)
    })
    .await
    .map_err(|e| format!("Task proxy_mooie_request gagal: {}", e))?
}

#[tauri::command]
fn get_system_flags(state: State<'_, AppState>) -> SystemFlags {
    SystemFlags {
        is_admin: win_job::is_elevated(),
        workspace_root: state
            .process_manager
            .workspace_root()
            .to_string_lossy()
            .into_owned(),
        dev_watcher: state.file_watcher.get_config(),
        pet_runtime: state.process_manager.get_pet_runtime(),
        auto_start_on_launch: state.auto_start_on_launch.load(Ordering::Relaxed),
    }
}

#[tauri::command]
async fn relaunch_as_admin(state: State<'_, AppState>) -> Result<(), String> {
    let pm = Arc::clone(&state.process_manager);
    let watcher = Arc::clone(&state.file_watcher);

    tauri::async_runtime::spawn_blocking(move || {
        win_job::spawn_elevated_self()?;
        watcher.stop_watcher();
        let _ = pm.stop_all_services();
        std::process::exit(0);
    })
    .await
    .map_err(|e| format!("Task relaunch_as_admin gagal: {}", e))?
}

#[tauri::command]
fn set_dev_watcher_config(
    state: State<'_, AppState>,
    config: DevWatcherConfig,
) -> Result<(), String> {
    state.file_watcher.update_config(config)?;
    let persisted = state.current_persisted_settings();
    state.save_settings(&persisted)?;
    Ok(())
}

#[tauri::command]
fn set_pet_runtime(state: State<'_, AppState>, runtime: String) -> Result<(), String> {
    state.process_manager.set_pet_runtime(&runtime)?;
    let persisted = state.current_persisted_settings();
    state.save_settings(&persisted)?;
    Ok(())
}

#[tauri::command]
fn set_auto_start_on_launch(state: State<'_, AppState>, enabled: bool) -> Result<(), String> {
    let prev = state.auto_start_on_launch.swap(enabled, Ordering::Relaxed);
    let persisted = state.current_persisted_settings();
    if let Err(err) = state.save_settings(&persisted) {
        state.auto_start_on_launch.store(prev, Ordering::Relaxed);
        return Err(err);
    }
    Ok(())
}

fn main() {
    // Hapus __COMPAT_LAYER agar WebView2 di Windows selalu menerima HWND yang valid.
    std::env::remove_var("__COMPAT_LAYER");

    // Jika diluncurkan ulang lewat UAC, beri jeda singkat agar instance lama sempat keluar
    // dan melepas kunci single-instance.
    if std::env::args().any(|arg| arg == "--relaunch") {
        thread::sleep(Duration::from_millis(1200));
    }

    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show_main_window(app);
        }))
        .invoke_handler(tauri::generate_handler![
            get_services_snapshot,
            start_service,
            stop_service,
            restart_service,
            start_all_services,
            stop_all_services,
            get_service_logs,
            clear_service_logs,
            rebuild_desktop_pet,
            load_config,
            reveal_secret,
            save_config,
            list_vrm_files,
            test_ninerouter_connection,
            proxy_mooie_request,
            get_system_flags,
            relaunch_as_admin,
            set_dev_watcher_config,
            set_pet_runtime,
            set_auto_start_on_launch,
        ])
        .on_window_event(|window, event| {
            if let WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == "main" {
                    let state = window.app_handle().state::<AppState>();
                    if state.process_manager.has_running_services() {
                        api.prevent_close();
                        let _ = window.hide();
                    } else {
                        state.file_watcher.stop_watcher();
                    }
                }
            }
        })
        .setup(|app| {
            let settings_path = app
                .path()
                .app_config_dir()
                .ok()
                .map(|dir| dir.join(SETTINGS_FILE_NAME));
            let initial_settings = load_persisted_settings(&settings_path);

            let process_manager = ProcessManager::new(initial_settings.pet_runtime.clone());
            process_manager.attach_app_handle(app.handle().clone());

            let file_watcher = Arc::new(FileWatcherManager::new(
                process_manager.workspace_root().to_path_buf(),
                Arc::clone(&process_manager),
                initial_settings.dev_watcher.clone(),
            ));

            let auto_start_enabled = initial_settings.auto_start_on_launch;
            let auto_start_on_launch = Arc::new(AtomicBool::new(auto_start_enabled));
            let pm_for_autostart = Arc::clone(&process_manager);

            app.manage(AppState {
                process_manager,
                file_watcher,
                auto_start_on_launch,
                settings_path,
                settings_lock: Mutex::new(()),
                env_lock: Arc::new(Mutex::new(())),
            });

            if let Err(err) = setup_tray(app.handle()) {
                eprintln!("[Tray] Gagal membuat system tray: {}", err);
            }

            let skip_autostart = std::env::args().any(|arg| arg == "--no-autostart");
            if auto_start_enabled && !skip_autostart {
                thread::spawn(move || {
                    thread::sleep(Duration::from_millis(450));
                    let _ = pm_for_autostart.start_all_services();
                });
            }

            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("Gagal membangun aplikasi Mooie AI");

    app.run(|app_handle, event| {
        if let RunEvent::Exit = event {
            if let Some(state) = app_handle.try_state::<AppState>() {
                state.file_watcher.stop_watcher();
                let _ = state.process_manager.stop_all_services();
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn persisted_settings_defaults_auto_start_on_launch_to_true() {
        let parsed: PersistedSettings =
            serde_json::from_str(r#"{"pet_runtime":"tauri"}"#).expect("valid json");
        assert!(parsed.auto_start_on_launch);
        assert_eq!(parsed.pet_runtime, "tauri");
        assert!(PersistedSettings::default().auto_start_on_launch);
    }

    #[test]
    fn persisted_settings_respects_explicit_auto_start_false() {
        let parsed: PersistedSettings =
            serde_json::from_str(r#"{"pet_runtime":"electron","auto_start_on_launch":false}"#)
                .expect("valid json");
        assert!(!parsed.auto_start_on_launch);
        assert_eq!(parsed.pet_runtime, "electron");
    }
}
