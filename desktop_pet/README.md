# Mooie 3D Desktop Mascot (Tauri v2 + Fallback Electron)

Desktop Pet adalah aplikasi maskot 3D **VRM 1.0** berlatar transparan (*always-on-top*) yang beroperasi di atas desktop dan jendela permainan Windows. Komponen ini terhubung secara waktu nyata ke `server.py` (WebSocket `:8000`) untuk menerima audio TTS, *lip-sync*, ekspresi, dan balon teks, serta ke `game_watcher.py` (HTTP lokal `:8001`) untuk meneruskan sinyal pintasan global dan memantau status privasi mikrofon maupun mode tidur.

---

## Arsitektur

- **Runtime Utama — Tauri v2 (`src-tauri/`)**:
  - Dibangun dengan Rust dan **Windows Native WebView2 DirectComposition** untuk transparansi penuh tanpa dekorasi jendela serta konsumsi CPU/GPU yang efisien.
  - Menyediakan protokol kustom `mooieasset://` dengan pengamanan *path traversal* untuk memuat berkas `.vrm` langsung dari direktori root proyek.
  - Mendaftarkan 9 pintasan global sistem, proteksi *single-instance*, serta **System Tray** native (menampilkan jendela, mute/unmute mikrofon, toggle mode tidur, opsi jalan otomatis saat login Windows, dan keluar).
- **Frontend 3D Modular (`renderer.js` dan `js/`)**:
  - `js/motion_controllers.js`: 19 preset ekspresi dan emosi, siklus *idle* 3 fase, `DirectBoneController`, serta fitur *Desktop Roaming* lintas monitor.
  - `js/sleep_system.js`: Properti kasur 3D *low-poly*, pose tidur dinamis (`12 FPS`), efek bintang kasur, dan partikel `Zzz`.
  - `js/lighting.js`: Pencahayaan anime 3-titik adaptif mengikuti waktu lokal (Siang, *Golden Hour*, Malam, Fajar).
  - **Adaptive FPS**: Penyesuaian laju bingkai dinamis — **60 FPS** saat berbicara/interaksi aktif, **30 FPS** saat kondisi *idle*, dan **12 FPS** saat mode tidur.
- **Fallback Darurat — Electron (`main.js` dan `preload.js`)**:
  - Tetap tersedia apabila binary Tauri v2 belum dikompilasi, atau bila runtime Electron dipilih secara eksplisit melalui argumen `--electron` maupun pengaturan *Pet Runtime* pada Mooie Control Center.

---

## Lokasi File Avatar 3D (`.vrm`)

Letakkan berkas avatar berformat VRM 1.0 pada **direktori root proyek** (satu tingkat di atas direktori `desktop_pet/`, yaitu `../Mooie_Avatar.vrm`):

- `Mooie_Avatar.vrm` — **wajib** (model avatar utama).
- `Mooie_Hangout_Avatar.vrm` — **opsional** (model avatar alternatif untuk fitur penggantian pakaian).

Protokol `mooieasset://` akan mencari berkas pada direktori aset lokal terlebih dahulu, lalu menelusuri ke direktori root proyek secara otomatis sehingga tidak diperlukan duplikasi file `.vrm`.

---

## Kompilasi dan Cara Menjalankan

### 1. Pemasangan Dependensi dan Build Binary Tauri v2

Jalankan dari direktori `desktop_pet/`:

```powershell
npm install
.\build_tauri.bat
```

Skrip `build_tauri.bat` secara otomatis mengeksekusi `sync_tauri_ui.py` untuk menyinkronkan aset frontend ke `src-tauri\ui_dist`, lalu mengompilasi binary release ke `desktop_pet\src-tauri\target\release\mooie-desktop-pet.exe`.

### 2. Menjalankan Melalui Mooie Control Center (Direkomendasikan)

Untuk penggunaan operasional harian bersama seluruh layanan lainnya, jalankan **`Mooie AI.exe`** (Mooie Control Center) di direktori root proyek. Control Center mengelola peluncuran Desktop Pet secara otomatis setelah `server.py` siap, menyediakan pilihan runtime `tauri` atau `electron`, serta memiliki tombol kompilasi ulang Desktop Pet pada menu *Developer Tools*.

### 3. Menjalankan Secara Mandiri (Standalone)

Gunakan salah satu metode berikut dari direktori root proyek:

- Peluncur cepat Tauri v2:
  ```powershell
  .\start_pet_tauri.bat
  ```
- Peluncur otomatis Python (memilih Tauri v2 bila binary tersedia, lalu fallback Electron):
  ```powershell
  .\.venv\Scripts\python.exe desktop_pet\desktop_pet.py
  ```
- Argumen eksplisit:
  - `--tauri` — memaksa penggunaan binary Tauri v2 (`mooie-desktop-pet.exe`).
  - `--electron` — memaksa penggunaan runtime fallback Electron.

---

## Ringkasan Pintasan Global

| Pintasan | Aksi yang Diteruskan | Aktif Saat Tidur |
| :--- | :--- | :--- |
| `Ctrl + Alt + T` | Toggle mode tembus pandang (*Click-Through*) jendela Desktop Pet | Ya |
| `Ctrl + Alt + S` | Toggle mode tidur / bangun melalui `/api/toggle_sleep` (`:8001`) | Ya |
| `Ctrl + Alt + X` | Hentikan sesi otomasi peramban Playwright melalui `/api/browser_abort` (`:8000` & `:8001`) | Ya |
| `Ctrl + Alt + V` | Toggle mikrofon / rekam suara melalui `/api/toggle_voice` (`:8001`) | Dikunci pada Desktop Pet (membangunkan via Game Watcher) |
| `Ctrl + Alt + M` | Pengamatan layar manual satu kali melalui `/api/manual_capture` (`:8001`) | Tidak |
| `Ctrl + Alt + R` | Toggle pengamatan layar real-time melalui `/api/toggle_realtime` (`:8001`) | Tidak |
| `Ctrl + Alt + G` | Toggle agen permainan otomatis melalui `/api/toggle_game_agent` (`:8001`) | Tidak |
| `Ctrl + Alt + K` | *Killswitch* penghentian agen permainan melalui `/api/stop_game_agent` (`:8001`) | Tidak |
| `Ctrl + Alt + W` | Toggle *Desktop Roaming* lintas monitor pada renderer 3D | Tidak |
