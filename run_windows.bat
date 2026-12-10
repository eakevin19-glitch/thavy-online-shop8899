@echo off
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv
)
call .venv\Scripts\activate
py -m pip install --upgrade pip
py -m pip install -r requirements.txt
if not exist .env copy .env.example .env
echo.
echo Thavy setup is ready. Edit .env before accepting real payments.
echo Open http://127.0.0.1:5000
py app.py
pause
