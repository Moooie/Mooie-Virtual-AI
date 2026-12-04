# Mooie Game Watcher, Voice VAD, dan Local API

Modul `game_watcher/` merupakan layanan pendamping layar dan suara waktu nyata untuk **Mooie Virtual AI**. Komponen ini mengintegrasikan pengamatan layar dual-monitor, percakapan suara dua arah *hands-free*, pembaca obrolan YouTube Live terisolasi, penjadwalan tidur otomatis, agen permainan otonom berbasis Vision-Language-Action (VLA), serta micro-server HTTP lokal pada port **`127.0.0.1:8001`**.

---

## Struktur Modul

| Berkas | Fungsi |
| :--- | :--- |
| `game_watcher.py` | Mesin utama pengamatan layar, percakapan suara dua arah, integrasi YouTube Live Co-Host, manajemen jadwal tidur, orkestrasi agen permainan VLA, dan registrasi endpoint lokal. |
| `voice_vad.py` | Pemrosesan sinyal audio digital (DSP), Voice Activity Detection (VAD) berbasis pita suara manusia (200–3800 Hz), gerbang peredam derau kipas, *auto-gain*, serta filter anti-halusinasi transkripsi Whisper. |
| `local_api.py` | Server mikro HTTP lokal pada `127.0.0.1:8001` (batas payload JSON 64 KB) sebagai jembatan pintasan global Desktop Pet dan proksi kontrol dari Mooie Control Center. |

---

## Fitur Utama

1. **Pengamatan Layar Dual-Monitor dan Deteksi Layar Statis**
   - Mengambil tangkapan layar secara efisien menggunakan `mss` pada monitor target (`TARGET_MONITOR`, bawaan Monitor 2) dengan penskalaan resolusi (`CAPTURE_WIDTH` x `CAPTURE_HEIGHT`) dan kualitas kompresi terkonfigurasi (`CAPTURE_QUALITY`).
   - *Static Screen Detection* mengukur perubahan piksel antar-siklus (`STATIC_DIFF_THRESHOLD`). Apabila layar tidak mengalami perubahan signifikan hingga batas `AFK_CYCLES_TRIGGER`, pemanggilan AI Vision dihentikan guna menghemat kuota token dan CPU, lalu aktif kembali secara otomatis begitu aktivitas layar terdeteksi.

2. **Percakapan Suara Hands-Free (VAD, Filter Derau Kipas, dan Anti-Halusinasi Whisper)**
   - Mendukung mode mikrofon `continuous` (*hands-free* VAD) serta mode manual (*push-to-talk* melalui pintasan).
   - Mendukung mode interaksi `turn_based` (mikrofon menunggu hingga audio TTS selesai agar aman tanpa headphone) dan `duplex` (dengan *prefetch* chunk TTS dan *barge-in* adaptif).
   - Menerapkan *high-pass filter* (`STT_HIGHPASS_HZ`, bawaan 200 Hz), gerbang pembisuan derau kipas (`MIC_FAN_FILTER`, `STT_NOISE_GATE_BAND`), validasi rasio segmen berpita suara (`VAD_MIN_VOICED_RATIO`), ambang durasi minimum audio (`STT_MIN_AUDIO_SECONDS`), serta penyaringan frasa halusinasi Whisper (`STT_HALLUCINATION_BLOCKLIST`).

3. **YouTube Live Co-Host Terisolasi**
   - Menggunakan `modules/youtube_chat.py` dengan kebijakan **Zero-Trust Privilege Separation**: saluran obrolan penonton dipisahkan sepenuhnya dari modul otomasi Windows dan pemanggilan skill sistem.
   - Dilengkapi sanitasi ketat terhadap *prompt injection*, perintah bot spam, dan tautan berbahaya, serta mendukung koneksi/diskoneksi dinamis dari Mooie Control Center tanpa memulai ulang layanan.

4. **Penjadwalan Tidur Otomatis dan Manual**
   - Mengatur jendela tidur otomatis berdasarkan `SLEEP_START` hingga `SLEEP_END` (`SLEEP_ENABLED=true`) maupun pemicu manual melalui `Ctrl+Alt+S`.
   - Saat memasuki mode tidur, mikrofon dinonaktifkan dan pintasan aksi dikunci. Mendukung masa jeda respons saat diganggu (`SLEEP_REPLY_COOLDOWN_MINUTES`) serta kembali tidur otomatis setelah periode tanpa interaksi (`SLEEP_RETURN_IDLE_MINUTES`).

5. **Agen Permainan Otonom VLA dan Killswitch Darurat**
   - Mendukung mode pengamatan dan kendali otonom untuk Genshin Impact melalui arsitektur Vision-Language-Action (`modules/game_controller/`), diaktifkan lewat `Ctrl+Alt+G`.
   - Dilengkapi *Emergency Killswitch* (`Ctrl+Alt+K`) untuk menghentikan seluruh kendali input permainan seketika.

