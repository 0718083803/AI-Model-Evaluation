@echo off
REM Nexora Eval Lab - Windows launcher.
REM First run creates backend\.venv and installs dependencies (needs internet once).
REM The app is served only on this computer at http://127.0.0.1:8765 . Close this window or press Ctrl+C to stop.
setlocal
cd /d "%~dp0backend"

set "PY="
where py >nul 2>nul
if %errorlevel%==0 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if %errorlevel%==0 set "PY=python"
)
if not defined PY goto :nopython

if not exist ".venv\Scripts\python.exe" (
  %PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
  if errorlevel 1 goto :oldpython
  echo Creating Python environment in backend\.venv ...
  %PY% -m venv .venv
  if errorlevel 1 goto :venvfail
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 goto :pipfail
)

".venv\Scripts\python.exe" -m nexora_eval %*
goto :eof

:nopython
echo Python was not found. Install Python 3.11 or newer from https://www.python.org/downloads/windows/
echo (tick "Add python.exe to PATH" during installation), then run start.bat again.
pause
goto :eof
:oldpython
echo Python 3.11 or newer is required. Please install a newer Python from python.org.
pause
goto :eof
:venvfail
echo Could not create the virtual environment in backend\.venv
pause
goto :eof
:pipfail
echo Installing dependencies failed. Check your internet connection, delete backend\.venv and run start.bat again.
pause
goto :eof
