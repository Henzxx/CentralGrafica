@echo off
REM Servico Windows (NSSM) + firewall. Executar como Administrador, na maquina hospedeira.
cd /d "%~dp0.."
set PY=%CD%\.venv\Scripts\python.exe
set NSSM=%CD%\scripts\tools\nssm.exe
if not exist "%PY%" (
  echo Ambiente virtual nao encontrado em %CD%\.venv
  pause & exit /b 1
)
if not exist "%NSSM%" (
  echo NSSM nao encontrado em scripts\tools\nssm.exe - baixe de https://nssm.cc/release/nssm-2.24.zip e extraia win64\nssm.exe para essa pasta.
  pause & exit /b 1
)
"%NSSM%" stop CentralGraficaLocal >nul 2>&1
"%NSSM%" remove CentralGraficaLocal confirm >nul 2>&1
"%NSSM%" install CentralGraficaLocal "%PY%" "\"%CD%\scripts\servidor.py\""
"%NSSM%" set CentralGraficaLocal DisplayName "Central Grafica (Django local)"
"%NSSM%" set CentralGraficaLocal Description "Central Integrada de Gestao Comercial e Producao Grafica - uso interno LAN, porta 8000"
"%NSSM%" set CentralGraficaLocal AppDirectory "%CD%"
"%NSSM%" set CentralGraficaLocal AppStdout "%CD%\backups\servidor.log"
"%NSSM%" set CentralGraficaLocal AppStderr "%CD%\backups\servidor.log"
"%NSSM%" set CentralGraficaLocal AppRotateFiles 1
"%NSSM%" set CentralGraficaLocal Start SERVICE_AUTO_START
netsh advfirewall firewall add rule name="CentralGrafica LAN 8000" dir=in action=allow protocol=TCP localport=8000 remoteip=localsubnet profile=private enable=yes
"%NSSM%" start CentralGraficaLocal
echo.
echo Pronto. Acesse pela rede local: http://IP-DESTE-PC:8000
echo Logs: backups\servidor.log
pause
