@echo off
setlocal
cd /d "%~dp0"

echo [1/2] Sinkronisasi aset UI ke src-tauri\ui_dist...
set "PYTHON_EXE=%~dp0..\.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"
"%PYTHON_EXE%" "%~dp0sync_tauri_ui.py"
if errorlevel 1 exit /b 1

echo [2/2] Compile release binary Tauri v2 (Drive D cache)...
set "CARGO_HOME=%~dp0..\.cargo_cache"
set "TEMP=%~dp0..\.cargo_cache\tmp"
set "TMP=%~dp0..\.cargo_cache\tmp"
if not exist "%TEMP%" mkdir "%TEMP%"
set "PATH=C:\TDM-GCC-64\bin;%USERPROFILE%\.cargo\bin;C:\Windows\System32;C:\Windows"
set "RUSTFLAGS=-C link-self-contained=yes"

pushd "%~dp0src-tauri"
cargo build --release
set "BUILD_ERR=%ERRORLEVEL%"
popd

if not "%BUILD_ERR%"=="0" (
    echo [ERROR] Build Tauri gagal dengan kode %BUILD_ERR%.
    exit /b %BUILD_ERR%
)

echo [OK] Binary siap di: %~dp0src-tauri\target\release\mooie-desktop-pet.exe
exit /b 0
