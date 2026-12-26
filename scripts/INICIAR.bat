@echo off
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  echo Ambiente virtual nao encontrado. Rode: py -3.12 -m venv .venv ^&^& .venv\Scripts\pip install -r requirements.txt
  pause & exit /b 1
)
if not exist ".env" copy ".env.example" ".env" >nul
call ".venv\Scripts\activate.bat"
python manage.py migrate --noinput
echo Servidor local (somente LAN): http://127.0.0.1:8000  -  Ctrl+C para parar
python manage.py runserver 0.0.0.0:8000
pause
