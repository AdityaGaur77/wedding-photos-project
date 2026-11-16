@echo off
cd /d "%~dp0"
echo Starting ShaadiLens on http://127.0.0.1:8471 ...
start "" cmd /c "timeout /t 2 >nul && start http://127.0.0.1:8471"
py -3.11 -m uvicorn app.main:app --host 127.0.0.1 --port 8471 || python -m uvicorn app.main:app --host 127.0.0.1 --port 8471
pause
