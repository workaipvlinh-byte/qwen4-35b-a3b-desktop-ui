@echo off
REM Starts the app without a console window. Add --debug to open DevTools.
cd /d "%~dp0"
start "" ".venv\Scripts\pythonw.exe" app.py %*
