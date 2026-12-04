# Mooie Virtual AI

Mooie Virtual AI adalah platform asisten virtual anime 3D multi-platform untuk Windows yang menggabungkan avatar **VRM 1.0** (Three.js + `@pixiv/three-vrm`), sintesis suara **Text-to-Speech (Fish Audio)**, pengenalan suara **Speech-to-Text (Groq Whisper)**, model bahasa dan visi multi-modal melalui **9router** (kompatibel dengan OpenAI API), serta memori jangka panjang berbasis **SQLite FTS5 + Hybrid Search** offline.

Seluruh ekosistem layanan dikelola secara terpusat oleh **Mooie Control Center (`Mooie AI.exe`)**, sebuah aplikasi supervisor desktop berbasis Tauri v2 yang menjamin orkestrasi layanan, pengelolaan konfigurasi `.env` secara atomik, pemantauan log waktu nyata, serta terminasi proses anak secara bersih melalui Windows Job Object.

---

## Ringkasan Kapabilitas Utama

| Komponen | Teknologi Inti | Fungsi Utama |
| :--- | :--- | :--- |
| **Mooie Control Center (`Mooie AI.exe`)** | Tauri v2 (Rust), React 19, TypeScript, Tailwind CSS v4 | Supervisor terpusat untuk 4 layanan, proteksi Windows Job Object (`KILL_ON_JOB_CLOSE`), konsol log 2.000 baris per layanan, editor `.env` atomik dengan API Vault, *hot-reload* konfigurasi, dan pemantau pengembangan `.py`. |
| **Desktop Pet 3D VRM (`desktop_pet/`)** | Tauri v2 (WebView2 DirectComposition), Three.js, `@pixiv/three-vrm`, Fallback Electron | Overlay avatar 3D transparan *always-on-top*, *per-pixel click-through*, 19 preset emosi, animasi prosedural, *desktop roaming* lintas monitor, pencahayaan 3-titik adaptif, Adaptive FPS (`60/30/12 FPS`), kasur 3D saat tidur, dan 9 pintasan global. |
| **Web Companion & PWA (`index.html`, `web/`)** | HTML5, ES Modules, WebSocket (`:8000`), Service Worker | Antarmuka peramban dan PWA dengan streaming LLM ke TTS FIFO berlatensi rendah, render Markdown, penggantian pakaian avatar, latar dinamis, Companion Drawer (riwayat, kedekatan, preferensi, jurnal), serta middleware keamanan statis. |
| **Game Watcher & Voice VAD (`game_watcher/`)** | Python, `mss`, `sounddevice`, DSP Audio, HTTP Micro-Server (`:8001`) | Pengamatan layar dual-monitor dengan deteksi layar statis, percakapan suara dua arah *hands-free* (VAD pita suara, filter derau kipas, anti-halusinasi Whisper, mode `turn_based` & `duplex`), jadwal tidur otomatis, dan agen permainan VLA dengan *killswitch*. |
| **YouTube Live Co-Host (`modules/youtube_chat.py`)** | `pytchat`, Zero-Trust Privilege Separation | Pembaca obrolan langsung YouTube yang terisolasi penuh dari otomasi Windows dan eksekusi skill, dilengkapi sanitasi anti-*prompt injection*, penyaring spam/tautan berbahaya, dan kurasi pesan penonton. |
| **Discord Bot (`discord_bot.py`)** | `discord.py[voice]`, `PyNaCl`, `discord-ext-voice-recv` | Balasan teks dan pesan suara MP3 pada kanal teks, ekstraksi lampiran (PDF, DOCX, XLSX, PPTX, kode sumber, gambar), serta percakapan suara waktu nyata pada Voice Channel (`!join` / `/join`). |
| **Memori Hibrida Offline (`modules/db.py`, `memory.py`, `hybrid_search.py`)** | SQLite FTS5, TF-IDF Offline | Pencarian memori hibrida tanpa ketergantungan layanan vektor eksternal, mikro-ekstraktor fakta asinkron, *Pre-Retention Distiller* ke `long_term_facts`, serta retensi otomatis 7 hari (`AUTO_DELETE_DAYS`). |
| **Sistem Skill Modular (`skills/`)** | Python Plugin Registry, Playwright, Windows DPAPI | Backup mingguan terotomatisasi (enkripsi `.env` berbasis Windows DPAPI), otomasi peramban Playwright dengan *privacy guard* dan *killswitch* (`Ctrl+Alt+X`), Coding Agent berbasis sandbox proyek, serta modul Piano Virtual. |

