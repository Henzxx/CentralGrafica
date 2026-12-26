@echo off
cd /d "%~dp0.."
call ".venv\Scripts\activate.bat"
python manage.py backup_local
echo Copia o ZIP de backups\ para um segundo local (ex.: pasta no Google Drive da empresa, criptografada).
pause
