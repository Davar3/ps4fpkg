@echo off
REM Double-click to open FPKG Catalog.
cd /d "%~dp0"
where pythonw >nul 2>nul && (start "" pythonw ps4fpkg.py gui & exit /b)
where pyw >nul 2>nul && (start "" pyw -3 ps4fpkg.py gui & exit /b)
echo.
echo  FPKG Catalog needs Python 3.9 or newer.
echo  Get it from https://www.python.org/downloads/ (tick "Add python.exe to PATH"),
echo  or download the ready-made app from the project's Releases page.
echo.
pause