---

## Alur Kerja dan Arsitektur Mooie

### Diagram Arsitektur Runtime

```mermaid
flowchart TB
    subgraph Supervisor["Orkestrasi Terpusat (Windows)"]
        CC["Mooie AI.exe (Control Center Supervisor & Windows Job Object)"]
        ENV[".env (Atomic Store & API Vault)"]
        CC <-->|"Baca/Tulis Atomik"| ENV
    end

    subgraph Services["4 Layanan Terkelola"]
        SRV["server.py (HTTP + WebSocket :8000)"]
        PET["mooie-desktop-pet.exe (Desktop Pet 3D VRM)"]
        GW["game_watcher.py (Vision, VAD, YouTube, Local API :8001)"]
        BOT["discord_bot.py (Discord Text & Voice Bot)"]
    end

    CC -->|"1. Start & Cek /api/health"| SRV
    CC -->|"2. Start"| PET
    CC -->|"3. Start"| GW
    CC -->|"4. Start"| BOT
    CC -.->|"POST /api/config/reload (Hot-Reload)"| SRV
    CC -.->|"POST /api/config/reload (Hot-Reload)"| GW

    subgraph Inputs["Saluran Input"]
        MIC["Mikrofon (VAD Pita Suara & Groq Whisper STT)"]
        WEB["Web Companion & PWA (Browser / Cloudflare Tunnel)"]
        DISC_IN["Discord (Kanal Teks, Lampiran & Voice Channel)"]
        YT["YouTube Live Chat (Zero-Trust Isolated)"]
        SCR["Dual-Monitor Vision (mss + Static Screen Detection)"]
    end

    subgraph Core["Pemrosesan Inti"]
        LLM["9router LLM / VLM (OpenAI-Compatible)"]
        MEM["Hybrid Memory (SQLite FTS5 + TF-IDF + Distiller)"]
        SKL["Modular Skills (Backup, Browser, Coding, Piano)"]
    end

    subgraph Outputs["Saluran Output"]
        TTS["Fish Audio TTS"]
        VRM["Lip-Sync, Ekspresi & Animasi 3D VRM"]
        BBL["Speech Bubble & Thought Bubble"]
        DISC_OUT["Pesan Teks & Audio Discord"]
    end

    MIC --> GW
    SCR --> GW
    YT --> GW
    WEB <-->|"HTTP / WS :8000"| SRV
    DISC_IN --> BOT
    PET -->|"Shortcut HTTP :8001"| GW
    GW <-->|"Speak / Status HTTP :8000"| SRV

    SRV <--> LLM
    GW <--> LLM
    BOT <--> LLM
    SRV <--> MEM
    GW <--> MEM
    BOT <--> MEM
    SRV <--> SKL
    GW <--> SKL

    LLM --> TTS
    TTS -->|"WebSocket :8000"| VRM
    SRV -->|"WebSocket :8000"| BBL
    TTS --> DISC_OUT
    BOT --> DISC_OUT
```

### Penjelasan Alur Pipeline

1. **Alur Percakapan Suara (Voice VAD & Duplex)**
   - `game_watcher.py` menangkap aliran audio mikrofon melalui `sounddevice` lalu memprosesnya lewat `voice_vad.py` menggunakan filter *high-pass* (bawaan 200 Hz), penyaring derau kipas, serta evaluasi energi pada pita suara manusia (200–3800 Hz).
   - Segmen audio yang lolos ambang durasi dan proporsi vokal dikirim ke **Groq Whisper** dengan gerbang anti-halusinasi (`STT_HALLUCINATION_BLOCKLIST`, `STT_NO_SPEECH_MAX`).
   - Teks hasil transkripsi diproses oleh LLM melalui **9router** dengan konteks dari memori hibrida SQLite, lalu disintesis menjadi suara melalui **Fish Audio TTS** dan dikirim ke Desktop Pet melalui `server.py` untuk pemutaran audio tersinkronisasi *lip-sync* serta animasi ekspresi.
   - Mode `turn_based` (bawaan) menunggu audio TTS selesai sebelum membuka mikrofon kembali agar aman tanpa headphone, sedangkan mode `duplex` mengaktifkan *prefetch* chunk TTS dan *barge-in* adaptif.

