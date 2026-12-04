#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{Read, Write};
use std::net::{Shutdown, SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::Duration;

#[cfg(windows)]
use std::os::windows::process::CommandExt;

use serde::Serialize;
use tauri::http::{header, Method, Response, StatusCode};
use tauri::image::Image;
use tauri::menu::{CheckMenuItemBuilder, MenuBuilder, MenuItemBuilder};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{
    AppHandle, Emitter, LogicalPosition, LogicalSize, Manager, PhysicalPosition, State,
    WebviewUrl, WebviewWindow, WebviewWindowBuilder,
};
use tauri_plugin_global_shortcut::{Code, GlobalShortcutExt, Modifiers, Shortcut, ShortcutState};

const DEFAULT_WIDTH: f64 = 300.0;
const DEFAULT_HEIGHT: f64 = 500.0;
const RUN_REG_KEY: &str = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Run";
const RUN_REG_VALUE: &str = "MooieDesktopMascot";

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x08000000;

struct MascotState {
    is_sleeping: Arc<AtomicBool>,
    is_click_through: Arc<AtomicBool>,
}

impl Default for MascotState {
    fn default() -> Self {
        Self {
            is_sleeping: Arc::new(AtomicBool::new(false)),
            is_click_through: Arc::new(AtomicBool::new(false)),
        }
    }
}

#[derive(Serialize)]
struct SizePayload {
    width: i32,
    height: i32,
}

#[derive(Serialize)]
struct RectPayload {
    x: i32,
    y: i32,
    width: i32,
    height: i32,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct DisplayInfo {
    id: usize,
    bounds: RectPayload,
    work_area: RectPayload,
    is_primary: bool,
}

#[derive(Serialize, Clone)]
struct ClickThroughEvent {
    enabled: bool,
}

fn http_get_local(port: u16, endpoint: &'static str) {
    std::thread::spawn(move || {
        let addr = SocketAddr::from(([127, 0, 0, 1], port));
        if let Ok(mut stream) = TcpStream::connect_timeout(&addr, Duration::from_millis(800)) {
            let _ = stream.set_write_timeout(Some(Duration::from_millis(800)));
            let _ = stream.set_read_timeout(Some(Duration::from_millis(1200)));
            let req = format!(
                "GET {} HTTP/1.1\r\nHost: 127.0.0.1:{}\r\nConnection: close\r\n\r\n",
                endpoint, port
            );
            if stream.write_all(req.as_bytes()).is_ok() {
                let _ = stream.flush();
                let _ = stream.shutdown(Shutdown::Write);
                // Baca respons hingga EOF agar server lokal tidak menerima TCP RST (WinError 10053)
                let mut buf = [0u8; 256];
                while let Ok(n) = stream.read(&mut buf) {
                    if n == 0 {
                        break;
                    }
                }
            }
        }
    });
}

fn notify_game_watcher(endpoint: &'static str) {
    http_get_local(8001, endpoint);
}

fn notify_all_endpoints(endpoint: &'static str) {
    notify_game_watcher(endpoint);
    http_get_local(8000, endpoint);
}

#[cfg(windows)]
fn system32_exe(exe_name: &str) -> PathBuf {
    let sys_root = std::env::var_os("SystemRoot")
        .filter(|v| !v.is_empty())
        .unwrap_or_else(|| std::ffi::OsString::from(r"C:\Windows"));
    PathBuf::from(sys_root).join("System32").join(exe_name)
}

fn is_autostart_enabled() -> bool {
    #[cfg(windows)]
    {
        let mut cmd = Command::new(system32_exe("reg.exe"));
        cmd.args(["query", RUN_REG_KEY, "/v", RUN_REG_VALUE])
            .creation_flags(CREATE_NO_WINDOW);
        cmd.output().map(|o| o.status.success()).unwrap_or(false)
    }
    #[cfg(not(windows))]
    {
        false
    }
}

fn set_autostart(enabled: bool) {
    #[cfg(windows)]
    {
        let mut cmd = Command::new(system32_exe("reg.exe"));
        cmd.creation_flags(CREATE_NO_WINDOW);
        if enabled {
            if let Ok(exe) = std::env::current_exe() {
                let value = format!("\"{}\" --autostart", exe.display());
                cmd.args([
                    "add",
                    RUN_REG_KEY,
                    "/v",
                    RUN_REG_VALUE,
                    "/t",
                    "REG_SZ",
                    "/d",
                    &value,
                    "/f",
                ]);
                let _ = cmd.output();
            }
        } else {
            cmd.args(["delete", RUN_REG_KEY, "/v", RUN_REG_VALUE, "/f"]);
            let _ = cmd.output();
        }
    }
    #[cfg(not(windows))]
    {
        let _ = enabled;
    }
}

fn is_valid_vrm_filename(file_name: &str) -> bool {
    if file_name.is_empty()
        || file_name.len() > 128
        || file_name.contains("..")
        || file_name.contains(':')
        || !file_name.to_ascii_lowercase().ends_with(".vrm")
    {
        return false;
    }
    let stem = &file_name[..file_name.len() - 4];
    !stem.is_empty()
        && file_name
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'-'))
}

