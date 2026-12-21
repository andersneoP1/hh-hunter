@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || py -3.11 -m venv .venv || goto fail
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto fail
echo Installation complete. Run start.bat
exit /b 0
:fail
echo Install Python 3.12 x64 with the py launcher, check network and retry.
pause
exit /b 1