2. **Alur Pengamatan Layar dan Game (Dual-Monitor Vision & VLA)**
   - Pengambilan tangkapan layar dilakukan pada monitor target (`TARGET_MONITOR`, bawaan Monitor 2) melalui `mss`.
   - Mekanisme *Static Screen Detection* menghitung selisih piksel antar-siklus (`STATIC_DIFF_THRESHOLD`). Apabila layar diam dalam beberapa siklus berturut-turut (`AFK_CYCLES_TRIGGER`), pemanggilan VLM dihentikan sementara guna menghemat kuota token dan beban CPU, kemudian pulih otomatis saat aktivitas layar kembali terdeteksi.
   - Permintaan manual dapat dipicu kapan saja via `Ctrl+Alt+M`. Untuk permainan yang didukung (Genshin Impact), mode otonom Vision-Language-Action (VLA) pada `modules/game_controller/` dapat diaktifkan melalui `Ctrl+Alt+G` dan dihentikan seketika melalui tombol penghenti darurat `Ctrl+Alt+K`.

3. **Alur YouTube Live Co-Host Terisolasi**
   - Modul `modules/youtube_chat.py` membaca pesan siaran langsung melalui URL atau 11 karakter Video ID yang diatur dari `.env` atau panel *YouTube Live Co-Host* di Control Center.
   - Saluran penonton berjalan dengan arsitektur *Zero-Trust Privilege Separation*: tidak memiliki akses ke otomasi sistem Windows maupun pemanggilan skill, serta melewati sanitasi ketat terhadap *prompt injection*, perintah bot spam, dan tautan mencurigakan sebelum masuk ke konteks LLM.

4. **Alur Mode Tidur dan Adaptive FPS (`60/30/12 FPS`)**
   - Jadwal tidur berjalan otomatis sesuai jendela waktu `SLEEP_START` hingga `SLEEP_END` (bawaan `23:59`–`04:30`) atau dapat dipicu secara manual melalui `Ctrl+Alt+S` dan menu System Tray.
   - Saat tidur, Game Watcher menonaktifkan mikrofon serta mengunci pintasan aksi, sementara Web Companion dan Discord Bot tetap dapat diakses seperti biasa.
   - Desktop Pet 3D menampilkan properti kasur *low-poly* dengan partikel `Zzz` dan secara otomatis menurunkan laju bingkai melalui **Adaptive FPS**: **60 FPS** saat aktif berbicara atau berinteraksi, **30 FPS** saat kondisi *idle*, dan **12 FPS** saat mode tidur.

5. **Alur Memori, Retensi 7 Hari, dan Hot-Reload Konfigurasi**
   - Seluruh riwayat percakapan, tingkat kedekatan, preferensi, dan jurnal disimpan dalam SQLite lokal dengan pengindeksan teks penuh (FTS5) dan pencarian hibrida TF-IDF offline.
   - Tugas pemeliharaan berkala pada `server.py` mengeksekusi *Pre-Retention Distiller* untuk menyarikan informasi penting ke tabel fakta permanen (`long_term_facts`) sebelum membersihkan data mentah yang melewati batas `AUTO_DELETE_DAYS` (bawaan 7 hari).
   - Perubahan parameter melalui Control Center ditulis ke `.env` secara atomik tanpa merusak komentar asli, lalu memicu `POST /api/config/reload` ke `:8000` dan `:8001` agar konfigurasi operasional langsung berlaku tanpa perlu memulai ulang seluruh aplikasi.

---

## Struktur Direktori

