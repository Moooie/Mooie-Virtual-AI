@echo off
title Mooie Desktop Pet (Tauri v2)
setlocal enabledelayedexpansion

cd /d "%~dp0"
set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "!PYTHON_EXE!" (
    set "PYTHON_EXE=python"
)

call "!PYTHON_EXE!" desktop_pet\desktop_pet.py --tauri
pause
