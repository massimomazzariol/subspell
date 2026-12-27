@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Python is missing. See "Run it from source" in README.md.
  pause
  exit /b 1
)
if not exist "target\release\ls-live.exe" (
  cargo build --locked --release -p ls-live || (pause & exit /b 1)
)
start "" ".venv\Scripts\pythonw.exe" -B -X utf8 "desktop\main.py"
