# Mooie Control Center

Mooie Control Center adalah aplikasi desktop supervisor dan pusat konfigurasi terpadu untuk ekosistem **Mooie Virtual AI**. Aplikasi ini dibangun menggunakan **Tauri v2 (Rust)** pada lapisan sistem dan **React 19 + TypeScript + Vite 6 + Tailwind CSS v4** pada lapisan antarmuka pengguna, serta didistribusikan ke direktori root proyek sebagai **`Mooie AI.exe`**.

---

## Arsitektur Teknis

### 1. Backend Native Rust (`src-tauri/src/`)

| Modul | Tanggung Jawab Utama |
| :--- | :--- |
| `main.rs` | Registrasi 20 perintah IPC Tauri, proteksi *single-instance*, System Tray native (*Buka Control Center*, *Start All*, *Stop All*, *Keluar*), persistensi pengaturan (`control_center_settings.json`), perilaku *minimize-to-tray* ketika layanan masih aktif, serta dukungan *auto-start* saat peluncuran (`--no-autostart` untuk menonaktifkan pada sesi tertentu). |
| `process_manager.rs` | Supervisor siklus hidup 4 layanan (`server`, `desktop_pet`, `game_watcher`, `discord_bot`), urutan startup terkendali (`server` divalidasi melalui `/api/health` hingga 20 detik sebelum layanan lain dimulai), pembersihan listener port menggantung, pemantauan memori pohon proses (*subtree memory*) via `sysinfo`, ring buffer log 2.000 baris per layanan + kanal `build`, serta fitur kompilasi ulang Desktop Pet. |
| `win_job.rs` | Isolasi proses turunan menggunakan **Windows Job Object** dengan flag `JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE` sehingga seluruh layanan anak terhenti bersih saat Control Center ditutup; deteksi status elevasi dan fitur luncur ulang sebagai Administrator melalui UAC (`relaunch_as_admin`). |
| `env_store.rs` | Pembaca dan penulis file `.env` secara atomik (`.env.tmp` -> *atomic rename*) yang mempertahankan seluruh komentar, baris kosong, dan gaya kutip asli. Nilai 5 kunci rahasia (`NINEROUTER_API_KEY`, `GROQ_API_KEY`, `FISH_API_KEY`, `FISH_MODEL_ID`, `DISCORD_BOT_TOKEN`) disamarkan secara bawaan oleh `load_config` dan hanya dapat ditampilkan atas permintaan eksplisit melalui `reveal_secret`. Menyediakan pemetaan kunci *hot-reload* versus kunci yang memerlukan *restart* layanan. |
| `bridge_client.rs` | Klien HTTP lokal (`ureq`) ke `127.0.0.1:8000` dan `127.0.0.1:8001` untuk memicu `POST /api/config/reload`, menguji konektivitas endpoint 9router, serta menjadi proksi aman untuk permintaan telemetri dan kontrol runtime. |
| `file_watcher.rs` | Pemantau perubahan file `.py` opsional bagi pengembang (nonaktif secara bawaan, *debounce* 1,2 detik berbasis crate `notify`) yang memulai ulang layanan terdampak secara selektif tanpa menyentuh direktori yang diabaikan (`.venv`, `database`, `tests`, `control_center`, dan lain-lain). |

### 2. Frontend WebView (`src/`)

- **Kerangka Kerja**: React 19.1, TypeScript 5.8, Vite 6.3, dan Tailwind CSS v4.
- **Tipografi dan Ikon**: `@fontsource/fira-sans`, `@fontsource/fira-code`, dan `lucide-react`.
- **Komunikasi IPC**: Seluruh aksi sistem, manajemen layanan, dan penyimpanan konfigurasi berjalan melalui `@tauri-apps/api` menuju handler Rust terverifikasi.

---

## Struktur 5 Kelompok Ruang Kerja Sidebar

Antarmuka Control Center dibagi menjadi 5 kelompok navigasi yang dapat diciutkan pada panel sisi kiri:

