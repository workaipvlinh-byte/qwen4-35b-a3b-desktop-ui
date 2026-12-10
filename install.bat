@echo off
REM One-time setup: creates a Python virtual environment and installs the dependencies.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 -m venv .venv) || (python -m venv .venv)
if not exist ".venv\Scripts\python.exe" (
  echo Python 3.10+ was not found. Install it from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if not exist "config.json" copy "config.example.json" "config.json" >nul
echo.
echo Done. Edit config.json (llama_dir, model), then double-click run.bat
pause
