<div align="center">
  <img src="docs/images/banner-studio-id.png" alt="Mooie Virtual AI — Clean Studio Header" width="100%" />
</div>

<p align="center">
  <strong><a href="README.md">English</a></strong> &middot; <strong>Bahasa Indonesia</strong>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11%2064--bit-161614?style=flat-square" alt="Platform Windows" />
  <img src="https://img.shields.io/badge/Control%20Center-Tauri%20v2%20%2B%20React%2019-C84B31?style=flat-square" alt="Tauri v2 React 19" />
  <img src="https://img.shields.io/badge/3D%20Avatar-Three.js%20%2B%20VRM%201.0-5F5B53?style=flat-square" alt="Three.js VRM 1.0" />
  <img src="https://img.shields.io/badge/Backend-Python%203.10%2B-161614?style=flat-square" alt="Python 3.10+" />
  <img src="https://img.shields.io/badge/Memory-SQLite%20FTS5%20Offline-2E7D4F?style=flat-square" alt="SQLite FTS5" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-5F5B53?style=flat-square" alt="MIT License" /></a>
</p>

# Mooie Virtual AI

Mooie Virtual AI adalah platform asisten virtual anime 3D multi-platform untuk Windows yang mengintegrasikan avatar **VRM 1.0** (Three.js dan `@pixiv/three-vrm`), sintesis suara **Text-to-Speech (Fish Audio)**, pengenalan suara **Speech-to-Text (Groq Whisper)**, model bahasa serta visi multi-modal melalui **9router** (kompatibel dengan OpenAI API), dan memori jangka panjang offline berbasis **SQLite FTS5 + Hybrid Search**.

Seluruh ekosistem layanan dikelola secara terpusat oleh **Mooie Control Center (`Mooie AI.exe`)**, sebuah aplikasi supervisor desktop berbasis Tauri v2 yang menangani orkestrasi layanan terurut, penyuntingan konfigurasi `.env` secara atomik, konsol log waktu nyata, *hot-reload* konfigurasi, serta penghentian seluruh proses anak secara bersih melalui Windows Job Object.

---

## Daftar Isi