fn allowed_mooieasset_origin(origin_header: Option<&str>) -> &'static str {
    match origin_header.map(str::trim) {
        Some("http://tauri.localhost") => "http://tauri.localhost",
        Some("https://tauri.localhost") => "https://tauri.localhost",
        Some("tauri://localhost") => "tauri://localhost",
        _ => "http://tauri.localhost",
    }
}

fn verified_file_inside_dir(base_dir: &Path, file_name: &str) -> Option<PathBuf> {
    let canonical_base = std::fs::canonicalize(base_dir).ok()?;
    let candidate = canonical_base.join(file_name);
    if !candidate.is_file() {
        return None;
    }
    let canonical_file = std::fs::canonicalize(&candidate).ok()?;
    if canonical_file.starts_with(&canonical_base) && canonical_file.is_file() {
        Some(canonical_file)
    } else {
        None
    }
}

fn resolve_workspace_root() -> Option<PathBuf> {
    if let Ok(exe) = std::env::current_exe() {
        let mut dir = exe.parent();
        for _ in 0..6 {
            if let Some(d) = dir {
                if d.join("server.py").is_file() {
                    return Some(d.to_path_buf());
                }
                dir = d.parent();
            }
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        if cwd.join("server.py").is_file() {
            return Some(cwd);
        }
        if let Some(parent) = cwd.parent() {
            if parent.join("server.py").is_file() {
                return Some(parent.to_path_buf());
            }
        }
    }
    None
}

fn resolve_assets_dir() -> Option<PathBuf> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join("assets"));
            candidates.push(dir.join("..").join("..").join("..").join("assets"));
            candidates.push(dir.join("..").join("..").join("assets"));
            candidates.push(dir.join("..").join("assets"));
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd.join("assets"));
        candidates.push(cwd.join("desktop_pet").join("assets"));
    }
    candidates.into_iter().find(|p| p.is_dir())
}

fn resolve_vrm_file(file_name: &str) -> Option<PathBuf> {
    // Path traversal & ADS guard: hanya izinkan nama file [A-Za-z0-9_.-]+\.vrm
    if !is_valid_vrm_filename(file_name) {
        return None;
    }

    let mut allowed_roots: Vec<PathBuf> = Vec::new();
    if let Some(assets_dir) = resolve_assets_dir() {
        allowed_roots.push(assets_dir);
    }
    if let Some(workspace_root) = resolve_workspace_root() {
        allowed_roots.push(workspace_root);
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(exe_dir) = exe.parent() {
            allowed_roots.push(exe_dir.to_path_buf());
        }
    }

    for base_dir in allowed_roots {
        if let Some(verified) = verified_file_inside_dir(&base_dir, file_name) {
            return Some(verified);
        }
    }

    None
}

fn show_main_window(app: &AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.unminimize();
        let _ = win.show();
        let _ = win.set_always_on_top(true);
    }
}

fn apply_click_through(app: &AppHandle, enable: bool) -> bool {
    let state = app.state::<MascotState>();
    state.is_click_through.store(enable, Ordering::SeqCst);
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.set_ignore_cursor_events(enable);
        let _ = win.emit(
            "window:click-through-changed",
            ClickThroughEvent { enabled: enable },
        );
    }
    enable
}

fn pick_initial_monitor(monitors: &[tauri::Monitor], primary: Option<tauri::Monitor>) -> Option<tauri::Monitor> {
    if monitors.len() > 1 {
        monitors
            .iter()
            .find(|m| m.position().x == 0 && m.position().y == 0)
            .cloned()
            .or_else(|| monitors.get(1).cloned())
            .or(primary)
    } else {
        primary.or_else(|| monitors.first().cloned())
    }
}

