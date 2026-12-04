# Mooie Control Center

Mooie Control Center is the native desktop supervisor and centralized configuration hub for **Mooie Virtual AI**. Built with **Tauri v2 (Rust)** on the system layer and **React 19 + TypeScript + Vite 6 + Tailwind CSS v4** on the WebView layer, it compiles and deploys to the repository root as **`Mooie AI.exe`**.

---

## Technical Architecture

### 1. Rust Native Backend (`src-tauri/src/`)

| Module | Core Responsibilities |
| :--- | :--- |
| `main.rs` | Registers 20 Tauri IPC commands, single-instance window focus, native System Tray (*Open Control Center*, *Start All*, *Stop All*, *Quit*), persisted settings (`control_center_settings.json`), minimize-to-tray behavior while services are running, and optional `--no-autostart` launch flag. |
| `process_manager.rs` | Lifecycle supervisor for 4 managed services (`server`, `desktop_pet`, `game_watcher`, `discord_bot`), ordered startup (`server` health check up to 20s before launching dependents), verified cleanup of stale Mooie port listeners via `sysinfo`, subtree RAM telemetry, 2,000-line per-service log ring buffer + secret redaction + `build` stream, and direct Rust invocation for Desktop Pet builds. |
| `win_job.rs` | Assigns child processes to a **Windows Job Object** (`JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE`) so all child services terminate cleanly on exit; provides elevation checks (`is_elevated`) and UAC relaunch (`relaunch_as_admin`). |
| `env_store.rs` | Atomic, line-preserving `.env` reader and writer (`.env.tmp` -> atomic rename) that preserves comments, blank lines, ordering, and quoting while enforcing a strict key allowlist. Five secret keys (`NINEROUTER_API_KEY`, `GROQ_API_KEY`, `FISH_API_KEY`, `FISH_MODEL_ID`, `DISCORD_BOT_TOKEN`) stay masked in `load_config` and are only revealed explicitly via `reveal_secret`. |
| `bridge_client.rs` | Local HTTP client (`ureq`, `.redirects(0)`, 3s timeout) restricted strictly to `127.0.0.1:8000` and `127.0.0.1:8001` for `/api/config/reload`, 9router endpoint connectivity tests, and runtime telemetry/action proxying. |
| `file_watcher.rs` | Optional `.py` development watcher (disabled by default, 1.2s debounce via `notify`) that selectively restarts impacted services while ignoring `.venv`, `database`, `tests`, `control_center`, and non-Python files. |

### 2. WebView Frontend (`src/`)

- **Stack**: React 19.1, TypeScript 5.8, Vite 6.3, and Tailwind CSS v4.
- **Typography & Icons**: Offline `@fontsource/fira-sans`, `@fontsource/fira-code`, and `lucide-react`.
- **IPC Integration**: All system commands, process actions, and `.env` updates run through typed `@tauri-apps/api` wrappers mapped 1:1 to Rust handlers, with a safe preview fallback when viewed in a standalone browser.

---

## 5-Group Sidebar Navigation

| Sidebar Group | Sub-Pages | Summary |
| :--- | :--- | :--- |
| **Studio Deck** | `Services & Control`, `Live Status & Memory` | Per-service and bulk Start/Stop/Restart controls, Desktop Pet runtime switcher (`tauri` / `electron`), *Auto-Start on Launch* toggle, PID/RAM/uptime telemetry, and companion memory overview. |
| **Live Console** | `All Logs`, `Server (:8000)`, `Desktop Pet`, `Game Watcher (:8001)`, `Discord Bot` | Real-time console streaming up to 2,000 lines per service plus the `build` channel, severity filters, error count badges, search, auto-scroll lock, copy, and clear. |
| **Stream & Persona** | `YouTube Live Co-Host`, `Identity & Idle`, `Avatar & Sleep` | Dynamic YouTube Live URL connect/disconnect, user name privacy filters, subconscious idle settings, root `.vrm` file discovery, and sleep schedule controls. |
| **Voice & Audio** | `Mic & Voice Mode`, `VAD & Anti-Hallucination` | Live Windows audio input selector, `turn_based`/`duplex` switch, fan filter & auto-gain toggles, VAD threshold sliders, and Whisper hallucination blocklist editor. |
| **System & Skills** | `Game Watcher & Admin`, `Skills & Maintenance`, `Developer Tools`, `API Vault` | Target display & capture sizing, UAC Administrator elevation, weekly backup / Playwright / Coding / Piano toggles, `.py` dev auto-reload watcher, Desktop Pet rebuild action, and masked API credential vault with 9router connectivity test. |

---

## Prerequisites

- Windows 10/11 (64-bit) with Microsoft Edge WebView2 Runtime
- Node.js 18+ and npm
- Rust Toolchain (`rustup` and `cargo`) with Windows target support (MSVC or TDM-GCC-64/GNU)

---

## Development Mode

1. Install frontend dependencies in `control_center/`:
   ```powershell
   cd control_center
   npm install
   ```
2. Run TypeScript typechecking:
   ```powershell
   npm run typecheck
   ```
3. Start the Vite dev server on `http://localhost:5173`:
   ```powershell
   npm run dev
   ```
4. In a second terminal, launch the Tauri debug shell (`--no-autostart` is recommended while iterating on UI):
   ```powershell
   cd control_center\src-tauri
   cargo run -- --no-autostart
   ```

---

## Production Release Build

Run the integrated build script from the repository root:

```powershell
.\control_center\build_control_center.bat
```

Build stages:
1. **`[1/3]` Install Frontend Dependencies**: Runs `npm ci` when `package-lock.json` is present, or `npm install`.
2. **`[2/3]` Build Vite + TypeScript**: Runs `tsc --noEmit` and `vite build`.
3. **`[3/3]` Compile Tauri v2 Binary**: Runs `cargo build --release` in `control_center\src-tauri`, then copies `mooie-control-center.exe` to **`Mooie AI.exe`** and **`WebView2Loader.dll`** to the repository root.

Launch afterward via `.\start_control_center.bat` or by opening **`Mooie AI.exe`** directly.

> **Note:** Ensure no running instance of `Mooie AI.exe` (including in the System Tray) holds a file lock before rebuilding.

---

## Automated Tests

Verify all Rust backend unit tests (`env_store`, `process_manager`, `file_watcher`, `bridge_client`, settings persistence):

```powershell
cargo test --manifest-path control_center\src-tauri\Cargo.toml
```

Verify frontend TypeScript compilation:

```powershell
npm --prefix control_center run typecheck
```