```text
.
├── control_center/                 # Mooie Control Center (Tauri v2 + React 19 + Vite + Tailwind v4)
│   ├── src/                        # Antarmuka TypeScript (5 kelompok navigasi, telemetri, API Vault)
│   ├── src-tauri/                  # Backend Rust supervisor, Windows Job Object, atomic .env store
│   ├── build_control_center.bat    # Skrip kompilasi release -> menyalin Mooie AI.exe ke root
│   └── README.md                   # Dokumentasi teknis Mooie Control Center
├── desktop_pet/                    # Desktop Pet 3D VRM (Tauri v2 utama + fallback Electron)
│   ├── src-tauri/                  # Aplikasi native Rust + WebView2 + protokol mooieasset://
│   ├── js/                         # Modul 3D (motion_controllers.js, sleep_system.js, lighting.js)
│   ├── renderer.js                 # Orkestrator renderer Three.js & Adaptive FPS 60/30/12
│   ├── desktop_pet.py              # Launcher otomatis Tauri v2 dengan fallback Electron
│   ├── sync_tauri_ui.py            # Sinkronisasi aset frontend ke src-tauri/ui_dist
│   ├── build_tauri.bat             # Skrip kompilasi release binary mooie-desktop-pet.exe
│   └── README.md                   # Dokumentasi teknis Desktop Pet
├── game_watcher/                   # Pengamat layar dual-monitor, VAD suara & API lokal (:8001)
│   ├── game_watcher.py             # Mesin utama watcher, voice chat, YouTube Co-Host & VLA
│   ├── voice_vad.py                # DSP audio, VAD pita suara & gerbang anti-halusinasi STT
│   ├── local_api.py                # Micro-server HTTP lokal pada 127.0.0.1:8001
│   └── README.md                   # Dokumentasi teknis Game Watcher & Local API
├── web/                            # Aset frontend Web Companion & PWA (styles.css, app.js, motion)
├── modules/                        # Inti backend Python (config, db, memory, hybrid_search, llm,
│                                   # tts, stt, cleaner, expressions, files, automation,
│                                   # permissions, piano_intent, youtube_chat, game_controller/)
├── skills/                         # Sistem skill modular (backup, browser, coding, piano)
├── tests/                          # Suite pengujian otomatis Python (unittest) & paritas motion JS
├── index.html                      # Halaman utama Web Companion 3D (PWA)
├── manifest.json / sw.js           # Manifest dan Service Worker PWA
├── server.py                       # Server HTTP + WebSocket terpadu (:8000) & security middleware
├── discord_bot.py                  # Layanan Discord Bot (Text Channel + Voice Channel)
├── onboarding.py                   # Utilitas validasi konfigurasi .env & kalibrasi mikrofon
├── start_control_center.bat        # Peluncur cepat Mooie Control Center (Mooie AI.exe)
├── start_all.bat                   # Peluncur alternatif seluruh komponen pada konsol terpisah
├── start_pet_tauri.bat             # Peluncur mandiri Desktop Pet Tauri v2
├── run_tests.bat                   # Eksekutor seluruh suite pengujian Python + JavaScript
├── requirements.txt                # Daftar dependensi Python proyek
├── .env.example                    # Template variabel lingkungan (tanpa kredensial asli)
└── .gitignore                      # Pengecualian .env, basis data, cache, binary, dan file .vrm
```

---

## Prasyarat Sistem

Sebelum melakukan instalasi, pastikan lingkungan memenuhi persyaratan berikut:

1. **Sistem Operasi**: Windows 10 atau Windows 11 (64-bit).
2. **Microsoft Edge WebView2 Runtime**: Diperlukan oleh Desktop Pet dan Control Center berbasis Tauri v2 (umumnya sudah terpasang bawaan pada Windows 10/11).
3. **Python 3.10+**: Tersedia dalam `PATH` beserta `pip` dan modul `venv`.
4. **Node.js 18+ dan npm**: Diperlukan untuk memasang dependensi Three.js (`desktop_pet`) serta membangun antarmuka React/Vite (`control_center`).
5. **Rust Toolchain (`rustup` dan `cargo`)**: Diperlukan untuk kompilasi binary native Tauri v2, menggunakan target MSVC (Visual Studio Build Tools C++) atau target GNU (`TDM-GCC-64`).
6. **Penyedia LLM/VLM (9router atau OpenAI-Compatible API)**: Layanan **9router** yang berjalan pada `http://localhost:20128/v1` atau endpoint lain yang kompatibel dengan protokol OpenAI Chat Completions.
7. **Kunci API Pihak Ketiga**:
   - **Groq API Key** (wajib untuk pengenalan suara Whisper).
   - **Fish Audio API Key dan Model ID** (wajib untuk sintesis suara TTS).
   - **9router / LLM API Key** (sesuai kebutuhan endpoint penyedia LLM/VLM).
   - **Discord Bot Token** (opsional, hanya diperlukan apabila layanan Discord Bot diaktifkan).

---

## Panduan Instalasi Langkah demi Langkah

Seluruh perintah PowerShell di bawah ini dijalankan dari direktori root proyek setelah proses kloning.

### 1. Kloning Repositori

```powershell
git clone https://github.com/Moooie/Virtual-AI.git
cd Virtual-AI
```

### 2. Pembuatan Virtual Environment dan Instalasi Dependensi Python

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Apabila fitur opsional YouTube Live Co-Host digunakan, pasang pustaka `pytchat` pada virtual environment yang sama:

```powershell
pip install pytchat
```

### 3. Instalasi Dependensi Frontend (`desktop_pet` dan `control_center`)

```powershell
npm --prefix desktop_pet install
npm --prefix control_center install
```