fn compute_initial_logical_position(app: &tauri::App) -> Option<(f64, f64)> {
    let monitors = app.available_monitors().unwrap_or_default();
    let primary = app.primary_monitor().ok().flatten();
    let mon = pick_initial_monitor(&monitors, primary)?;
    let scale = mon.scale_factor();
    let mon_x = mon.position().x as f64 / scale;
    let mon_y = mon.position().y as f64 / scale;
    let mon_w = mon.size().width as f64 / scale;
    let mon_h = mon.size().height as f64 / scale;
    Some((
        (mon_x + mon_w - DEFAULT_WIDTH - 25.0).round(),
        (mon_y + mon_h - DEFAULT_HEIGHT - 60.0).round(),
    ))
}

fn position_window_initial(win: &WebviewWindow) {
    let monitors = win.available_monitors().unwrap_or_default();
    let primary = win.primary_monitor().ok().flatten();
    let target = pick_initial_monitor(&monitors, primary);

    if let Some(mon) = target {
        let scale = mon.scale_factor();
        let w_phys = (DEFAULT_WIDTH * scale).round() as i32;
        let h_phys = (DEFAULT_HEIGHT * scale).round() as i32;
        let margin_x = (25.0 * scale).round() as i32;
        let margin_y = (60.0 * scale).round() as i32;
        let init_x = mon.position().x + mon.size().width as i32 - w_phys - margin_x;
        let init_y = mon.position().y + mon.size().height as i32 - h_phys - margin_y;
        let _ = win.set_position(PhysicalPosition::new(init_x, init_y));
    }
    let _ = win.set_always_on_top(true);
    let _ = win.show();
}

#[tauri::command]
fn close_window(app: AppHandle) {
    app.exit(0);
}

#[tauri::command]
fn set_sleeping(state: State<'_, MascotState>, asleep: bool) {
    state.is_sleeping.store(asleep, Ordering::SeqCst);
}

#[tauri::command]
fn get_size(window: WebviewWindow) -> SizePayload {
    let scale = window.scale_factor().unwrap_or(1.0);
    if let Ok(phys) = window.outer_size() {
        let logical = phys.to_logical::<f64>(scale);
        return SizePayload {
            width: logical.width.round() as i32,
            height: logical.height.round() as i32,
        };
    }
    SizePayload {
        width: DEFAULT_WIDTH as i32,
        height: DEFAULT_HEIGHT as i32,
    }
}

#[tauri::command]
fn set_size(window: WebviewWindow, width: f64, height: f64) -> Option<SizePayload> {
    let w = if width.is_finite() { width } else { DEFAULT_WIDTH }
        .clamp(120.0, 1200.0)
        .round();
    let h = if height.is_finite() {
        height
    } else {
        DEFAULT_HEIGHT
    }
    .clamp(180.0, 1600.0)
    .round();
    if window.set_size(LogicalSize::new(w, h)).is_ok() {
        Some(SizePayload {
            width: w as i32,
            height: h as i32,
        })
    } else {
        None
    }
}

#[tauri::command]
fn move_by(window: WebviewWindow, dx: f64, dy: f64) {
    let scale = window.scale_factor().unwrap_or(1.0);
    let d_x = if dx.is_finite() { dx } else { 0.0 };
    let d_y = if dy.is_finite() { dy } else { 0.0 };
    if let Ok(cur) = window.outer_position() {
        let next_x = cur.x + (d_x * scale).round() as i32;
        let next_y = cur.y + (d_y * scale).round() as i32;
        let _ = window.set_position(PhysicalPosition::new(next_x, next_y));
    }
}

#[tauri::command]
fn set_position(window: WebviewWindow, x: f64, y: f64) {
    let px = if x.is_finite() { x.round() } else { 0.0 };
    let py = if y.is_finite() { y.round() } else { 0.0 };
    let _ = window.set_position(LogicalPosition::new(px, py));
}

