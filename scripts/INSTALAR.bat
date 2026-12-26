@echo off
REM Instalacao completa em maquina nova (duplo clique ou via OpenCode).
cd /d "%~dp0.."
powershell -ExecutionPolicy Bypass -File "%~dp0instalar.ps1" %*
if %ERRORLEVEL% neq 0 (
  echo.
  echo Falha na instalacao. Veja a mensagem acima.
  pause
  exit /b %ERRORLEVEL%
)
echo.
echo Instalacao concluida. Veja docs\INSTALACAO_EMPRESA.md para os proximos passos.
pause
