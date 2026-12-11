@echo off
REM Runs the backend test suite inside backend\.venv (run start.bat once first).
cd /d "%~dp0backend"
".venv\Scripts\python.exe" -m pip install -q pytest
".venv\Scripts\python.exe" -m pytest tests -q
pause
