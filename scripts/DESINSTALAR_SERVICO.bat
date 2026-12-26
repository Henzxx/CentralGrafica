@echo off
REM Remove o servico Windows (NSSM) e a regra de firewall. Executar como Administrador.
cd /d "%~dp0.."
set NSSM=%CD%\scripts\tools\nssm.exe
"%NSSM%" stop CentralGraficaLocal >nul 2>&1
"%NSSM%" remove CentralGraficaLocal confirm
netsh advfirewall firewall delete rule name="CentralGrafica LAN 8000"
echo Servico e regra removidos. O banco PostgreSQL e os arquivos NAO foram alterados.
pause
