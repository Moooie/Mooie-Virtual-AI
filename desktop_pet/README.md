# Mooie 3D Desktop Mascot (Tauri v2 + Fallback Electron)

Desktop pet 3D VRM 1.0 transparan yang mengapung di atas desktop dan game Windows, terhubung secara real-time ke `server.py` (WebSocket `:8000`) dan `game_watcher.py` (HTTP `:8001`).

## Arsitektur

- **Utama — Tauri v2 (`src-tauri/`)**: Rust + Windows Native WebView2 DirectComposition, transparan penuh, ringan (~4.3 MiB binary), mendukung 9 global hotkeys (`Ctrl+Alt+T/V/M/S/R/G/K/X/W`) dan System Tray native.
- **Frontend 3D Modular (`renderer.js` + `js/`)**:
  - `js/motion_controllers.js` — 19 preset emosi, siklus idle 3-fase, `DirectBoneController`, dan *Desktop Roaming* lintas monitor.
  - `js/sleep_system.js` — kasur 3D low-poly, pose tidur dinamis (`12 FPS`), bintang kasur, dan partikel `Zzz`.
  - `js/lighting.js` — pencahayaan anime 3-titik adaptif (Siang, Golden Hour, Malam, Fajar).
  - Adaptive FPS: **60 FPS** saat aktif, **30 FPS** saat idle, **12 FPS** saat tidur.
- **Fallback Darurat — Electron (`main.js` + `preload.js`)**: Tetap tersedia jika binary Tauri belum dibuild (`python desktop_pet/desktop_pet.py --electron`).

## Cara Build & Menjalankan

1. Pastikan dependensi Three.js & Three-VRM terpasang:
   ```bash
   npm install
   ```
2. Letakkan `Mooie_Avatar.vrm` (dan opsional `Mooie_Hangout_Avatar.vrm`) di **root folder proyek** (`../Mooie_Avatar.vrm`).
3. Build binary release Tauri v2:
   ```bat
   build_tauri.bat
   ```
4. Jalankan lewat launcher otomatis:
   ```bash
   python desktop_pet.py
   ```
   Gunakan `--tauri` untuk memaksa Tauri v2 atau `--electron` untuk fallback Electron.
