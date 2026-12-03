# Mooie - 3D Virtual AI Anime Companion

Mooie adalah asisten virtual anime 3D multi-platform dengan avatar **VRM 1.0** (Three.js + `@pixiv/three-vrm`), suara **Text-to-Speech (Fish Audio)**, transkripsi **Speech-to-Text (Groq Whisper)**, model **LLM/VLM multi-modal (9router)**, **Desktop Pet native Tauri v2 (60/30/12 FPS)**, **Dual-Monitor Game Watcher & Hands-Free Voice Chat**, **Discord Bot (Text + Voice Channel)**, serta memori jangka panjang berbasis **SQLite FTS5 + Hybrid Search offline**.

---

## Fitur Utama

- **Desktop Pet Transparan (Tauri v2 + Fallback Electron)**: Jendela transparan *always-on-top*, *per-pixel click-through*, 3-point adaptive lighting, animasi prosedural 19 emosi + *roaming* lintas monitor, **Adaptive FPS (60 FPS aktif / 30 FPS idle / 12 FPS mode tidur dinamis)**, dan kasur 3D saat tidur (`Ctrl+Alt+S`).
- **Web Companion & PWA (`index.html` + `web/`)**: Streaming LLM-to-TTS FIFO, Markdown renderer, pengganti pakaian avatar, latar dinamis, Companion Drawer, dan proteksi middleware file sensitif untuk Cloudflare Tunnel.
- **Game Watcher & Hands-Free Voice Chat (`game_watcher/`)**: Pemantau layar dual-monitor, deteksi layar statis, VAD pita suara + filter derau kipas + anti-halusinasi Whisper, YouTube Live Chat co-host terisolasi, dan agen otonom VLA.
- **Discord Bot (`discord_bot.py`)**: Balasan teks + voice note MP3 di text channel, pembaca lampiran (PDF, DOCX, XLSX, PPTX, kode, gambar), serta obrolan real-time di Voice Channel (`!join` / `/join`).
- **Memori & Hybrid Retrieval (`modules/db.py`, `memory.py`, `hybrid_search.py`)**: Retensi otomatis 7 hari dengan *Pre-Retention Distiller* ke fakta permanen (`long_term_facts`), mikro-ekstraktor asinkron, dan pencarian hybrid FTS5 + TF-IDF offline.
- **Sistem Skill Modular (`skills/`)**: Automated Weekly Backup (enkripsi `.env` DPAPI), Browser Automation (Playwright + privacy guard + killswitch `Ctrl+Alt+X`), Coding Agent sandbox, dan Piano Virtual.

---

## Struktur Proyek

```text
├── index.html                  # Markup utama Web 3D Companion (PWA)
├── web/                        # Frontend Web modular (styles.css, app.js, motion_controllers.js)
├── server.py                   # Server HTTP + WebSocket terpadu (Port 8000) + static security guard
├── discord_bot.py              # Bot Discord (Text Channel + Voice Channel)
├── onboarding.py               # Wizard validasi konfigurasi & kalibrasi mikrofon
├── desktop_pet/                # Desktop Pet Tauri v2 (utama) + Electron (fallback)
│   ├── src-tauri/              # Aplikasi native Rust + WebView2 DirectComposition
│   ├── js/                     # Modul ES (motion_controllers.js, sleep_system.js, lighting.js)
│   ├── renderer.js             # Orkestrator renderer 3D & loop 60/30/12 FPS
│   ├── desktop_pet.py          # Launcher otomatis Tauri v2 -> fallback Electron
│   ├── sync_tauri_ui.py        # Sinkronisasi aset UI ke src-tauri/ui_dist
│   └── build_tauri.bat         # Skrip build release binary Tauri v2
├── game_watcher/               # Dual-monitor watcher, hands-free VAD & local shortcut API (:8001)
│   ├── game_watcher.py         # Mesin utama watcher & voice chat
│   ├── voice_vad.py            # DSP audio, VAD pita suara & filter anti-halusinasi STT
│   └── local_api.py            # HTTP micro-server kontrol shortcut Desktop Pet
├── modules/                    # Core backend (config, db, memory, hybrid_search, llm, tts, stt, cleaner, automation, game_controller/)
├── skills/                     # Plugin skill (backup, browser, coding, piano)
├── tests/                      # Seluruh suite unit test Python & paritas motion JS
├── start_all.bat               # Launcher terpadu (Server + Tauri Pet + Game Watcher + Discord Bot)
├── start_pet_tauri.bat         # Shortcut 1-klik Desktop Pet Tauri v2 saja
├── run_tests.bat               # Menjalankan seluruh test Python + JS
├── .env.example                # Template variabel lingkungan (tanpa API key asli)
└── .gitignore                  # Pemblokir .env, database, cache, dan file .vrm pribadi
```

---

## Panduan Instalasi & Menjalankan

### 1. Kloning Repositori & Pasang Dependensi
```bash
git clone https://github.com/Moooie/Virtual-AI.git
cd Virtual-AI
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
npm --prefix desktop_pet install
```

### 2. Siapkan Model Avatar 3D (`.vrm`)
File `.vrm` pribadi tidak disertakan di repositori GitHub (`*.vrm` diabaikan di `.gitignore`).
Letakkan file avatar VRM 1.0 Anda di **root folder proyek** dengan nama:
- `Mooie_Avatar.vrm` *(avatar utama — wajib)*
- `Mooie_Hangout_Avatar.vrm` *(avatar santai/kedua — opsional untuk fitur ganti baju)*

Satu salinan di root otomatis dibaca bersama oleh Web (`index.html`), Tauri v2 (`mooieasset://`), dan Electron fallback.

### 3. Konfigurasi `.env`
Salin `.env.example` menjadi `.env`, lalu isi API key Anda sendiri (file `.env` tidak pernah ikut terunggah ke GitHub):
```bash
copy .env.example .env
```
Jalankan pengecekan awal:
```bash
python onboarding.py --check
```

### 4. Build Desktop Pet Tauri v2 (Windows)
```bat
desktop_pet\build_tauri.bat
```
Binary hasil kompilasi tersimpan di `desktop_pet/src-tauri/target/release/mooie-desktop-pet.exe`.

### 5. Jalankan Aplikasi
- **Semua komponen sekaligus (Windows)**: klik `start_all.bat`
- **Web Server saja**: `python server.py` → buka `http://localhost:8000`
- **Desktop Pet Tauri v2 saja**: klik `start_pet_tauri.bat` *(fallback Electron: `python desktop_pet\desktop_pet.py --electron`)*
- **Discord Bot saja**: `python discord_bot.py`
- **Jalankan seluruh tes**: `run_tests.bat`

---

## Akses Jarak Jauh (Cloudflare Tunnel)

```bash
cloudflared tunnel --url http://localhost:8000
```
`server.py` menyertakan middleware keamanan statis yang otomatis memblokir akses HTTP ke `.env`, `database/`, `storage/`, `modules/`, `skills/`, dan file `.py`/`.db` dengan respons `403 Forbidden`.