---

## Endpoint Local API (`http://127.0.0.1:8001`)

Micro-server ini hanya mendengarkan pada alamat *loopback* `127.0.0.1:8001` dan tidak diekspos ke jaringan eksternal.

| Metode | Endpoint | Deskripsi |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Pemeriksaan ketersediaan layanan Game Watcher (`200 OK`). |
| `GET` | `/api/voice_status` | Mengembalikan status privasi mikrofon dan status tidur untuk sinkronisasi Desktop Pet & Control Center. |
| `GET` | `/api/audio/devices` | Mengembalikan daftar perangkat input mikrofon yang tersedia pada sistem. |
| `GET` | `/api/youtube/status` | Mengembalikan status koneksi aktif YouTube Live Co-Host. |
| `POST` | `/api/youtube/connect` | Menghubungkan pembaca obrolan ke siaran YouTube Live (`{"url": "...", "interval": 25, "only_mention": false}`). |
| `POST` | `/api/youtube/disconnect` | Memutuskan koneksi pembaca obrolan YouTube Live yang sedang aktif. |
| `POST` | `/api/config/reload` | Memuat ulang variabel dari `.env` dan menyinkronkan parameter runtime tanpa restart. |
| `GET` | `/api/toggle_voice` | Mengubah status mute/unmute mikrofon atau memulai/menghentikan perekaman suara. |
| `GET` | `/api/manual_capture` | Memicu satu kali tangkapan layar pada monitor target beserta komentar. |
| `GET` | `/api/toggle_realtime` | Mengaktifkan atau menonaktifkan mode pengamatan layar real-time otomatis. |
| `GET` | `/api/toggle_sleep` | Menidurkan atau membangunkan Mooie secara manual. |
| `GET` | `/api/toggle_game_agent` | Mengaktifkan atau menonaktifkan agen permainan otomatis (VLA). |
| `GET` | `/api/stop_game_agent` | *Killswitch* untuk menghentikan agen permainan secara instan. |
| `GET` | `/api/browser_abort` | *Killswitch* untuk membatalkan dan menutup sesi otomasi peramban Playwright secara instan. |

---

## Pintasan Papan Ketik

| Pintasan | Fungsi |
| :--- | :--- |
| `Ctrl + Alt + V` | Mute/unmute mikrofon (mode *hands-free*) atau mulai/kirim suara (mode manual); membangunkan dari mode tidur. |
| `Ctrl + Alt + M` | Mengambil satu tangkapan layar pada monitor target dan memberikan komentar (mode manual). |
| `Ctrl + Alt + R` | Mengaktifkan atau menonaktifkan pengamatan layar real-time otomatis. |
| `Ctrl + Alt + S` | Menidurkan atau membangunkan Mooie secara manual. |
| `Ctrl + Alt + G` | Mengaktifkan atau menonaktifkan agen permainan otomatis (Genshin Impact VLA). |
| `Ctrl + Alt + K` | *Emergency Killswitch* untuk menghentikan kontrol agen permainan seketika. |
| `Ctrl + Alt + X` | *Emergency Killswitch* untuk menghentikan dan menutup peramban Playwright seketika. |
| `Ctrl + Alt + T` | Toggle mode tembus pandang (*Click-Through*) pada Desktop Pet. |
| `Ctrl + C` | Menghentikan proses layanan saat dijalankan pada jendela terminal mandiri. |

---

## Instalasi Dependensi dan Cara Menjalankan

### 1. Instalasi Dependensi

Seluruh dependensi Python dipasang secara terpadu dari `requirements.txt` pada direktori root proyek:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Untuk fitur opsional YouTube Live Co-Host, pastikan pustaka `pytchat` turut terpasang:

```powershell
.\.venv\Scripts\python.exe -m pip install pytchat
```

### 2. Menjalankan Layanan

- **Melalui Mooie Control Center (Direkomendasikan)**: Jalankan **`Mooie AI.exe`** di direktori root proyek (atau `start_all.bat`). Control Center menyalakan Game Watcher secara otomatis setelah `server.py` aktif serta menyediakan konfigurasi mikrofon, VAD, jadwal tidur, dan YouTube Live langsung dari antarmuka.
- **Secara Mandiri (Standalone)**:
  ```powershell
  .\.venv\Scripts\python.exe game_watcher\game_watcher.py
  ```
  Pastikan layanan penyedia LLM (**9router**) dan **`server.py`** (`:8000`) telah berjalan terlebih dahulu. Untuk fitur kendali permainan penuh pada aplikasi yang berjalan dengan hak tinggi, jalankan Control Center atau terminal sebagai Administrator.