| Kelompok Sidebar | Sub-Halaman | Ringkasan Fungsi |
| :--- | :--- | :--- |
| **Studio Deck** | `Services & Control`, `Live Status & Memory` | Kontrol Start/Stop/Restart per layanan maupun massal, pemilihan runtime Desktop Pet (`tauri` / `electron`), sakelar *Auto-Start on Launch*, serta pemantauan status kesehatan, PID, *uptime*, dan konsumsi memori. |
| **Live Console** | `All Logs`, `Server (:8000)`, `Desktop Pet`, `Game Watcher (:8001)`, `Discord Bot` | Penampil log waktu nyata hingga 2.000 baris per layanan beserta kanal log `build`, filter tingkat pesan (`info`, `warn`, `error`), indikator lencana error per layanan, dan pembersihan log. |
| **Stream & Persona** | `YouTube Live Co-Host`, `Identity & Idle`, `Avatar & Sleep` | Koneksi/diskoneksi siaran YouTube Live secara dinamis, pengaturan privasi nama pengguna dan monolog bawah sadar, pemindaian file `.vrm` di root proyek, serta konfigurasi dan kontrol manual jadwal tidur. |
| **Voice & Audio** | `Mic & Voice Mode`, `VAD & Anti-Hallucination` | Pemilihan perangkat input mikrofon aktif, peralihan mode `turn_based`/`duplex`, sakelar filter derau kipas dan *auto-gain*, serta penyetelan parameter VAD dan daftar blokir halusinasi Whisper. |
| **System & Skills** | `Game Watcher & Admin`, `Skills & Maintenance`, `Developer Tools`, `API Vault` | Konfigurasi monitor target, resolusi capture, deteksi layar statis, elevasi Administrator UAC, manajemen backup mingguan dan skill Playwright/Piano, pemantau auto-reload `.py`, kompilasi ulang Desktop Pet, serta brankas kredensial API tersamar dengan uji koneksi 9router. |

---

## Prasyarat Pengembangan

- Windows 10/11 (64-bit) dengan Microsoft Edge WebView2 Runtime.
- Node.js 18+ dan npm.
- Rust Toolchain (`rustup` dan `cargo`) dengan dukungan target Windows (MSVC atau TDM-GCC-64/GNU).

---

## Mode Pengembangan (Development Mode)

1. Pasang dependensi frontend pada direktori `control_center/`:
   ```powershell
   cd control_center
   npm install
   ```
2. Jalankan pemeriksaan tipe TypeScript bila diperlukan:
   ```powershell
   npm run typecheck
   ```
3. Jalankan server pengembangan Vite pada `http://localhost:5173`:
   ```powershell
   npm run dev
   ```
4. Pada terminal kedua, luncurkan shell Tauri v2 dalam mode debug dari `control_center/src-tauri/` (disarankan menambahkan `--no-autostart` selama sesi pengembangan antarmuka):
   ```powershell
   cd control_center\src-tauri
   cargo run -- --no-autostart
   ```

---

## Kompilasi Build Release

Jalankan skrip build otomatis dari direktori root proyek:

```powershell
.\control_center\build_control_center.bat
```

Skrip tersebut menjalankan tiga tahapan build beserta penyalinan otomatis ke direktori root:
1. **`[1/3]` Pemasangan Dependensi Frontend**: Menjalankan `npm ci` bila `package-lock.json` tersedia, atau `npm install`.
2. **`[2/3]` Build Frontend Vite + TypeScript**: Menjalankan pemeriksaan tipe (`tsc --noEmit`) dan bundling produksi Vite (`vite build`).
3. **`[3/3]` Kompilasi Release Binary Tauri v2**: Menjalankan `cargo build --release` pada `control_center\src-tauri`, diikuti penyalinan otomatis `mooie-control-center.exe` menjadi **`Mooie AI.exe`** serta penyalinan **`WebView2Loader.dll`** ke direktori root proyek.

Setelah kompilasi selesai, aplikasi dapat dijalankan melalui `.\start_control_center.bat` atau dengan membuka **`Mooie AI.exe`** langsung pada direktori root proyek.

> **Catatan:** Pastikan tidak ada instansi `Mooie AI.exe` yang sedang berjalan (termasuk di System Tray) sebelum menjalankan skrip build agar proses penyalinan file tidak ditolak oleh sistem operasi.

---

## Pengujian Otomatis

Verifikasi seluruh unit test backend Rust (mencakup `env_store`, `process_manager`, `file_watcher`, `bridge_client`, dan persistensi pengaturan):

```powershell
cargo test --manifest-path control_center\src-tauri\Cargo.toml
```

Verifikasi kompilasi tipe TypeScript pada frontend:

```powershell
npm --prefix control_center run typecheck
```