### 4. Penyiapan Model Avatar 3D (`.vrm`)

File model avatar `.vrm` tidak disertakan pada repositori GitHub karena dikecualikan oleh `.gitignore` (`*.vrm`). Letakkan file avatar berformat **VRM 1.0** pada **direktori root proyek** dengan penamaan berikut:

- `Mooie_Avatar.vrm` — **wajib** (model avatar utama).
- `Mooie_Hangout_Avatar.vrm` — **opsional** (model avatar alternatif untuk fitur penggantian pakaian).

Satu salinan file pada direktori root secara otomatis digunakan bersama oleh Web Companion (`index.html`), Desktop Pet Tauri v2 (melalui skema URI `mooieasset://`), dan mode fallback Electron.

### 5. Konfigurasi Awal `.env` dan Validasi Lingkungan

Salin template konfigurasi menjadi `.env`, lalu isi kunci API yang diperlukan (file `.env` diabaikan oleh Git dan tidak pernah dikirim ke repositori):

```powershell
Copy-Item .env.example .env
```

Validasi kelengkapan kunci API inti tanpa memerlukan akses perangkat mikrofon:

```powershell
.\.venv\Scripts\python.exe onboarding.py --check
```

Untuk kalibrasi perangkat mikrofon, pengukuran *noise floor* VAD, dan uji suara awal secara interaktif, jalankan:

```powershell
.\.venv\Scripts\python.exe onboarding.py
```

> **Catatan Operasional:** Setelah aplikasi berjalan, pengaturan harian seperti URL YouTube Live, nama panggilan pengguna dan kebijakan privasi nama, jadwal tidur, perangkat mikrofon, penyetelan VAD, serta sakelar fitur dapat diubah langsung melalui antarmuka **Mooie Control Center** tanpa perlu menyunting file `.env` secara manual.

### 6. Kompilasi Binary Desktop Pet dan Control Center

Bangun kedua binary native Tauri v2 secara berurutan:

```powershell
.\desktop_pet\build_tauri.bat
.\control_center\build_control_center.bat
```

