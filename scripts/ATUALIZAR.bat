@echo off
cd /d "%~dp0.."
echo Revise requirements.txt e faca backup antes de atualizar pacotes ou banco.
call ".venv\Scripts\activate.bat"
python -m pip list --outdated
pause
