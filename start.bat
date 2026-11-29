@echo off
cd /d "%~dp0"
set "PORT=8003"
py -m pip install -r requirements.txt
if errorlevel 1 goto end
start "" "http://127.0.0.1:8003/index.html"
py backend/server.py
:end
pause