Hasil kompilasi yang diperoleh:
- **Desktop Pet**: `desktop_pet\src-tauri\target\release\mooie-desktop-pet.exe`
- **Control Center**: `Mooie AI.exe` beserta `WebView2Loader.dll` pada direktori root proyek (disalin otomatis dari `control_center\src-tauri\target\release\`).

---

## Cara Menjalankan Mooie

### Cara Utama (Direkomendasikan): Mooie Control Center (`Mooie AI.exe`)

Jalankan `Mooie AI.exe` langsung dari direktori root proyek, atau melalui skrip peluncur:

```powershell
.\start_control_center.bat
```

Perilaku standar Control Center:
- **Peluncuran Otomatis Terurut**: Secara bawaan (`auto_start_on_launch = true`), Control Center menyalakan keempat layanan secara berurutan dimulai dari `server.py` (`:8000`) hingga endpoint `/api/health` merespons siap, dilanjutkan dengan `mooie-desktop-pet.exe`, `game_watcher.py` (`:8001`), dan `discord_bot.py`. Untuk membuka panel tanpa menyalakan layanan otomatis, jalankan `& ".\Mooie AI.exe" --no-autostart` di PowerShell (atau nonaktifkan opsi *Auto-Start on Launch* melalui panel Control Center).
- **Minimize ke System Tray**: Menekan tombol tutup (`X`) pada jendela utama ketika masih terdapat layanan aktif akan menyembunyikan jendela ke **System Tray** tanpa menghentikan layanan di latar belakang. Klik kiri ikon tray untuk menampilkan jendela kembali.
- **Penutupan Bersih melalui Windows Job Object**: Memilih menu **Keluar** pada System Tray akan menghentikan seluruh proses anak dan pohon proses terkait secara bersih tanpa meninggalkan proses latar belakang yang menggantung.

### Menjalankan Melalui Skrip dan CLI Alternatif

| Kebutuhan | Perintah | Keterangan |
| :--- | :--- | :--- |
| Seluruh komponen sekaligus (konsol terpisah) | `.\start_all.bat` | Membuka 4 jendela terminal terpisah; tambahkan argumen `--electron` untuk memaksa Desktop Pet fallback Electron. |
| Web Server & WebSocket saja | `.\.venv\Scripts\python.exe server.py` | Membuka layanan pada `http://localhost:8000` (akses LAN tersedia pada IP lokal). |
| Desktop Pet Tauri v2 saja | `.\start_pet_tauri.bat` | Menjalankan binary Tauri v2 melalui `desktop_pet\desktop_pet.py --tauri`. |
| Desktop Pet Fallback Electron | `.\.venv\Scripts\python.exe desktop_pet\desktop_pet.py --electron` | Mode cadangan apabila binary Tauri belum dikompilasi. |
| Game Watcher & Voice Chat saja | `.\.venv\Scripts\python.exe game_watcher\game_watcher.py` | Menjalankan pengamat layar, VAD suara, YouTube Live Co-Host, dan Local API `:8001`. |
| Discord Bot saja | `.\.venv\Scripts\python.exe discord_bot.py` | Menjalankan bot teks dan Voice Channel Discord secara terpisah. |

### Ringkasan Pintasan Global

| Pintasan | Fungsi | Aktif Saat Tidur |
| :--- | :--- | :--- |
| `Ctrl + Alt + T` | Mengaktifkan atau menonaktifkan mode tembus pandang (*Click-Through*) Desktop Pet | Ya |
| `Ctrl + Alt + V` | Mute/unmute mikrofon (mode *hands-free*) atau mulai/kirim suara (mode manual); membangunkan dari mode tidur | Ya (membangunkan via Game Watcher) |
| `Ctrl + Alt + M` | Mengambil satu tangkapan layar pada monitor target dan memberikan komentar | Tidak |
| `Ctrl + Alt + S` | Menidurkan atau membangunkan Mooie secara manual | Ya |
| `Ctrl + Alt + R` | Mengaktifkan atau menonaktifkan pengamatan layar real-time otomatis | Tidak |
| `Ctrl + Alt + G` | Mengaktifkan atau menonaktifkan agen permainan otomatis (Genshin Impact VLA) | Tidak |
| `Ctrl + Alt + K` | *Emergency Killswitch* untuk menghentikan seluruh kontrol agen permainan seketika | Tidak |
| `Ctrl + Alt + X` | *Emergency Killswitch* untuk menghentikan dan menutup sesi peramban Playwright seketika | Ya |
| `Ctrl + Alt + W` | Mengaktifkan atau menonaktifkan *Desktop Roaming* (pergerakan avatar lintas monitor) | Tidak |

### Pengujian Otomatis

Jalankan seluruh pengujian unit Python (`unittest`) dan pengujian paritas sistem gerak JavaScript:

```powershell
.\run_tests.bat
```

Jalankan pengujian unit backend Rust milik Mooie Control Center:

```powershell
cargo test --manifest-path control_center\src-tauri\Cargo.toml
```

---

## Ringkasan Variabel Lingkungan Utama

Daftar lengkap beserta nilai bawaan tersedia pada [`.env.example`](.env.example).

### 1. LLM, STT, TTS, dan Jaringan

| Variabel | Nilai Bawaan | Keterangan |
| :--- | :--- | :--- |
| `PORT` / `WS_PORT` | `8000` / `8765` | Port utama HTTP+WebSocket terpadu dan port cadangan WebSocket. |
| `NINEROUTER_BASE_URL` | `http://localhost:20128/v1` | URL endpoint penyedia LLM/VLM yang kompatibel dengan OpenAI API. |
| `NINEROUTER_API_KEY` | *(rahasia)* | Kunci autentikasi endpoint 9router / penyedia LLM. |
| `LLM_MODEL` / `VLM_MODEL` | `Vibe-Combos` | Nama model bahasa utama dan model visi untuk pengamatan layar. |
| `GROQ_API_KEY` | *(rahasia)* | Kunci API Groq untuk transkripsi Speech-to-Text (`whisper-large-v3-turbo`). |
| `FISH_API_KEY` / `FISH_MODEL_ID` | *(rahasia)* | Kredensial akun dan identitas model suara Fish Audio TTS. |
| `FISH_TTS_ENGINE` / `TTS_SPEED` | `s2.1-pro-free` / `1.0` | Mesin sintesis Fish Audio dan kecepatan pelafalan suara. |
| `DISCORD_BOT_TOKEN` | *(rahasia, opsional)* | Token bot Discord untuk aktivasi layanan `discord_bot.py`. |

### 2. Privasi, Identitas, dan Memori

| Variabel | Nilai Bawaan | Keterangan |
| :--- | :--- | :--- |
| `ALLOW_USER_NAME_MENTION` | `false` | Mengizinkan atau melarang penyebutan nama pribadi pengguna dalam respons. |
| `USER_NAME` | *(kosong)* | Nama panggilan pengguna pada `.env` lokal apabila penyebutan diaktifkan. |
| `USER_FILTER_NAMES` | *(kosong)* | Daftar nama (dipisahkan koma) yang disaring dari keluaran teks/suara saat privasi aktif. |
| `AUTO_DELETE_DAYS` | `7` | Batas hari retensi data percakapan mentah setelah distilasi fakta jangka panjang. |
| `ENABLE_SUBCONSCIOUS_IDLE` | `true` | Mengaktifkan balon pikiran (*thought bubble*) periodik saat kondisi *idle*. |
| `SUBCONSCIOUS_IDLE_MINUTES` / `SUBCONSCIOUS_MAX_BURST` | `7.0` / `1` | Jeda *idle* sebelum monolog batin muncul dan batas maksimum kemunculan per sesi hening. |

### 3. YouTube Live Co-Host

| Variabel | Nilai Bawaan | Keterangan |
| :--- | :--- | :--- |
| `YOUTUBE_LIVE_URL` | *(kosong)* | URL siaran langsung YouTube, tautan popout Studio, atau 11 karakter Video ID. |
| `YOUTUBE_CHAT_ENABLED` | `false` | Mengaktifkan pembacaan obrolan YouTube secara otomatis saat Game Watcher dimulai. |
| `YOUTUBE_CHAT_INTERVAL` | `25.0` | Interval jeda (detik) antar-tanggapan terhadap obrolan penonton. |
| `YOUTUBE_CHAT_ONLY_MENTION` | `false` | Bila `true`, hanya menanggapi pesan penonton yang menyebut nama Mooie. |

### 4. Voice, VAD, dan Anti-Halusinasi STT

| Variabel | Nilai Bawaan | Keterangan |
| :--- | :--- | :--- |
| `VOICE_MODE` | `turn_based` | `turn_based` (aman tanpa headphone) atau `duplex` (barge-in adaptif, disarankan menggunakan headphone). |
| `VOICE_DUPLEX_PREFETCH` / `VOICE_DUPLEX_ENERGY_RATIO` | `true` / `3.2` | Prefetch chunk TTS dan rasio energi pemicu *barge-in* pada mode `duplex`. |
| `MIC_MODE` | `continuous` | `continuous` (*hands-free* VAD) atau mode perekaman manual via pintasan. |
| `AUDIO_INPUT_DEVICE` | *(kosong / default)* | Indeks atau nama perangkat mikrofon spesifik. |
| `MIC_FAN_FILTER` / `MIC_AUTO_GAIN` | `true` / `true` | Mengaktifkan peredaman derau kipas dan normalisasi penguatan mikrofon otomatis. |
| `VAD_ENERGY_THRESHOLD` / `VAD_SILENCE_TIMEOUT` | `0.0055` / `1.0` | Ambang energi awal VAD dan durasi hening (detik) untuk mengakhiri segmen bicara. |
| `STT_HIGHPASS_HZ` / `STT_NOISE_GATE_BAND` | `200` / `0.12` | Frekuensi *high-pass filter* sebelum STT dan ambang pembisuan segmen derau kipas. |
| `STT_MIN_AUDIO_SECONDS` / `STT_HALLUCINATION_BLOCKLIST` | `0.8` / *(daftar frasa)* | Durasi minimum audio yang dikirim ke Whisper serta daftar frasa halusinasi yang ditolak. |

### 5. Jadwal Tidur

| Variabel | Nilai Bawaan | Keterangan |
| :--- | :--- | :--- |
| `SLEEP_ENABLED` | `true` | Mengaktifkan penjadwalan tidur otomatis pada Game Watcher dan Desktop Pet. |
| `SLEEP_START` / `SLEEP_END` | `23:59` / `04:30` | Jam mulai dan jam bangun otomatis dalam format 24 jam (`HH:MM`). |
| `SLEEP_REPLY_COOLDOWN_MINUTES` | `30` | Masa jeda hening (menit) setelah memberikan satu tanggapan mengantuk saat diganggu. |
| `SLEEP_RETURN_IDLE_MINUTES` | `30` | Durasi tanpa interaksi (menit) sebelum kembali tidur otomatis usai dibangunkan manual. |

### 6. Game Watcher dan Pengamatan Layar

| Variabel | Nilai Bawaan | Keterangan |
| :--- | :--- | :--- |
| `TARGET_MONITOR` | `2` | Nomor layar tampilan Windows target untuk pengambilan gambar ketika jendela game tidak aktif. |
| `CAPTURE_WIDTH` / `CAPTURE_HEIGHT` / `CAPTURE_QUALITY` | `1280` / `720` / `75` | Resolusi penskalaan dan kualitas kompresi JPEG tangkapan layar untuk VLM. |
| `GAMEWATCHER_REALTIME_SPEAK` | `false` | Mengaktifkan komentar otomatis real-time segera setelah Game Watcher berjalan. |
| `STATIC_DIFF_THRESHOLD` / `AFK_CYCLES_TRIGGER` | `1.5` / `4` | Ambang selisih piksel untuk deteksi layar diam dan jumlah siklus sebelum masuk status AFK. |

### 7. Skills dan Backup Otomatis

| Variabel | Nilai Bawaan | Keterangan |
| :--- | :--- | :--- |
| `WEEKLY_BACKUP_ENABLED` / `BACKUP_INTERVAL_DAYS` / `BACKUP_MAX_KEEP` | `true` / `7` / `8` | Jadwal backup otomatis berkala dan jumlah maksimum arsip yang dipertahankan. |
| `BACKUP_DEST_DIR` | `./berisi backup file/weekly` | Direktori penyimpanan arsip backup (file `.env` dienkripsi menggunakan Windows DPAPI). |
| `PLAYWRIGHT_BROWSERS_PATH` / `BROWSER_PROFILE_DIR` | `./.playwright_browsers` / `./.browser_profile` | Direktori biner peramban dan profil Playwright terisolasi di dalam proyek. |
| `BROWSER_ENGINE` / `BROWSER_HEADLESS` / `BROWSER_EPHEMERAL` | `auto` / `false` / `true` | Mesin peramban otomasi, mode tampilan jendela, dan isolasi sesi sementara. |
| `BROWSER_KILLSWITCH_KEY` | `ctrl+alt+x` | Kombinasi pintasan penghenti darurat untuk menutup sesi otomasi peramban seketika. |
| `PIANO_ENABLED` / `PIANO_URL` / `PIANO_BPM` | `false` / `onlinepianist.com` / `100` | Konfigurasi modul Piano Virtual (nonaktif secara bawaan). |

---

## Keamanan dan Akses Jarak Jauh (Cloudflare Tunnel)

Web Companion pada `server.py` dapat diakses dari perangkat seluler atau jaringan eksternal menggunakan Cloudflare Tunnel:

```powershell
cloudflared tunnel --url http://localhost:8000
```

Dua lapisan pengamanan diterapkan secara otomatis untuk melindungi instansi lokal:

1. **Static Security Middleware (`static_security_middleware` di `server.py`)**:
   - Memblokir akses HTTP statis dengan respons `403 Forbidden` ke seluruh file atau folder berawalan titik (`.env`, `.git`, `.venv`, dan sejenisnya).
   - Memblokir akses ke direktori internal sensitif (`/database`, `/storage`, `/uploads`, `/modules`, `/skills`, `/game_watcher`, `/desktop_pet`, `/control_center`, `/tests`, `/workspace`, `/data`, `/berisi backup file`), berkas `memory_cache*`, serta ekstensi kode sumber dan basis data (`.py`, `.pyc`, `.db`, `.sqlite`, `.sqlite3`, `.env`, `.bat`, `.log`, `.jsonl`, `.toml`, `.rs`).
   - Pengecualian selektif hanya diberikan bagi berkas pustaka Three.js dan `@pixiv/three-vrm` pada `/desktop_pet/node_modules/` yang dibutuhkan oleh antarmuka Web Companion.

2. **Pembatasan Endpoint Lokal (`127.0.0.1` Only)**:
   - Seluruh endpoint administratif dan kendali sistem pada `server.py` — termasuk `/api/config/reload`, `/api/browser/*`, `/api/coding/*`, `/api/skills/*`, serta seluruh endpoint lokal pada Game Watcher (`127.0.0.1:8001`) — hanya menerima koneksi dari alamat *loopback* lokal (`127.0.0.1` / `::1`) dan menolak permintaan eksternal dengan `403 Forbidden`.
   - Companion Drawer pada Web/PWA secara otomatis menyembunyikan panel kontrol lokal apabila klien terhubung melalui tunnel jarak jauh.

---

## Dokumentasi Komponen Tambahan

- [Dokumentasi Mooie Control Center](control_center/README.md)
- [Dokumentasi Desktop Pet 3D VRM](desktop_pet/README.md)
- [Dokumentasi Game Watcher dan Local API](game_watcher/README.md)
