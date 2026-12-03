# Mooie - Dual-Monitor Screen Companion & Two-Way Voice Chat

Modul asisten teman santai yang mengamati Monitor 2 secara real-time dan dapat diajak mengobrol dua arah menggunakan suara secara langsung tanpa perlu alt-tab.

## Fitur Utama:
- **Pengamatan Monitor 2**: Khusus membaca display kedua (Main Display).
- **Static Screen Detection (Deteksi Layar Diam)**:
  - Otomatis membandingkan pergerakan piksel layar secara matematis.
  - Jika layar diam (VS Code ditinggal, AFK, tidak ada aktivitas baru), Mooie **diam sepenuhnya dan menghentikan panggilan AI Vision** (sangat hemat token & CPU).
  - Jika baru pertama kali diam selama ~30–45 detik, Mooie memberi 1 celetukan santai ("Keliatannya lagi ditinggal ya..."), lalu diam total.
  - **Auto Wake-Up**: Begitu Anda mulai mengetik atau menggerakkan layar lagi, Mooie langsung aktif kembali.
- **Two-Way Voice Chat**: Bisa diajak bicara kapan saja via shortcut `Ctrl + Alt + V`.
- **Karakter Natural**: Suasana teman santai yang mengalir, tidak mendesak bermain game.

## Shortcut Kontrol:
- **`Ctrl + Alt + V` (Voice Chat / Bicara)**: Tekan sekali untuk mulai bicara, tekan lagi untuk kirim.
- **`Ctrl + Alt + M` (Mode Manual)**: Mengambil 1 tangkapan layar Monitor 2 dan berkomentar sekali.
- **`Ctrl + Alt + R` (Mode Real-Time)**: Toggle on/off mode pengamatan otomatis.
- **`Ctrl + C`**: Keluar dari program.

## Instalasi Dependensi:
```bash
pip install mss keyboard pygame sounddevice Pillow httpx openai groq
```

## Cara Menjalankan:
```bash
python game_watcher/game_watcher.py
```
*(Pastikan 9router menyala di latar belakang).*
