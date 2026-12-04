# Mooie 3D Desktop Mascot (Tauri v2 + Electron Fallback)

Transparent VRM 1.0 3D desktop mascot floating cleanly over the Windows desktop and games, connected in real time to `server.py` (WebSocket `:8000`) and `game_watcher.py` (HTTP `:8001`).

## Architecture

- **Primary — Tauri v2 (`src-tauri/`)**: Rust + Windows WebView2 DirectComposition, true alpha transparency, compact native binary (~4.4 MB), 9 global hotkeys (`Ctrl+Alt+T/V/M/S/R/G/K/X/W`), native System Tray, strict CSP, and scoped `mooieasset://` VRM asset loading.
- **Modular 3D Frontend (`renderer.js` + `js/`)**:
  - `js/motion_controllers.js` — 19 emotion presets, 3-phase organic idle loop, `DirectBoneController`, and multi-monitor *Desktop Roaming*.
  - `js/sleep_system.js` — Low-poly 3D bed, dynamic `12 FPS` sleep pose, floating headboard star, and `Zzz` particles.
  - `js/lighting.js` — Time-of-day adaptive 3-point anime lighting (Day, Golden Hour, Night, Dawn).
  - Adaptive FPS: **60 FPS** active/speaking, **30 FPS** idle, **12 FPS** sleep mode.
- **Emergency Fallback — Electron (`main.js` + `preload.js`)**: Sandboxed fallback launcher available via `python desktop_pet/desktop_pet.py --electron` when the Tauri binary has not been compiled.

## Build and Launch

1. Install Three.js and Three-VRM dependencies inside `desktop_pet/`:
   ```powershell
   npm --prefix desktop_pet install
   ```
2. Place `Mooie_Avatar.vrm` (and optionally `Mooie_Hangout_Avatar.vrm`) in the **repository root directory** (`../Mooie_Avatar.vrm`).
3. Compile the Tauri v2 release executable from the repository root:
   ```powershell
   .\desktop_pet\build_tauri.bat
   ```
4. Launch standalone or via **Mooie Control Center (`Mooie AI.exe`)**:
   ```powershell
   .\.venv\Scripts\python.exe desktop_pet\desktop_pet.py
   ```
   Pass `--tauri` to enforce Tauri v2 or `--electron` to force Electron fallback mode.
