@echo off
REM Convenience launcher: double-click for the window, or pass CLI args.
cd /d "%~dp0"
if "%~1"=="" (
    start "" pythonw ps4fpkg.py gui
) else (
    python ps4fpkg.py %*
)
