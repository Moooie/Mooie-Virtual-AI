@echo off
setlocal
cd /d "%~dp0"

set "EXE_PATH=%~dp0control_center\src-tauri\target\release\mooie-control-center.exe"
if not exist "%EXE_PATH%" (
    echo [ERROR] Binary Mooie Control Center belum ditemukan:
    echo   %EXE_PATH%
    echo.
    echo Jalankan terlebih dahulu: control_center\build_control_center.bat
    pause
    exit /b 1
)

start "" "%EXE_PATH%"
exit /b 0
