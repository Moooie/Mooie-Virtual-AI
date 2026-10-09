# Mooie - 3D Virtual AI Anime Assistant

Mooie adalah asisten virtual anime 3D berbasis web interaktif dengan avatar VRM (VRoid), suara Text-to-Speech (Fish Audio), transkripsi Speech-to-Text cerdas (Groq Whisper), integrasi model AI Vibe-Combos (9router), serta kemampuan membaca berbagai format berkas (PDF, Word, Excel, PPTX, Kode, Foto).

Dapat diakses melalui browser PC, perangkat mobile (PWA), maupun dari jaringan internet luar rumah via Cloudflare Tunnel.

---

## Fitur Utama

- **3D VRM Interactive Avatar**: Render Three.js dengan avatar VRoid 3D, animasi ekspresi wajah, kedipan mata, dan sinkronisasi bibir (*lip-sync*).
- **Multi-Modal AI Chat**: Didukung model Vibe-Combos melalui 9router, percakapan santai alami dan kemampuan penalaran cerdas.
- **Voice Input (STT)**: Perekaman suara dengan toggle ON/OFF menggunakan model Groq Whisper (`whisper-large-v3-turbo`).
- **Voice Response (TTS)**: Suara karakter lembut dan ceria menggunakan Fish Audio API (`s2.1-pro-free`).
- **File Analyzer & Summarizer**:
  - Dokumen: PDF (`pypdf`), Word DOCX (`python-docx`), Excel (`openpyxl`), PPTX (`python-pptx`), Teks/Kode.
  - Gambar: Pengenalan visual multi-modal (*Vision*).
- **Otomatisasi Sistem**: Membuat dokumen Word/Notepad otomatis, pencarian web, kalkulator, dan VS Code.
- **Dukungan Mobile & PWA**: Terpasang sebagai aplikasi *fullscreen* mandiri di Android tanpa browser address bar.
- **Cloudflare Tunnel Ready**: Server terpadu satu port (Port 8000) yang mendukung HTTPS dan Secure WebSocket (`wss://`).

---

## Struktur Proyek

```text
├── index.html          # Frontend Web (Three.js 3D VRM & UI Chat)
├── server.py           # Server WebSocket & HTTP terpadu (Port 8000)
├── modules/
│   ├── config.py       # Konfigurasi & auto-loader environment
│   ├── llm.py          # Integrasi 9router Vibe-Combos
│   ├── tts.py          # Fish Audio TTS & translasi chunking
│   ├── stt.py          # Groq Whisper Speech-to-Text
│   ├── cleaner.py      # Pembersih teks TTS (filter tanda baca & emoji)
│   ├── files.py        # Ekstraksi berkas (PDF, Word, Excel, PPTX, Kode)
│   ├── memory.py       # Memori cache persisten berkas
│   ├── automation.py   # Otomatisasi desktop & sistem
│   └── expressions.py  # Deteksi emosi avatar
├── manifest.json       # Konfigurasi PWA Mobile
├── sw.js               # Service Worker PWA
├── Mooie_Avatar.vrm    # Model 3D Avatar VRoid
├── requirements.txt    # Daftar dependensi Python
├── .env.example        # Template konfigurasi API Key
└── .gitignore          # Pengaman API Key & file sensitif
```

---

## Panduan Instalasi & Menjalankan

### 1. Kloning Repositori
```bash
git clone https://github.com/<username>/<repository-name>.git
cd <repository-name>
```

### 2. Pasang Dependensi Python
```bash
pip install -r requirements.txt
```

### 3. Konfigurasi API Key
Salin file `.env.example` menjadi `.env`:
```bash
cp .env.example .env
```
Buka file `.env` dan masukkan API Key Anda:
```env
# 9router
NINEROUTER_BASE_URL=http://localhost:20128/v1
NINEROUTER_API_KEY=your_9router_api_key
LLM_MODEL=Vibe-Combos

# Groq (Whisper STT)
GROQ_API_KEY=your_groq_api_key

# Fish Audio (TTS)
FISH_API_KEY=your_fish_audio_api_key
FISH_MODEL_ID=01be73ffedae44e39bd339f59e208dd3
FISH_TTS_ENGINE=s2.1-pro-free
```

### 4. Jalankan Aplikasi
```bash
python server.py
```
Buka browser di:
- **PC**: `http://localhost:8000`
- **HP (WiFi yang sama)**: `http://<IP-PC-ANDA>:8000`

---

## Menghubungkan ke Internet (Cloudflare Tunnel)

Agar dapat diakses dari HP di luar rumah:
```bash
cloudflared tunnel --url http://localhost:8000
```
Buka URL `https://xxxx.trycloudflare.com` yang dihasilkan di browser HP Anda.