#[tauri::command]
fn get_bounds(window: WebviewWindow) -> RectPayload {
    let scale = window.scale_factor().unwrap_or(1.0);
    let pos = window
        .outer_position()
        .map(|p| p.to_logical::<f64>(scale))
        .unwrap_or_else(|_| LogicalPosition::new(0.0, 0.0));
    let size = window
        .outer_size()
        .map(|s| s.to_logical::<f64>(scale))
        .unwrap_or_else(|_| LogicalSize::new(DEFAULT_WIDTH, DEFAULT_HEIGHT));
    RectPayload {
        x: pos.x.round() as i32,
        y: pos.y.round() as i32,
        width: size.width.round() as i32,
        height: size.height.round() as i32,
    }
}

#[tauri::command]
fn get_displays(window: WebviewWindow) -> Vec<DisplayInfo> {
    let primary_pos = window
        .primary_monitor()
        .ok()
        .flatten()
        .map(|m| *m.position());
    let monitors = window.available_monitors().unwrap_or_default();

    monitors
        .into_iter()
        .enumerate()
        .map(|(idx, mon)| {
            let scale = mon.scale_factor();
            let pos = mon.position().to_logical::<f64>(scale);
            let size = mon.size().to_logical::<f64>(scale);
            let wa = mon.work_area();
            let wa_pos = wa.position.to_logical::<f64>(scale);
            let wa_size = wa.size.to_logical::<f64>(scale);
            let is_primary = primary_pos
                .map(|p| p.x == mon.position().x && p.y == mon.position().y)
                .unwrap_or(idx == 0);

            DisplayInfo {
                id: idx + 1,
                bounds: RectPayload {
                    x: pos.x.round() as i32,
                    y: pos.y.round() as i32,
                    width: size.width.round() as i32,
                    height: size.height.round() as i32,
                },
                work_area: RectPayload {
                    x: wa_pos.x.round() as i32,
                    y: wa_pos.y.round() as i32,
                    width: wa_size.width.round() as i32,
                    height: wa_size.height.round() as i32,
                },
                is_primary,
            }
        })
        .collect()
}

#[tauri::command]
fn toggle_click_through(app: AppHandle, state: State<'_, MascotState>) -> bool {
    let next = !state.is_click_through.load(Ordering::SeqCst);
    apply_click_through(&app, next)
}

#[tauri::command]
fn set_click_through(app: AppHandle, enable: bool) -> bool {
    apply_click_through(&app, enable)
}

#[tauri::command]
fn get_click_through(state: State<'_, MascotState>) -> bool {
    state.is_click_through.load(Ordering::SeqCst)
}

fn setup_tray(app: &AppHandle) -> tauri::Result<()> {
    let show_item = MenuItemBuilder::with_id("show", "Tampilkan Mooie").build(app)?;
    let mic_item = MenuItemBuilder::with_id("toggle_voice", "Mute / Unmute Mikrofon").build(app)?;
    let sleep_item =
        MenuItemBuilder::with_id("toggle_sleep", "Tidurkan / Bangunkan Mooie").build(app)?;
    let autostart_item = CheckMenuItemBuilder::with_id("autostart", "Jalan otomatis saat login")
        .checked(is_autostart_enabled())
        .build(app)?;
    let quit_item = MenuItemBuilder::with_id("quit", "Keluar").build(app)?;

    let menu = MenuBuilder::new(app)
        .item(&show_item)
        .separator()
        .item(&mic_item)
        .item(&sleep_item)
        .item(&autostart_item)
        .separator()
        .item(&quit_item)
        .build()?;

    let autostart_ref = autostart_item.clone();
    let icon = Image::from_bytes(include_bytes!("../../tray.png"))?;

    TrayIconBuilder::with_id("mooie-tray")
        .icon(icon)
        .tooltip("Mooie Desktop Mascot")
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
        .on_menu_event(move |app_handle, event| match event.id().as_ref() {
            "show" => show_main_window(app_handle),
            "toggle_voice" => notify_game_watcher("/api/toggle_voice"),
            "toggle_sleep" => notify_game_watcher("/api/toggle_sleep"),
            "autostart" => {
                let next = !is_autostart_enabled();
                set_autostart(next);
                let _ = autostart_ref.set_checked(next);
            }
            "quit" => app_handle.exit(0),
            _ => {}
        })
        .build(app)?;

    Ok(())
}

