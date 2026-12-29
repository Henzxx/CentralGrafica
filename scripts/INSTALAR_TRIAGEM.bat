@echo off
REM Agenda a triagem diaria (17h) da pasta de downloads do WhatsApp. Nao roda a varredura agora.
cd /d "%~dp0.."
powershell -ExecutionPolicy Bypass -File "%~dp0instalar_triagem.ps1" %*
if %ERRORLEVEL% neq 0 ( echo Falha. pause & exit /b %ERRORLEVEL% )
pause
