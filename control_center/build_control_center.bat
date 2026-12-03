@echo off
setlocal
cd /d "%~dp0"

set "npm_config_cache=%~dp0..\.npm_cache"
set "CARGO_HOME=%~dp0..\.cargo_cache"
set "TEMP=%~dp0..\.cargo_cache\tmp"
set "TMP=%~dp0..\.cargo_cache\tmp"
if not exist "%npm_config_cache%" mkdir "%npm_config_cache%"
if not exist "%TEMP%" mkdir "%TEMP%"

set "PATH=C:\TDM-GCC-64\bin;%USERPROFILE%\.cargo\bin;C:\Windows\System32;C:\Windows;%PATH%"
set "RUSTFLAGS=-C link-self-contained=yes"

echo [1/3] Memasang dependensi frontend Control Center...
if exist "%~dp0package-lock.json" (
    call npm ci
) else (
    call npm install
)
if errorlevel 1 (
    echo [ERROR] Instalasi dependensi npm gagal.
    exit /b 1
)

echo [2/3] Membangun frontend Vite + TypeScript...
call npm run build
if errorlevel 1 (
    echo [ERROR] Build frontend Vite gagal.
    exit /b 1
)

echo [3/3] Compile release binary Tauri v2...
pushd "%~dp0src-tauri"
cargo build --release
set "BUILD_ERR=%ERRORLEVEL%"
popd

if not "%BUILD_ERR%"=="0" (
    echo [ERROR] Build Tauri Control Center gagal dengan kode %BUILD_ERR%.
    exit /b %BUILD_ERR%
)

echo [OK] Binary siap di: %~dp0src-tauri\target\release\mooie-control-center.exe
exit /b 0
