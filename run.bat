@echo off
REM Double-click to start. The first time, it installs a private copy of Python and the packages.
REM Add --debug to open DevTools.
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
  start "" ".venv\Scripts\pythonw.exe" app.py %*
  exit /b 0
)
if not exist "runtime\ready" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "installer\bootstrap.ps1"
  if errorlevel 1 (
    pause
    exit /b 1
  )
)
start "" "runtime\python\pythonw.exe" app.py %*
