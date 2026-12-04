@echo off
REM Double-click to open the app window, or pass CLI args: ps4fpkg.bat limbo --copy
cd /d "%~dp0"
if "%~1"=="" (
    where pythonw >nul 2>nul && (start "" pythonw ps4fpkg.py gui & exit /b)
    where pyw >nul 2>nul && (start "" pyw -3 ps4fpkg.py gui & exit /b)
    python ps4fpkg.py gui
) else (
    python ps4fpkg.py %*
)