- [1. Ringkasan Proyek dan Komponen Aplikasi](#1-ringkasan-proyek-dan-komponen-aplikasi)
  - [Pratinjau Antarmuka dan Fitur Utama](#pratinjau-antarmuka-dan-fitur-utama)
- [2. Alur Kerja dan Arsitektur Mooie](#2-alur-kerja-dan-arsitektur-mooie)
  - [Diagram A: Alur Peluncuran dan Orkestrasi](#diagram-a-alur-peluncuran-dan-orkestrasi)
  - [Diagram B: Alur Pemrosesan Interaksi End-to-End](#diagram-b-alur-pemrosesan-interaksi-end-to-end)
  - [Penjelasan Ringkas Setiap Pipeline](#penjelasan-ringkas-setiap-pipeline)
- [3. Daftar Lengkap Komponen yang Perlu Diinstal](#3-daftar-lengkap-komponen-yang-perlu-diinstal)
  - [A. Perangkat Lunak Sistem](#a-perangkat-lunak-sistem)
  - [B. Pustaka Python Inti dan Modul Tambahan](#b-pustaka-python-inti-dan-modul-tambahan)
  - [C. Paket Frontend dan Crate Native](#c-paket-frontend-dan-crate-native)
  - [D. Aset dan Layanan Eksternal](#d-aset-dan-layanan-eksternal)
- [4. Panduan Instalasi Lengkap Langkah demi Langkah](#4-panduan-instalasi-lengkap-langkah-demi-langkah)
  - [Langkah 1: Verifikasi Prasyarat Sistem](#langkah-1-verifikasi-prasyarat-sistem)
  - [Langkah 2: Kloning Repositori](#langkah-2-kloning-repositori)
  - [Langkah 3: Pembuatan Virtual Environment dan Instalasi Dependensi Python](#langkah-3-pembuatan-virtual-environment-dan-instalasi-dependensi-python)
  - [Langkah 4: Instalasi Dependensi Frontend](#langkah-4-instalasi-dependensi-frontend)
  - [Langkah 5: Penempatan File Avatar VRM di Direktori Root](#langkah-5-penempatan-file-avatar-vrm-di-direktori-root)
  - [Langkah 6: Konfigurasi File .env dan Validasi Awal](#langkah-6-konfigurasi-file-env-dan-validasi-awal)
  - [Langkah 7: Kompilasi Binary Desktop Pet](#langkah-7-kompilasi-binary-desktop-pet)
  - [Langkah 8: Kompilasi Binary Control Center](#langkah-8-kompilasi-binary-control-center)
- [5. Cara Menjalankan Mooie](#5-cara-menjalankan-mooie)
  - [Alur Eksekusi start_control_center.bat dan Mooie AI.exe](#alur-eksekusi-start_control_centerbat-dan-mooie-aiexe)
  - [Navigasi 5 Kelompok Menu Sidebar Control Center](#navigasi-5-kelompok-menu-sidebar-control-center)
  - [Opsi Operasional, System Tray, dan Shortcut Desktop](#opsi-operasional-system-tray-dan-shortcut-desktop)
  - [Mode Peluncuran Alternatif](#mode-peluncuran-alternatif)
  - [Daftar 9 Pintasan Global](#daftar-9-pintasan-global)
- [6. Struktur Direktori](#6-struktur-direktori)
- [7. Ringkasan Variabel Lingkungan](#7-ringkasan-variabel-lingkungan)
- [8. Pengujian Otomatis](#8-pengujian-otomatis)
- [9. Pemecahan Masalah Umum](#9-pemecahan-masalah-umum)
- [10. Keamanan dan Akses Jarak Jauh](#10-keamanan-dan-akses-jarak-jauh)
- [Dokumentasi Komponen Tambahan](#dokumentasi-komponen-tambahan)
- [Lisensi](#lisensi)

---

## 1. Ringkasan Proyek dan Komponen Aplikasi

Arsitektur Mooie Virtual AI terdiri atas satu aplikasi **Control Center** sebagai supervisor utama dan **4 layanan terkelola**, didukung oleh subsistem memori offline, YouTube Live Co-Host, serta plugin skill modular.

| Komponen | Peran | Teknologi Inti | Fungsi Utama |
| :--- | :--- | :--- | :--- |
| **Mooie Control Center (`Mooie AI.exe`)** | Supervisor Utama | Tauri v2 (Rust), React 19, TypeScript, Tailwind CSS v4 | Orkestrasi terpusat untuk 4 layanan, isolasi Windows Job Object (`KILL_ON_JOB_CLOSE`), konsol log 2.000 baris per layanan, editor `.env` atomik dengan API Vault, *hot-reload* konfigurasi, dan pemantau perubahan file `.py`. |
| **Web Server & Web Companion (`server.py`)** | Layanan 1 (`:8000`) | Python `aiohttp`, WebSocket, HTML5 PWA, Service Worker | Jembatan HTTP + WebSocket terpadu, antarmuka Web Companion & PWA, streaming LLM ke TTS FIFO berlatensi rendah, Companion Drawer (riwayat, kedekatan, preferensi, jurnal), serta middleware keamanan statis. |
| **Desktop Pet 3D VRM (`desktop_pet/`)** | Layanan 2 (Native UI) | Tauri v2 (WebView2 DirectComposition), Three.js, `@pixiv/three-vrm`, Fallback Electron | Overlay avatar 3D transparan *always-on-top*, *per-pixel click-through*, 19 preset emosi, animasi prosedural, *desktop roaming* lintas monitor, pencahayaan 3-titik adaptif, Adaptive FPS (`60/30/12 FPS`), kasur 3D saat tidur, dan 9 pintasan global. |
| **Game Watcher & Voice VAD (`game_watcher/`)** | Layanan 3 (`:8001`) | Python, `mss`, `sounddevice`, DSP Audio, HTTP Micro-Server | Pengamatan layar dual-monitor dengan deteksi layar statis, percakapan suara dua arah *hands-free* (VAD pita suara, filter derau kipas, anti-halusinasi Whisper, mode `turn_based` dan `duplex`), YouTube Live Co-Host, jadwal tidur otomatis, dan agen permainan VLA dengan *killswitch*. |
| **Discord Bot (`discord_bot.py`)** | Layanan 4 (Opsional) | `discord.py[voice]`, `PyNaCl`, `discord-ext-voice-recv` | Balasan teks dan pesan suara MP3 pada kanal teks, pembacaan lampiran (PDF, DOCX, XLSX, PPTX, kode sumber, gambar), serta percakapan suara waktu nyata pada Voice Channel (`!join` / `/join`). |

### Subsistem Pendukung Inti

- **YouTube Live Co-Host (`modules/youtube_chat.py`)**: Pembaca obrolan siaran langsung YouTube berbasis `pytchat` dengan arsitektur *Zero-Trust Privilege Separation*, terisolasi penuh dari otomasi Windows dan eksekusi skill, serta dilengkapi penyaring anti-*prompt injection*, spam, dan tautan berbahaya.
- **Memori Hibrida Offline (`modules/db.py`, `memory.py`, `hybrid_search.py`)**: Penyimpanan SQLite lokal dengan indeks teks penuh FTS5 dan pencarian hibrida TF-IDF offline, dilengkapi ekstraktor fakta asinkron, *Pre-Retention Distiller* ke `long_term_facts`, serta retensi data mentah otomatis 7 hari (`AUTO_DELETE_DAYS`).
- **Sistem Skill Modular (`skills/`)**: Registri plugin Python yang mencakup backup mingguan terotomatisasi (enkripsi `.env` berbasis Windows DPAPI), otomasi peramban Playwright dengan *privacy guard* dan *killswitch* (`Ctrl+Alt+X`), Coding Agent berbasis sandbox proyek, serta modul Piano Virtual.

### Pratinjau Antarmuka dan Fitur Utama

#### A. Control Center dan Web Companion

| Mooie Control Center (`Mooie AI.exe`) | Web Companion 3D & PWA (`index.html`) |
| :---: | :---: |
| <img src="docs/images/control-center-preview.png" alt="Mooie Control Center Studio Deck" width="100%" /> | <img src="docs/images/web-companion-preview.png" alt="Mooie Web Companion 3D VRM" width="100%" /> |
| **Pusat Kendali Terpadu**: Menjalankan dan memantau 4 layanan secara terurut (*Server*, *Desktop Pet*, *Game Watcher*, *Discord Bot*) dengan metrik PID/RAM/uptime, Quick Controls Bar (YouTube Live, ganti kostum, mode tidur, mute mikrofon, *killswitch*), konsol log waktu nyata, dan editor `.env` atomik. | **Antarmuka Peramban & PWA**: Merender avatar 3D VRM 1.0 dengan pencahayaan 3-titik adaptif, obrolan teks dan suara dua arah berlatensi rendah, pengganti latar belakang suasana, serta *Companion Drawer* (riwayat obrolan, kedekatan, topik favorit, dan jurnal harian). |

#### B. Desktop Pet 3D VRM Native (Tauri v2 DirectComposition)

<table>
  <tr>
    <td width="300" align="center" valign="top">
      <img src="docs/images/desktop-pet-toolbar.png" alt="Hover Mini-Toolbar Desktop Pet Mooie" width="260" />
    </td>
    <td valign="top">
      <strong>Hover Mini-Toolbar dan Kendali Interaktif Langsung</strong>
      <p>Saat kursor diarahkan ke area avatar Desktop Pet, bilah kontrol melayang muncul otomatis untuk mengakses fitur berikut secara instan:</p>
      <ul>
        <li><strong>Kontrol Skala &amp; Zoom (<code>-</code> / <code>+</code> / <code>S</code> / <code>M</code> / <code>L</code>)</strong>: Mengatur ukuran jendela secara cepat antara <em>Small Full-Body</em> (220&times;380), <em>Medium</em> (300&times;500), <em>Large Portrait</em> (400&times;660), serta zoom bertahap via <em>scroll wheel</em> atau sudut tarik (<em>resize grip</em>).</li>
        <li><strong>Pergantian Kostum VRM</strong>: Beralih langsung antara avatar utama (<code>Mooie_Avatar.vrm</code>) dan kostum santai (<code>Mooie_Hangout_Avatar.vrm</code>) tanpa memulai ulang aplikasi.</li>
        <li><strong>Mode Tembus Pandang (<em>Click-Through</em> / <code>Ctrl+Alt+T</code>)</strong>: Mengalihkan status klik tetikus agar tembus ke desktop atau gim di belakang avatar.</li>
        <li><strong>Desktop Roaming (<code>Ctrl+Alt+W</code>)</strong>: Mengaktifkan pergerakan jalan santai lintas monitor dengan orientasi tubuh otomatis atau menahan avatar tetap diam.</li>
        <li><strong>Kendali Mikrofon Cepat (<code>Ctrl+Alt+V</code>) &amp; Penutup Jendela</strong>: Melakukan <em>mute/unmute</em> mikrofon secara langsung melalui bridge <code>:8001</code> beserta tombol keluar aman ke System Tray.</li>
      </ul>
    </td>
  </tr>
</table>

| Gestur Prosedural &amp; Indikator Status Live | Skala Adaptif &amp; Overlay Transparan Penuh |
| :---: | :---: |
| <img src="docs/images/desktop-pet-gesture.jpg" alt="Mooie Desktop Pet dengan Gestur Melambai di Desktop Windows 11" width="100%" /> | <img src="docs/images/desktop-pet-overlay.jpg" alt="Mooie Desktop Pet Skala Besar Transparan di Windows 11" width="100%" /> |
| **19 Preset Emosi, Lip-Sync &amp; Indikator Privasi**: Mendukung animasi prosedural (melambai, berpikir, senang, terkejut), pelacakan pandangan ke kursor, fisika rambut dan pakaian (<em>SpringBone</em>), serta dua titik indikator status di sudut kiri bawah (koneksi WebSocket <code>:8000</code> dan status aktif/bisu mikrofon <code>:8001</code>). | **Tanpa Latar Kotak &amp; Adaptive FPS (`60/30/12 FPS`)**: Memanfaatkan WebView2 DirectComposition untuk transparansi penuh di atas Windows, posisi seret-lepas bebas, pencahayaan anime adaptif waktu nyata, serta penghematan daya otomatis dari **60 FPS** (aktif), **30 FPS** (*idle*), hingga **12 FPS** di atas kasur 3D saat mode tidur. |

---

## 2. Alur Kerja dan Arsitektur Mooie

Alur kerja Mooie dipisahkan menjadi dua sudut pandang: mekanisme peluncuran dan supervisi proses pada Windows (Diagram A), serta alur pemrosesan interaksi dari input hingga output multi-kanal (Diagram B).

### Diagram A: Alur Peluncuran dan Orkestrasi

Diagram berikut menggambarkan alur eksekusi mulai dari `start_control_center.bat` hingga manajemen keempat layanan, Windows Job Object, dan *hot-reload* konfigurasi.

```mermaid
flowchart TD
    START["Pengguna Menjalankan start_control_center.bat atau Mooie AI.exe"]
    CHECK{"Binary Mooie AI.exe Tersedia?"}
    ERR["Pesan Galat: Jalankan build_control_center.bat"]
    CC["Mooie AI.exe (Mooie Control Center Supervisor)"]
    ENV[".env (Atomic Store dan API Vault)"]
    TRAY["System Tray (Buka, Start All, Stop All, Keluar)"]

    START --> CHECK
    CHECK -->|"Tidak"| ERR
    CHECK -->|"Ya (Tutup Jendela CMD)"| CC
    CC <-->|"Baca/Tulis Atomik"| ENV
    CC <-->|"Minimize saat Layanan Aktif / Keluar Bersih"| TRAY

    subgraph JOB["Windows Job Object (KILL_ON_JOB_CLOSE)"]
        S1["1. server.py (HTTP dan WebSocket :8000)"]
        HEALTH{"GET /api/health Siap? (Maks. 20 Detik)"}
        S2["2. mooie-desktop-pet.exe (Desktop Pet 3D VRM)"]
        S3["3. game_watcher.py (Vision, VAD, YouTube :8001)"]
        S4["4. discord_bot.py (Discord Text dan Voice Bot)"]

        S1 --> HEALTH
        HEALTH -->|"Siap"| S2
        HEALTH -->|"Siap"| S3
        HEALTH -->|"Siap"| S4
    end

    CC -->|"Auto-Start Terurut"| S1
    CC -.->|"POST /api/config/reload (Hot-Reload)"| S1
    CC -.->|"POST /api/config/reload (Hot-Reload)"| S3
```

### Diagram B: Alur Pemrosesan Interaksi End-to-End

Diagram berikut menggambarkan perjalanan data dari seluruh saluran input menuju lapisan pemrosesan AI, memori, dan skill, hingga keluaran suara, animasi avatar 3D, Web Companion, dan Discord.

```mermaid
flowchart TD
    subgraph IN["1. Saluran Input"]
        I_MIC["Mikrofon (VAD Pita Suara dan Groq Whisper STT)"]
        I_SCR["Dual-Monitor Vision (mss dan Static Detection)"]
        I_YT["YouTube Live Chat (Zero-Trust Isolated)"]
        I_WEB["Web Companion dan PWA (Browser / Tunnel)"]
        I_DISC["Discord (Kanal Teks, Lampiran dan Voice)"]
    end

    subgraph PROC["2. Lapisan Pemrosesan Inti"]
        LLM["9router LLM / VLM (OpenAI-Compatible API)"]
        MEM["Memori Hibrida (SQLite FTS5, TF-IDF dan Distiller)"]
        SKL["Sistem Skill Modular (Backup, Browser, Coding, Piano)"]
        LLM <--> MEM
        LLM <--> SKL
    end

    subgraph OUT["3. Saluran Output"]
        O_TTS["Fish Audio TTS (Sintesis Suara)"]
        O_PET["Desktop Pet 3D VRM (Lip-Sync, Ekspresi, Balon)"]
        O_WEB["Antarmuka Web Companion dan PWA"]
        O_DISC["Balasan Teks dan Audio MP3/Voice Discord"]
    end

    I_MIC -->|"game_watcher.py :8001"| LLM
    I_SCR -->|"game_watcher.py :8001"| LLM
    I_YT -->|"Terisolasi Tanpa Akses Skill"| LLM
    I_WEB -->|"server.py :8000"| LLM
    I_DISC -->|"discord_bot.py"| LLM

    LLM --> O_TTS
    O_TTS -->|"WebSocket :8000"| O_PET
    O_TTS -->|"WebSocket :8000"| O_WEB
    O_TTS --> O_DISC
    LLM -->|"Streaming Teks"| O_WEB
    LLM -->|"Balasan Teks"| O_DISC
```

### Penjelasan Ringkas Setiap Pipeline

1. **Percakapan Suara (Voice VAD dan Mode `turn_based` / `duplex`)**
   - `game_watcher.py` menangkap audio mikrofon melalui `sounddevice`, lalu `voice_vad.py` menerapkan filter *high-pass* (bawaan 200 Hz), peredam derau kipas, serta evaluasi energi pada pita suara manusia (200–3800 Hz).
   - Audio yang memenuhi ambang durasi dan proporsi vokal ditranskripsi oleh **Groq Whisper** dengan gerbang anti-halusinasi (`STT_HALLUCINATION_BLOCKLIST`, `STT_NO_SPEECH_MAX`), kemudian diteruskan ke LLM **9router** dan disintesis oleh **Fish Audio TTS** untuk diputar tersinkronisasi *lip-sync* pada Desktop Pet.
   - Mode `turn_based` (bawaan) menunggu audio TTS selesai sebelum membuka mikrofon kembali agar aman tanpa headphone, sedangkan mode `duplex` mengaktifkan *prefetch* chunk TTS serta *barge-in* adaptif.

2. **Pengamatan Layar Dual-Monitor dan Agen Permainan VLA**
   - Pengambilan tangkapan layar dilakukan melalui `mss` pada monitor target (`TARGET_MONITOR`, bawaan Monitor 2).
   - Mekanisme *Static Screen Detection* mengukur perubahan piksel antar-siklus (`STATIC_DIFF_THRESHOLD`). Apabila layar tidak berubah selama beberapa siklus (`AFK_CYCLES_TRIGGER`), pemanggilan VLM dihentikan sementara guna menghemat token dan CPU, lalu aktif kembali secara otomatis saat terdapat aktivitas layar.
   - Pengamatan manual dapat dipicu kapan saja dengan `Ctrl+Alt+M`. Untuk permainan yang didukung (Genshin Impact), agen otonom Vision-Language-Action (VLA) pada `modules/game_controller/` diaktifkan melalui `Ctrl+Alt+G` dan dihentikan seketika melalui *killswitch* `Ctrl+Alt+K`.

3. **YouTube Live Co-Host (*Zero-Trust Privilege Separation*)**
   - `modules/youtube_chat.py` membaca pesan siaran langsung melalui URL atau 11 karakter Video ID yang dikonfigurasi dari `.env` maupun panel *YouTube Live Co-Host* pada Control Center.
   - Saluran penonton berjalan secara terisolasi tanpa izin akses ke otomasi Windows maupun pemanggilan skill, serta melewati sanitasi terhadap *prompt injection*, perintah bot spam, dan tautan berbahaya.

4. **Mode Tidur dan Adaptive FPS (`60 / 30 / 12 FPS`)**
   - Jadwal tidur berjalan otomatis pada rentang `SLEEP_START` hingga `SLEEP_END` (bawaan `23:59`–`04:30`) atau dipicu secara manual melalui `Ctrl+Alt+S` dan menu System Tray.
   - Saat tidur, Game Watcher menonaktifkan mikrofon dan mengunci pintasan aksi, sedangkan Web Companion dan Discord Bot tetap beroperasi normal.
   - Desktop Pet 3D menampilkan kasur *low-poly* dengan partikel `Zzz` serta menurunkan laju bingkai secara dinamis melalui **Adaptive FPS**: **60 FPS** saat aktif berbicara/berinteraksi, **30 FPS** saat *idle*, dan **12 FPS** saat tidur.

5. **Memori Hibrida SQLite FTS5, Retensi 7 Hari, dan Hot-Reload Konfigurasi**
   - Riwayat percakapan, kedekatan, preferensi, dan jurnal disimpan dalam basis data SQLite lokal dengan FTS5 dan TF-IDF offline.
   - Tugas pemeliharaan berkala pada `server.py` menjalankan *Pre-Retention Distiller* ke tabel fakta permanen (`long_term_facts`) sebelum menghapus data mentah yang melampaui batas `AUTO_DELETE_DAYS` (bawaan 7 hari).
   - Perubahan parameter melalui Control Center ditulis ke `.env` secara atomik tanpa merusak komentar asli, lalu mengirim `POST /api/config/reload` ke `:8000` dan `:8001` agar konfigurasi langsung diterapkan tanpa restart.

---

## 3. Daftar Lengkap Komponen yang Perlu Diinstal

Bagian ini merangkum seluruh perangkat lunak, pustaka, paket frontend, aset, dan layanan eksternal yang dibutuhkan agar seluruh fitur Mooie dapat dikompilasi dan dijalankan dengan baik.

### A. Perangkat Lunak Sistem

| Komponen | Fungsi | Status | Perintah Verifikasi (PowerShell) |
| :--- | :--- | :--- | :--- |
| **Windows 10 / Windows 11 (64-bit)** | Sistem operasi target untuk WebView2, DirectComposition, Windows Job Object, dan DPAPI. | Wajib | `(Get-CimInstance Win32_OperatingSystem).Caption` |
| **Git** | Kloning repositori kode sumber dan manajemen versi lokal. | Wajib | `git --version` |
| **Python 3.10+** (`pip`, `venv`) | Menjalankan layanan backend (`server.py`, `game_watcher.py`, `discord_bot.py`, `onboarding.py`). | Wajib | `python --version` |
| **Node.js 18+ dan npm** | Instalasi paket Three.js/VRM (`desktop_pet`) dan build antarmuka React/Vite (`control_center`). | Wajib | `node -v; npm -v` |
| **Rust Toolchain (`rustup` dan `cargo`)** | Kompilasi binary native Tauri v2 (`mooie-desktop-pet.exe` dan `Mooie AI.exe`). | Wajib | `rustc --version; cargo --version` |
| **Compiler C/C++ Windows** (`TDM-GCC-64` target GNU atau *Visual Studio Build Tools C++* target MSVC) | Linker dan toolchain native yang dibutuhkan Rust saat mengompilasi binary Windows. Skrip build proyek sudah mengonfigurasi dukungan direktori instalasi default TDM-GCC-64. | Wajib | `gcc --version` *(target GNU)* atau `where.exe cl` *(pada Developer PowerShell MSVC)* |
| **Microsoft Edge WebView2 Runtime** | Mesin rendering UI untuk Desktop Pet dan Control Center berbasis Tauri v2 (umumnya sudah terpasang bawaan Windows 10/11). | Wajib | `winget list --id Microsoft.EdgeWebView2Runtime` |
| **Brave atau Chromium** | Peramban untuk fitur Browser Automation Playwright dan modul Piano Virtual (dapat digantikan Chromium Playwright). | Opsional | `where.exe brave` |

### B. Pustaka Python Inti dan Modul Tambahan

#### 1. Paket Inti pada `requirements.txt` (Wajib untuk Ekosistem Inti)

| Kategori | Nama Paket (`requirements.txt`) | Fungsi | Status |
| :--- | :--- | :--- | :--- |
| **Server HTTP, WebSocket, dan Klien API** | `aiohttp`, `websockets`, `httpx`, `requests` | Server HTTP/WebSocket `:8000`, jembatan lokal `:8001`, dan komunikasi HTTP asinkron/sinkron. | Wajib |
| **LLM, STT, dan Penerjemahan** | `openai`, `groq`, `translators` | Klien OpenAI-compatible (9router), transkripsi Groq Whisper STT, dan utilitas penerjemahan. | Wajib |
| **Dokumen dan Pengolahan Gambar** | `python-docx`, `pypdf`, `openpyxl`, `python-pptx`, `Pillow` | Ekstraksi teks dokumen/lampiran dan kompresi gambar tangkapan layar VLM. | Wajib |
| **Discord Bot (Teks dan Suara)** | `discord.py[voice]`, `PyNaCl`, `imageio-ffmpeg`, `discord-ext-voice-recv` | Layanan kanal teks, enkripsi suara, pemrosesan audio FFmpeg, dan penerimaan suara Voice Channel. | Wajib *(terpasang bersama `requirements.txt`)* |
| **Tangkapan Layar, Audio, Pintasan, dan Otomasi** | `mss`, `keyboard`, `pygame`, `sounddevice`, `playwright` | Capture layar dual-monitor, pintasan global, pemutaran audio, rekaman mikrofon, dan otomasi peramban. | Wajib |

#### 2. Paket Python Tambahan (Di Luar `requirements.txt`)

| Paket / Komponen | Fungsi Spesifik | Status | Perintah Verifikasi (PowerShell) |
| :--- | :--- | :--- | :--- |
| **`numpy`** | DSP audio VAD (`game_watcher/voice_vad.py`), kalibrasi mikrofon (`onboarding.py`), dan pencarian hibrida (`modules/hybrid_search.py`). | Wajib | `.\.venv\Scripts\python.exe -c "import numpy; print(numpy.__version__)"` |
| **`psutil`** | Pemantauan dan pembersihan proses menggantung pada peluncur `desktop_pet/desktop_pet.py`. | Direkomendasikan | `.\.venv\Scripts\python.exe -c "import psutil; print(psutil.__version__)"` |
| **`pytchat`** | Pembaca pesan obrolan langsung pada modul YouTube Live Co-Host (`modules/youtube_chat.py`). | Opsional | `.\.venv\Scripts\python.exe -c "import pytchat"` |
| **`opencv-python`**, **`onnxruntime`** | Deteksi objek YOLO dan modul visi permainan otonom VLA (`modules/game_controller/`). | Opsional | `.\.venv\Scripts\python.exe -c "import cv2, onnxruntime"` |
| **Browser Playwright (`playwright install chromium`)** | Biner Chromium terisolasi di `./.playwright_browsers` bila peramban Brave tidak terpasang. | Opsional | `Test-Path .\.playwright_browsers` |

### C. Paket Frontend dan Crate Native

| Direktori | Paket / Crate Utama | Fungsi | Status | Perintah Verifikasi (PowerShell) |
| :--- | :--- | :--- | :--- | :--- |
| **`desktop_pet/`** (`package.json`) | `three`, `@pixiv/three-vrm`, `electron` *(opsional fallback)* | Rendering avatar 3D VRM 1.0 untuk Desktop Pet serta Web Companion; Electron sebagai runtime cadangan. | Wajib (`three`, `@pixiv/three-vrm`); Opsional (`electron`) | `Test-Path .\desktop_pet\node_modules\@pixiv\three-vrm` |
| **`control_center/`** (`package.json`) | React 19, Vite 6, Tailwind CSS v4, TypeScript 5.8, `lucide-react`, `@tauri-apps/api`, `@fontsource/fira-sans`, `@fontsource/fira-code` | Antarmuka webview Control Center beserta font offline dan jembatan IPC Tauri v2. | Wajib | `Test-Path .\control_center\node_modules\@tauri-apps\api` |
| **`desktop_pet/src-tauri/`** & **`control_center/src-tauri/`** (`Cargo.toml`) | `tauri` v2, `tauri-plugin-single-instance`, `tauri-plugin-global-shortcut`, `serde`, `serde_json`, `sysinfo`, `notify`, `ureq`, `windows-sys` | Runtime native Windows (WebView2, Job Object, System Tray, IPC, pemantau proses & file). Diunduh otomatis oleh `cargo` ke `.cargo_cache` saat kompilasi. | Wajib (Otomatis saat build) | `cargo --version` |

### D. Aset dan Layanan Eksternal

| Komponen | Keterangan | Status | Cara Verifikasi |
| :--- | :--- | :--- | :--- |
| **Avatar Utama (`Mooie_Avatar.vrm`)** | File model 3D berformat **VRM 1.0** yang diletakkan di direktori root proyek (tidak disertakan pada repositori Git). | Wajib | `Test-Path .\Mooie_Avatar.vrm` |
| **Avatar Alternatif (`Mooie_Hangout_Avatar.vrm`)** | Model VRM 1.0 opsional untuk fitur penggantian pakaian pada Web Companion dan Desktop Pet. | Opsional | `Test-Path .\Mooie_Hangout_Avatar.vrm` |
| **Layanan LLM/VLM (9router)** | Server **9router** pada `http://localhost:20128/v1` atau endpoint lain yang kompatibel dengan OpenAI Chat Completions API. | Wajib | `curl.exe -s http://localhost:20128/v1/models` atau tombol uji koneksi pada *API Vault* Control Center |
| **Groq API Key** | Kredensial layanan Groq untuk transkripsi suara Whisper (`whisper-large-v3-turbo`). | Wajib | `.\.venv\Scripts\python.exe onboarding.py --check` |
| **Fish Audio API Key dan Model ID** | Kredensial akun dan ID suara Fish Audio untuk sintesis suara TTS. | Wajib | `.\.venv\Scripts\python.exe onboarding.py --check` |
| **Discord Bot Token** | Token bot dari Discord Developer Portal untuk menjalankan `discord_bot.py`. | Opsional | Terisi pada variabel `DISCORD_BOT_TOKEN` di `.env` |

---

## 4. Panduan Instalasi Lengkap Langkah demi Langkah

Seluruh perintah berikut dijalankan pada **Windows PowerShell** dari direktori kerja proyek. Gunakan tanda titik koma (`;`) untuk memisahkan perintah pada Windows PowerShell 5.1.

### Langkah 1: Verifikasi Prasyarat Sistem

Pastikan seluruh perangkat lunak sistem telah terpasang dan terdaftar pada `PATH`:

```powershell
git --version
python --version
node -v
npm -v
cargo --version
```

Apabila menggunakan compiler GNU (`TDM-GCC-64`), verifikasi pula ketersediaan `gcc`:

```powershell
gcc --version
```

**Verifikasi keberhasilan:** Seluruh perintah di atas mengembalikan nomor versi sesuai batas minimum (Python 3.10+, Node.js 18+, Cargo/Rust aktif) tanpa pesan galat bahwa perintah tidak dikenali.

### Langkah 2: Kloning Repositori

Unduh kode sumber proyek lalu masuk ke direktori root repositori:

```powershell
git clone https://github.com/Moooie/Mooie-Virtual-AI.git
Set-Location Mooie-Virtual-AI
```

**Verifikasi keberhasilan:** Pastikan berkas utama proyek tersedia pada direktori saat ini:

```powershell
Test-Path .\requirements.txt; Test-Path .\start_control_center.bat
```

Kedua pemeriksaan harus mengembalikan nilai `True`.

### Langkah 3: Pembuatan Virtual Environment dan Instalasi Dependensi Python

Buat virtual environment `.venv`, aktifkan, perbarui `pip`, lalu pasang pustaka inti dan modul tambahan yang diperlukan:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install numpy psutil
```

Pasang paket opsional berikut sesuai fitur yang akan diaktifkan:

```powershell
# Opsional: YouTube Live Co-Host
pip install pytchat

# Opsional: Visi permainan otonom VLA & deteksi YOLO
pip install opencv-python onnxruntime

# Opsional: Biner Chromium Playwright terisolasi (bila Brave tidak terpasang)
$env:PLAYWRIGHT_BROWSERS_PATH = ".\.playwright_browsers"
.\.venv\Scripts\playwright.exe install chromium
```

**Verifikasi keberhasilan:** Uji impor modul Python utama pada virtual environment:

```powershell
.\.venv\Scripts\python.exe -c "import aiohttp, websockets, openai, groq, sounddevice, numpy, psutil; print('Dependensi Python inti siap')"
```

Perintah harus mencetak `Dependensi Python inti siap` tanpa galat `ModuleNotFoundError`.

### Langkah 4: Instalasi Dependensi Frontend

Pasang paket JavaScript untuk `desktop_pet` dan `control_center` langsung dari direktori root proyek:

```powershell
npm --prefix desktop_pet install
npm --prefix control_center install
```

**Verifikasi keberhasilan:** Pastikan direktori `node_modules` inti telah terbentuk:

```powershell
Test-Path .\desktop_pet\node_modules\@pixiv\three-vrm; Test-Path .\control_center\node_modules\react
```

Kedua pemeriksaan harus mengembalikan nilai `True`.

### Langkah 5: Penempatan File Avatar VRM di Direktori Root

File model avatar `.vrm` tidak disertakan dalam repositori karena dikecualikan pada `.gitignore` (`*.vrm`). Letakkan file avatar berformat **VRM 1.0** langsung di **direktori root proyek** (bukan di dalam subfolder `desktop_pet/`):

```text
Virtual-AI/
├── Mooie_Avatar.vrm                  <-- Wajib (model avatar utama VRM 1.0)
├── Mooie_Hangout_Avatar.vrm          <-- Opsional (model avatar pakaian alternatif)
├── server.py
├── index.html
├── desktop_pet/
└── control_center/
```

Satu file pada direktori root secara otomatis dibagikan kepada Web Companion (`index.html`), Desktop Pet Tauri v2 (melalui skema protokol aman `mooieasset://`), serta mode fallback Electron.

**Verifikasi keberhasilan:**

```powershell
Test-Path .\Mooie_Avatar.vrm
```

Perintah harus mengembalikan `True`.

### Langkah 6: Konfigurasi File `.env` dan Validasi Awal

Salin template `.env.example` menjadi `.env`:

```powershell
Copy-Item .env.example .env
```

Buka `.env` menggunakan editor teks, lalu isi minimal kredensial inti berikut:
- `NINEROUTER_BASE_URL` dan `NINEROUTER_API_KEY` (serta `LLM_MODEL` bila berbeda dari nilai bawaan).
- `GROQ_API_KEY` (Speech-to-Text Whisper).
- `FISH_API_KEY` dan `FISH_MODEL_ID` (Text-to-Speech Fish Audio).
- `DISCORD_BOT_TOKEN` (opsional, hanya bila Discord Bot digunakan).

> **Catatan Keamanan:** File `.env` tercantum pada `.gitignore` dan tidak boleh dikirim ke repositori publik. Setelah Control Center berjalan, seluruh pengaturan operasional harian serta API Vault dapat dikelola langsung dari antarmuka grafis.

Lakukan validasi konfigurasi tanpa memerlukan akses mikrofon:

```powershell
.\.venv\Scripts\python.exe onboarding.py --check
```

Untuk memilih perangkat mikrofon, mengukur *noise floor* VAD, dan melakukan uji suara TTS secara interaktif, jalankan:

```powershell
.\.venv\Scripts\python.exe onboarding.py
```

**Verifikasi keberhasilan:** `onboarding.py --check` melaporkan seluruh kunci wajib tersedia tanpa peringatan kunci wajib yang kosong.

### Langkah 7: Kompilasi Binary Desktop Pet

Jalankan skrip build Desktop Pet dari direktori root proyek:

```powershell
.\desktop_pet\build_tauri.bat
```

Skrip ini menjalankan dua tahap otomatis:
1. `[1/2]` Sinkronisasi aset UI ke `desktop_pet\src-tauri\ui_dist` melalui `sync_tauri_ui.py`.
2. `[2/2]` Kompilasi binary release Rust Tauri v2 (`cargo build --release`) dengan cache lokal `.cargo_cache`.

Lokasi output binary Desktop Pet:
- `desktop_pet\src-tauri\target\release\mooie-desktop-pet.exe`

**Verifikasi keberhasilan:**

```powershell
Test-Path .\desktop_pet\src-tauri\target\release\mooie-desktop-pet.exe
```

Perintah harus mengembalikan `True`.

### Langkah 8: Kompilasi Binary Control Center

Jalankan skrip build Control Center dari direktori root proyek:

```powershell
.\control_center\build_control_center.bat
```

Skrip ini mengeksekusi tiga tahap build beserta penyalinan otomatis ke direktori root:
1. **`[1/3]` Pemasangan Dependensi Frontend**: Menjalankan `npm ci` (apabila `package-lock.json` tersedia) atau `npm install`.
2. **`[2/3]` Build Frontend Vite + TypeScript**: Menjalankan pemeriksaan tipe (`tsc --noEmit`) dan bundling produksi (`vite build`).
3. **`[3/3]` Kompilasi Release Binary Tauri v2**: Menjalankan `cargo build --release` pada `control_center\src-tauri`, lalu menyalin `mooie-control-center.exe` menjadi **`Mooie AI.exe`** serta menyalin **`WebView2Loader.dll`** ke direktori root proyek.

> **Catatan:** Pastikan tidak ada instansi `Mooie AI.exe` yang sedang berjalan (termasuk di System Tray) sebelum menjalankan ulang skrip build agar proses penyalinan file tidak ditolak oleh Windows.

Setelah Langkah 7 dan Langkah 8 selesai, pohon file `.exe` dan DLL hasil kompilasi pada proyek akan tersusun sebagai berikut:

```text
Virtual-AI/
├── Mooie AI.exe                                                  <-- Binary utama (hasil salinan otomatis di root)
├── WebView2Loader.dll                                            <-- Library pendamping WebView2
├── start_control_center.bat                                      <-- Skrip peluncur cepat Mooie AI.exe
├── control_center/src-tauri/target/release/
│   ├── mooie-control-center.exe                                  <-- Binary sumber Control Center
│   └── WebView2Loader.dll
└── desktop_pet/src-tauri/target/release/
    └── mooie-desktop-pet.exe                                     <-- Binary Desktop Pet 3D VRM
```

**Verifikasi keberhasilan:**

```powershell
Test-Path ".\Mooie AI.exe"; Test-Path ".\WebView2Loader.dll"
```

Kedua pemeriksaan harus mengembalikan `True`.

---

## 5. Cara Menjalankan Mooie

### Alur Eksekusi `start_control_center.bat` dan `Mooie AI.exe`

Metode peluncuran utama yang direkomendasikan adalah menjalankan skrip peluncur dari direktori root proyek atau mengklik dua kali **`Mooie AI.exe`** secara langsung:

```powershell
.\start_control_center.bat
```

Tahapan yang terjadi saat `.\start_control_center.bat` dijalankan:
1. Skrip mengatur direktori kerja ke root proyek dan memeriksa keberadaan **`Mooie AI.exe`** pada direktori root terlebih dahulu; apabila belum ada, skrip memeriksa jalur cadangan `control_center\src-tauri\target\release\mooie-control-center.exe`.
2. Apabila kedua file `.exe` tersebut belum ditemukan, skrip menampilkan pesan galat (`[ERROR] Binary Mooie AI belum ditemukan`) dan mengarahkan pengguna untuk menjalankan `control_center\build_control_center.bat` terlebih dahulu.
3. Apabila file `.exe` ditemukan, skrip mengeksekusi `start "" "<jalur-exe>"` lalu segera menutup jendela terminalnya sehingga hanya jendela grafis **Mooie AI — Control Center** yang tampil tanpa konsol CMD terbuka.
4. Setelah jendela **Mooie AI — Control Center** terbuka, secara bawaan (`auto_start_on_launch = true`) supervisor menyalakan keempat layanan secara berurutan di dalam Windows Job Object:
   - **`server.py` (`:8000`)** -> supervisor menunggu hingga `GET /api/health` merespons siap (batas tunggu hingga 20 detik).
   - **`mooie-desktop-pet.exe`** (Desktop Pet 3D VRM; atau Electron apabila runtime cadangan dipilih).
   - **`game_watcher.py` (`:8001`)** (pengamatan layar, VAD suara, YouTube Live Co-Host, dan Local API).
   - **`discord_bot.py`** (bot kanal teks dan Voice Channel Discord).

### Navigasi 5 Kelompok Menu Sidebar Control Center

Antarmuka grafis **Mooie AI — Control Center** menyediakan 5 kelompok menu pada panel sisi kiri:

| Kelompok Sidebar | Sub-Menu | Ringkasan Fungsi |
| :--- | :--- | :--- |
| **Studio Deck** | `Services & Control`, `Live Status & Memory` | Tombol Start/Stop/Restart per layanan maupun massal, pemilihan runtime Desktop Pet (`tauri` / `electron`), sakelar *Auto-Start on Launch*, serta pemantauan status kesehatan, PID, *uptime*, dan penggunaan memori pohon proses. |
| **Live Console** | `All Logs`, `Server (:8000)`, `Desktop Pet`, `Game Watcher (:8001)`, `Discord Bot` | Penampil log waktu nyata hingga 2.000 baris per layanan dan kanal `build`, filter tingkat pesan (`info`, `warn`, `error`), indikator jumlah galat, serta pembersihan log. |
| **Stream & Persona** | `YouTube Live Co-Host`, `Identity & Idle`, `Avatar & Sleep` | Koneksi/diskoneksi siaran YouTube Live secara dinamis, kebijakan privasi nama pengguna, monolog bawah sadar, pemindaian berkas `.vrm` di root proyek, serta pengaturan dan kontrol manual jadwal tidur. |
| **Voice & Audio** | `Mic & Voice Mode`, `VAD & Anti-Hallucination` | Pemilihan perangkat mikrofon aktif, peralihan mode `turn_based`/`duplex`, sakelar filter derau kipas dan *auto-gain*, serta penyetelan parameter VAD dan daftar blokir halusinasi Whisper. |
| **System & Skills** | `Game Watcher & Admin`, `Skills & Maintenance`, `Developer Tools`, `API Vault` | Pengaturan monitor target, deteksi layar statis, elevasi Administrator UAC, manajemen backup mingguan serta skill Playwright/Piano, *file watcher* `.py`, kompilasi ulang Desktop Pet, dan brankas API tersamar beserta uji koneksi 9router. |

### Opsi Operasional, System Tray, dan Shortcut Desktop

- **Membuka Control Center Tanpa Auto-Start (`--no-autostart`)**: Jalankan perintah berikut pada PowerShell apabila ingin membuka antarmuka konfigurasi tanpa menyalakan keempat layanan secara otomatis:
  ```powershell
  & ".\Mooie AI.exe" --no-autostart
  ```
  Pengaturan permanen juga dapat diubah melalui sakelar *Auto-Start on Launch* pada menu *Studio Deck*.
- **Minimize ke System Tray (`X`)**: Menekan tombol tutup (`X`) pada jendela Control Center saat masih terdapat layanan aktif akan menyembunyikan jendela ke **System Tray** tanpa menghentikan layanan di latar belakang. Klik kiri ikon tray **Mooie AI** untuk menampilkan jendela kembali.
- **Menghentikan Seluruh Layanan Secara Bersih**: Klik kanan ikon tray **Mooie AI** lalu pilih **Keluar**. Tindakan ini menghentikan seluruh layanan secara terurut dan menutup **Windows Job Object (`KILL_ON_JOB_CLOSE`)** sehingga tidak ada proses latar belakang yang tertinggal.
- **Membuat Shortcut Desktop (Opsional)**: Klik kanan berkas **`Mooie AI.exe`** di direktori root proyek, pilih *Show more options* (Windows 11) lalu *Send to* -> *Desktop (create shortcut)*. Pastikan kolom *Start in* pada properti pintasan mengarah ke direktori root proyek agar skrip menemukan `.env` dan `.venv`.

### Mode Peluncuran Alternatif

Apabila diperlukan pengujian atau eksekusi terpisah di luar Control Center, gunakan perintah berikut dari direktori root proyek:

| Kebutuhan | Perintah (PowerShell) | Keterangan |
| :--- | :--- | :--- |
| Seluruh komponen pada konsol terpisah | `.\start_all.bat` | Membuka 4 jendela terminal terpisah; tambahkan argumen `--electron` untuk memaksa Desktop Pet fallback Electron. |
| Web Server dan WebSocket saja | `.\.venv\Scripts\python.exe server.py` | Membuka Web Companion pada `http://localhost:8000` (akses LAN tersedia pada IP lokal). |
| Desktop Pet Tauri v2 saja | `.\start_pet_tauri.bat` | Menjalankan binary Tauri v2 melalui `desktop_pet\desktop_pet.py --tauri`. |
| Desktop Pet Fallback Electron | `.\.venv\Scripts\python.exe desktop_pet\desktop_pet.py --electron` | Mode cadangan apabila binary Tauri v2 belum dikompilasi. |
| Game Watcher dan Voice VAD saja | `.\.venv\Scripts\python.exe game_watcher\game_watcher.py` | Menjalankan pengamat layar, VAD suara, YouTube Live Co-Host, dan Local API `:8001`. |
| Discord Bot saja | `.\.venv\Scripts\python.exe discord_bot.py` | Menjalankan bot teks dan Voice Channel Discord secara terpisah. |

### Daftar 9 Pintasan Global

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

---

## 6. Struktur Direktori

```text
Virtual-AI/
├── control_center/                 # Mooie Control Center (Tauri v2 + React 19 + Vite + Tailwind v4)
│   ├── src/                        # Antarmuka TypeScript (5 kelompok navigasi, telemetri, API Vault)
│   ├── src-tauri/                  # Backend Rust supervisor, Windows Job Object, atomic .env store
│   ├── build_control_center.bat    # Skrip build release -> menyalin Mooie AI.exe dan WebView2Loader.dll ke root
│   └── README.md                   # Dokumentasi teknis Mooie Control Center
├── desktop_pet/                    # Desktop Pet 3D VRM (Tauri v2 utama + fallback Electron)
│   ├── src-tauri/                  # Aplikasi native Rust + WebView2 + protokol mooieasset://
│   ├── js/                         # Modul 3D (motion_controllers.js, sleep_system.js, lighting.js)
│   ├── renderer.js                 # Orkestrator renderer Three.js dan Adaptive FPS 60/30/12
│   ├── desktop_pet.py              # Launcher otomatis Tauri v2 dengan fallback Electron
│   ├── sync_tauri_ui.py            # Sinkronisasi aset frontend ke src-tauri/ui_dist
│   ├── build_tauri.bat             # Skrip kompilasi release binary mooie-desktop-pet.exe
│   └── README.md                   # Dokumentasi teknis Desktop Pet
├── game_watcher/                   # Pengamat layar dual-monitor, VAD suara dan Local API (:8001)
│   ├── game_watcher.py             # Mesin utama watcher, voice chat, YouTube Co-Host dan VLA
│   ├── voice_vad.py                # DSP audio, VAD pita suara dan gerbang anti-halusinasi STT
│   ├── local_api.py                # Micro-server HTTP lokal pada 127.0.0.1:8001
│   └── README.md                   # Dokumentasi teknis Game Watcher dan Local API
├── web/                            # Aset frontend Web Companion dan PWA (styles.css, app.js, motion)
├── docs/images/                    # Aset visual dokumentasi (banner, Control Center, Web, & Desktop Pet)
├── modules/                        # Inti backend Python (config, db, memory, hybrid_search, llm,
│                                   # tts, stt, cleaner, expressions, files, automation,
│                                   # permissions, piano_intent, youtube_chat, game_controller/)
├── skills/                         # Sistem skill modular (backup, browser, coding, piano)
├── tests/                          # Suite pengujian otomatis Python (unittest) dan paritas motion JS
├── index.html                      # Halaman utama Web Companion 3D (PWA)
├── README.md                       # Dokumentasi utama (Bahasa Inggris)
├── README.id.md                    # Dokumentasi utama (Bahasa Indonesia)
├── manifest.json / sw.js           # Manifest dan Service Worker PWA
├── server.py                       # Server HTTP + WebSocket terpadu (:8000) dan security middleware
├── discord_bot.py                  # Layanan Discord Bot (Text Channel + Voice Channel)
├── onboarding.py                   # Utilitas validasi konfigurasi .env dan kalibrasi mikrofon
├── start_control_center.bat        # Peluncur cepat Mooie Control Center (Mooie AI.exe)
├── start_all.bat                   # Peluncur alternatif seluruh komponen pada konsol terpisah
├── start_pet_tauri.bat             # Peluncur mandiri Desktop Pet Tauri v2
├── run_tests.bat                   # Eksekutor seluruh suite pengujian Python + JavaScript
├── requirements.txt                # Daftar dependensi Python inti proyek
├── .env.example                    # Template variabel lingkungan (tanpa kredensial asli)
├── LICENSE                         # Lisensi perangkat lunak (MIT License)
└── .gitignore                      # Pengecualian .env, basis data, cache, binary, dan file .vrm
```

> **Berkas Dihasilkan Secara Lokal (Diabaikan Git):** `Mooie AI.exe`, `WebView2Loader.dll`, `Mooie_Avatar.vrm`, `.env`, `.venv/`, `.cargo_cache/`, `.npm_cache/`, `.playwright_browsers/`, dan basis data SQLite.

---

## 7. Ringkasan Variabel Lingkungan

Daftar lengkap variabel beserta nilai bawaannya tersedia pada [`.env.example`](.env.example).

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

## 8. Pengujian Otomatis

Jalankan seluruh pengujian unit Python (`unittest`) serta pengujian paritas sistem gerak JavaScript:

```powershell
.\run_tests.bat
```

Jalankan pengujian unit backend Rust milik Mooie Control Center:

```powershell
cargo test --manifest-path control_center\src-tauri\Cargo.toml
```

Jalankan pemeriksaan tipe TypeScript pada antarmuka Control Center:

```powershell
npm --prefix control_center run typecheck
```

---

## 9. Pemecahan Masalah Umum

| Gejala / Pesan Galat | Kemungkinan Penyebab | Solusi |
| :--- | :--- | :--- |
| **`[ERROR] Binary Mooie AI belum ditemukan`** saat menjalankan `start_control_center.bat` | Binary Control Center belum dikompilasi atau gagal disalin ke root proyek. | Jalankan `.\control_center\build_control_center.bat` dari direktori root proyek. Pastikan tidak ada instansi `Mooie AI.exe` yang aktif di System Tray saat proses kompilasi berlangsung. |
| **Perintah `cargo`, `rustc`, atau `gcc` tidak dikenali** saat menjalankan skrip build | Rust Toolchain (`rustup`) atau compiler C/C++ Windows (`TDM-GCC-64` / Visual Studio Build Tools C++) belum terpasang atau belum masuk `PATH`. | Pasang Rust melalui `rustup` dan pasang TDM-GCC-64 (target GNU) atau Visual Studio Build Tools C++ (target MSVC), lalu tutup dan buka ulang jendela PowerShell sebelum menjalankan ulang skrip build. |
| **Galat `WebView2Loader.dll` hilang** atau jendela aplikasi gagal tampil | File `WebView2Loader.dll` terpisah dari `Mooie AI.exe` atau Microsoft Edge WebView2 Runtime belum terpasang di Windows. | Pastikan `WebView2Loader.dll` berada pada direktori yang sama dengan `Mooie AI.exe` (jalankan ulang `.\control_center\build_control_center.bat`), serta pasang *Microsoft Edge WebView2 Runtime* resmi dari Microsoft. |
| **Avatar 3D tidak muncul** pada Desktop Pet atau Web Companion | File `Mooie_Avatar.vrm` belum diletakkan di direktori root proyek, format VRM tidak sesuai (bukan VRM 1.0), atau paket `desktop_pet/node_modules` belum terpasang. | Pastikan `Mooie_Avatar.vrm` berada langsung di direktori root proyek (`Test-Path .\Mooie_Avatar.vrm`), pastikan `npm --prefix desktop_pet install` sudah selesai, lalu jalankan ulang `.\desktop_pet\build_tauri.bat`. |
| **Port `8000` atau `8001` sedang digunakan** (*Address already in use*) | Terdapat instansi `server.py` atau `game_watcher.py` terdahulu yang masih berjalan di latar belakang, atau aplikasi lain menggunakan port yang sama. | Hentikan instansi Mooie melalui System Tray -> **Keluar**. Apabila port masih terkunci, periksa PID dengan `Get-NetTCPConnection -LocalPort 8000,8001 -State Listen` lalu hentikan proses terkait dengan `Stop-Process -Id <PID> -Force`, atau ubah variabel `PORT` pada `.env`. |
| **Kontrol agen permainan (`Ctrl+Alt+G`) atau pintasan global tidak merespons di dalam game** | Permainan berjalan dengan hak akses Administrator sehingga Windows UIPI memblokir input dari proses non-elevasi. | Jalankan Control Center sebagai Administrator melalui tombol *Relaunch as Administrator* pada menu *System & Skills -> Game Watcher & Admin*, atau klik kanan `Mooie AI.exe` lalu pilih *Run as administrator*. |
| **Mikrofon tidak menangkap suara atau sering terjadi transkripsi palsu (derau kipas / gema TTS)** | Perangkat input salah, *noise floor* belum dikalibrasi, atau mode `duplex` digunakan tanpa headphone. | Jalankan `.\.venv\Scripts\python.exe onboarding.py` untuk memilih mikrofon dan mengkalibrasi VAD. Gunakan `VOICE_MODE=turn_based` bila tidak mengenakan headphone, aktifkan `MIC_FAN_FILTER=true`, dan sesuaikan `VAD_ENERGY_THRESHOLD` melalui menu *Voice & Audio* pada Control Center. |

---

## 10. Keamanan dan Akses Jarak Jauh

Web Companion pada `server.py` dapat diakses dari perangkat seluler maupun jaringan eksternal melalui Cloudflare Tunnel:

```powershell
cloudflared tunnel --url http://localhost:8000
```

Dua lapisan pengamanan diterapkan secara otomatis untuk melindungi instansi lokal:

1. **Static Security Middleware (`static_security_middleware` di `server.py`)**:
   - Memblokir akses HTTP statis dengan respons `403 Forbidden` ke seluruh file atau direktori berawalan titik (`.env`, `.git`, `.venv`, dan sejenisnya).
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

---

## Lisensi

Proyek ini didistribusikan di bawah ketentuan **[MIT License](LICENSE)**. Model avatar `.vrm` pihak ketiga maupun kunci API layanan eksternal tunduk pada ketentuan lisensi masing-masing penyedia.
