@echo off
title Mooie AI - Starter Terpadu
setlocal enabledelayedexpansion

REM Pindah ke direktori skrip ini berada (penting saat Run as administrator)
cd /d "%~dp0"

REM Gunakan Virtual Environment Drive D jika tersedia untuk isolasi 100 persen dari Drive C
set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "!PYTHON_EXE!" (
    set "PYTHON_EXE=python"
)

REM Semua cache & binary browser wajib di Drive D (bukan Drive C)
set "PLAYWRIGHT_BROWSERS_PATH=%~dp0.playwright_browsers"
set "PIP_CACHE_DIR=%~dp0.pip_cache"
set "BROWSER_ENGINE=auto"

echo ============================================================
echo   MOOIE VIRTUAL AI - MEMULAI SEMUA KOMPONEN
echo   Interpreter: !PYTHON_EXE!
echo ============================================================
echo.

REM Bersihkan proses lama jika ada yang menggantung
echo [0/4] Membersihkan proses lama jika ada yang menggantung...
taskkill /F /IM mooie-desktop-pet.exe >nul 2>&1
taskkill /F /IM electron.exe >nul 2>&1
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8000 ^| findstr LISTENING') do (
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -aon ^| findstr :8001 ^| findstr LISTENING') do (
    taskkill /F /PID %%a >nul 2>&1
)
ping 127.0.0.1 -n 2 >nul

REM Periksa status hak akses Administrator
net session >nul 2>&1
if !ERRORLEVEL! equ 0 (
    echo [STATUS] Berjalan dengan Hak Akses Administrator [Optimal untuk Game].
) else (
    echo [INFO] Berjalan dalam mode Standard User.
)
echo.

echo [1/4] Menjalankan server.py (Port 8000)...
start "Mooie Server" /d "%~dp0" cmd /k call "!PYTHON_EXE!" server.py

echo Menunggu server.py aktif di Port 8000...
set /a attempts=0
:WAIT_SERVER
set /a attempts+=1
curl -s -m 1 http://localhost:8000/ >nul 2>&1
if !ERRORLEVEL! equ 0 goto SERVER_READY
if !attempts! geq 10 goto SERVER_TIMEOUT
ping 127.0.0.1 -n 2 >nul
goto WAIT_SERVER

:SERVER_TIMEOUT
echo PERINGATAN: Server butuh waktu lebih lama, melanjutkan peluncuran...
goto LAUNCH_REST

:SERVER_READY
echo Server.py berhasil aktif dan siap!
goto LAUNCH_REST

:LAUNCH_REST
set "PET_FLAG=%~1"
echo.
if /I "!PET_FLAG!"=="--electron" (
    echo [2/4] Menjalankan Desktop Pet ^(Mode Electron Fallback^)...
) else (
    echo [2/4] Menjalankan Desktop Pet ^(Tauri v2 Native WebView2 / Fallback Electron^)...
)
start "Mooie Desktop Pet" /d "%~dp0" cmd /k call "!PYTHON_EXE!" desktop_pet\desktop_pet.py !PET_FLAG!

ping 127.0.0.1 -n 3 >nul

echo [3/4] Menjalankan Game Watcher (Dual-Monitor, Voice Chat, & Game Player)...
start "Mooie Game Watcher" /d "%~dp0" cmd /k call "!PYTHON_EXE!" game_watcher\game_watcher.py

ping 127.0.0.1 -n 3 >nul

echo [4/4] Menjalankan Bot Discord (Voice & Text Channel)...
start "Mooie Discord Bot" /d "%~dp0" cmd /k call "!PYTHON_EXE!" discord_bot.py

echo.
echo ============================================================
echo   Semua komponen berhasil dibuka di jendela masing-masing!
echo   - Jendela 1: Mooie Server (Bridge Port 8000)
echo   - Jendela 2: Desktop Pet (Avatar 3D VRM)
echo   - Jendela 3: Game Watcher (Observer Layar, Voice Chat & Game Player)
echo   - Jendela 4: Discord Bot (Voice & Text Channel)
echo.
echo   Shortcut Kontrol:
echo   - [Ctrl + Alt + V] : Bicara ke Mooie
echo   - [Ctrl + Alt + T] : Mode Tembus Pandang (Click-Through)
echo   - [Ctrl + Alt + M] : Amati Layar Sekali (Manual)
echo   - [Ctrl + Alt + R] : Toggle Real-Time Monitor 2
echo   - [Ctrl + Alt + G] : Toggle Auto-Play Genshin Impact (Mooie Main Game)
echo   - [Ctrl + Alt + K] : Emergency Killswitch (Hentikan Kontrol Game Seketika)
echo   - [Ctrl + Alt + X] : Emergency Killswitch Browser Playwright (Tutup Instan)
echo.
echo   Perintah Suara:
echo   - "buka website google" / "buka situs github.com" : Buka di Brave (fallback browser default)
echo   - Automasi Playwright memakai Brave bila terpasang, lalu fallback Chromium Playwright.
echo ============================================================
pause
