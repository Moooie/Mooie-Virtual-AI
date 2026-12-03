@echo off
setlocal
cd /d "%~dp0"

set "EXE_PATH=%~dp0Mooie AI.exe"
if not exist "%EXE_PATH%" (
    set "EXE_PATH=%~dp0control_center\src-tauri\target\release\mooie-control-center.exe"
)
if not exist "%EXE_PATH%" (
    echo [ERROR] Binary Mooie AI belum ditemukan:
    echo   %~dp0Mooie AI.exe
    echo   %~dp0control_center\src-tauri\target\release\mooie-control-center.exe
    echo.
    echo Jalankan terlebih dahulu: control_center\build_control_center.bat
    pause
    exit /b 1
)

start "" "%EXE_PATH%"
exit /b 0