fn main() {
    // Hapus __COMPAT_LAYER (mis. HIGHDPIAWARE warisan python.exe) agar WebView2
    // tidak menolak HWND dengan HRESULT 0x80070578 (Invalid window handle).
    std::env::remove_var("__COMPAT_LAYER");

    std::panic::set_hook(Box::new(|info| {
        let log_path = std::env::temp_dir().join("mooie_tauri_panic.log");
        let _ = std::fs::write(&log_path, format!("PANIC: {}\n", info));
    }));

    let ctrl_alt = Some(Modifiers::CONTROL | Modifiers::ALT);
    let sc_click_through = Shortcut::new(ctrl_alt, Code::KeyT);
    let sc_voice = Shortcut::new(ctrl_alt, Code::KeyV);
    let sc_manual = Shortcut::new(ctrl_alt, Code::KeyM);
    let sc_sleep = Shortcut::new(ctrl_alt, Code::KeyS);
    let sc_realtime = Shortcut::new(ctrl_alt, Code::KeyR);
    let sc_game_agent = Shortcut::new(ctrl_alt, Code::KeyG);
    let sc_game_stop = Shortcut::new(ctrl_alt, Code::KeyK);
    let sc_browser_abort = Shortcut::new(ctrl_alt, Code::KeyX);
    let sc_roaming = Shortcut::new(ctrl_alt, Code::KeyW);

    let all_shortcuts = [
        sc_click_through,
        sc_voice,
        sc_manual,
        sc_sleep,
        sc_realtime,
        sc_game_agent,
        sc_game_stop,
        sc_browser_abort,
        sc_roaming,
    ];

    tauri::Builder::default()
        .manage(MascotState::default())
        .plugin(tauri_plugin_single_instance::init(|app, _args, _cwd| {
            show_main_window(app);
        }))
        .plugin(
            tauri_plugin_global_shortcut::Builder::new()
                .with_handler(move |app, shortcut, event| {
                    if event.state() != ShortcutState::Pressed {
                        return;
                    }
                    let state = app.state::<MascotState>();
                    let sleeping = state.is_sleeping.load(Ordering::SeqCst);

                    if shortcut == &sc_click_through {
                        let next = !state.is_click_through.load(Ordering::SeqCst);
                        apply_click_through(app, next);
                    } else if shortcut == &sc_sleep {
                        notify_game_watcher("/api/toggle_sleep");
                    } else if shortcut == &sc_browser_abort {
                        notify_all_endpoints("/api/browser_abort");
                    } else if sleeping {
                        // Shortcut aksi dikunci selama Mooie tidur
                        return;
                    } else if shortcut == &sc_voice {
                        notify_game_watcher("/api/toggle_voice");
                    } else if shortcut == &sc_manual {
                        notify_game_watcher("/api/manual_capture");
                    } else if shortcut == &sc_realtime {
                        notify_game_watcher("/api/toggle_realtime");
                    } else if shortcut == &sc_game_agent {
                        notify_game_watcher("/api/toggle_game_agent");
                    } else if shortcut == &sc_game_stop {
                        notify_game_watcher("/api/stop_game_agent");
                    } else if shortcut == &sc_roaming {
                        if let Some(win) = app.get_webview_window("main") {
                            let _ = win.emit("window:toggle-roaming-shortcut", ());
                        }
                    }
                })
                .build(),
        )
        .register_uri_scheme_protocol("mooieasset", |_ctx, request| {
            let origin_hdr = request
                .headers()
                .get(header::ORIGIN)
                .and_then(|v| v.to_str().ok());
            let allow_origin = allowed_mooieasset_origin(origin_hdr);

            if request.method() == Method::OPTIONS {
                return Response::builder()
                    .status(StatusCode::NO_CONTENT)
                    .header(header::ACCESS_CONTROL_ALLOW_ORIGIN, allow_origin)
                    .header(header::VARY, "Origin")
                    .header(header::ACCESS_CONTROL_ALLOW_METHODS, "GET, OPTIONS")
                    .header(header::ACCESS_CONTROL_ALLOW_HEADERS, "Content-Type, Range")
                    .body(Vec::new())
                    .unwrap();
            }

            let raw_path = request.uri().path().trim_start_matches('/');
            let file_name = raw_path.strip_prefix("assets/").unwrap_or(raw_path);

            if let Some(file_path) = resolve_vrm_file(file_name) {
                if let Ok(bytes) = std::fs::read(&file_path) {
                    return Response::builder()
                        .status(StatusCode::OK)
                        .header(header::CONTENT_TYPE, "model/gltf-binary")
                        .header(header::ACCESS_CONTROL_ALLOW_ORIGIN, allow_origin)
                        .header(header::VARY, "Origin")
                        .header(header::CACHE_CONTROL, "public, max-age=3600")
                        .body(bytes)
                        .unwrap();
                }
            }

            Response::builder()
                .status(StatusCode::NOT_FOUND)
                .header(header::ACCESS_CONTROL_ALLOW_ORIGIN, allow_origin)
                .header(header::VARY, "Origin")
                .body(b"VRM asset not found".to_vec())
                .unwrap()
        })
        .invoke_handler(tauri::generate_handler![
            close_window,
            set_sleeping,
            get_size,
            set_size,
            move_by,
            set_position,
            get_bounds,
            get_displays,
            toggle_click_through,
            set_click_through,
            get_click_through,
        ])
        .setup(move |app| {
            let handle = app.handle();

            if let Err(err) = setup_tray(handle) {
                eprintln!("[Tray] Gagal membuat system tray: {}", err);
            }

            let gs = app.global_shortcut();
            for sc in &all_shortcuts {
                if let Err(err) = gs.register(*sc) {
                    eprintln!("[Shortcut] Gagal mendaftarkan {:?}: {}", sc, err);
                }
            }

            // Buat jendela utama dengan `visible(true)` langsung pada posisi pojok kanan-bawah
            // agar WebView2 controller pada Windows selalu mendapat HWND aktif (mencegah 0x80070578).
            let mut builder = WebviewWindowBuilder::new(
                app,
                "main",
                WebviewUrl::App("index.html".into()),
            )
            .title("Mooie Desktop Mascot")
            .inner_size(DEFAULT_WIDTH, DEFAULT_HEIGHT)
            .min_inner_size(120.0, 180.0)
            .max_inner_size(1200.0, 1600.0)
            .resizable(true)
            .decorations(false)
            .transparent(true)
            .shadow(false)
            .always_on_top(true)
            .skip_taskbar(true)
            .visible(true)
            .additional_browser_args(
                "--autoplay-policy=no-user-gesture-required --disable-gpu-watchdog --disable-gpu-process-crash-limit --use-angle=d3d11 --force_high_performance_gpu",
            );

            if let Some((init_x, init_y)) = compute_initial_logical_position(app) {
                builder = builder.position(init_x, init_y);
            }

            let win = builder.build()?;
            position_window_initial(&win);

            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("Gagal menjalankan Mooie Desktop Mascot (Tauri)");
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_vrm_filenames_strictly() {
        assert!(is_valid_vrm_filename("Mooie_Avatar.vrm"));
        assert!(is_valid_vrm_filename("Mooie_Hangout_Avatar.vrm"));
        assert!(is_valid_vrm_filename("model-v1.2.VRM"));

        assert!(!is_valid_vrm_filename(""));
        assert!(!is_valid_vrm_filename(".vrm"));
        assert!(!is_valid_vrm_filename("../Mooie_Avatar.vrm"));
        assert!(!is_valid_vrm_filename("sub/Mooie_Avatar.vrm"));
        assert!(!is_valid_vrm_filename(r"sub\Mooie_Avatar.vrm"));
        assert!(!is_valid_vrm_filename("C:Mooie_Avatar.vrm"));
        assert!(!is_valid_vrm_filename("Mooie_Avatar.vrm:ads"));
        assert!(!is_valid_vrm_filename("a..b.vrm"));
        assert!(!is_valid_vrm_filename("server.py"));
    }

    #[test]
    fn restricts_mooieasset_cors_origin_to_tauri() {
        assert_eq!(
            allowed_mooieasset_origin(Some("http://tauri.localhost")),
            "http://tauri.localhost"
        );
        assert_eq!(
            allowed_mooieasset_origin(Some("https://tauri.localhost")),
            "https://tauri.localhost"
        );
        assert_eq!(
            allowed_mooieasset_origin(Some("tauri://localhost")),
            "tauri://localhost"
        );
        assert_eq!(
            allowed_mooieasset_origin(Some("https://evil.example")),
            "http://tauri.localhost"
        );
        assert_eq!(allowed_mooieasset_origin(None), "http://tauri.localhost");
    }
}
