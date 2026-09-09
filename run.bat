@echo off
cd /d "%~dp0"
echo Starting on http://127.0.0.1:8000 ...
start http://127.0.0.1:8000
py -3 main.py
pause
