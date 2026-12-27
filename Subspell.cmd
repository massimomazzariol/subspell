@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Python is missing. See "Run it from source" in README.md.
  pause
  exit /b 1
)
if not defined CARGO_TARGET_DIR set "CARGO_TARGET_DIR=%~dp0target"
if not exist "%CARGO_TARGET_DIR%\release\ls-live.exe" (
  cargo build --locked --release -p ls-live || (pause & exit /b 1)
)
start "" ".venv\Scripts\pythonw.exe" -B -X utf8 "desktop\main.py"
