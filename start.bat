@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" call install.bat || exit /b 1
set "PYTHONPATH=%CD%\src"
".venv\Scripts\python.exe" -m hh_hunter %*
if errorlevel 1 pause
