@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto install
where py >nul 2>nul
if errorlevel 1 (python -m venv .venv) else (py -3 -m venv .venv)
:install
set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip install -r requirements.txt || goto failed
"%PY%" manage.py migrate || goto failed
start "" /b cmd /c "timeout /t 3 /nobreak >nul & start http://127.0.0.1:8000/signup/"
"%PY%" manage.py runserver 127.0.0.1:8000
:failed
pause
