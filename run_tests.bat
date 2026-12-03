@echo off
REM Satu perintah untuk seluruh suite tes Mooie (Python unittest + JS motion parity).
cd /d "%~dp0"
set "PYTHON_EXE=%~dp0.venv\Scripts\python.exe"
if not exist "%PYTHON_EXE%" set "PYTHON_EXE=python"

"%PYTHON_EXE%" -m unittest discover -s tests -t . -p "test_*.py" %*
if errorlevel 1 exit /b 1

node tests\test_motion_system.js
exit /b %errorlevel%
