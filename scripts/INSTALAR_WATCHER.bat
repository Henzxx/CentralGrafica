@echo off
REM Tarefa agendada de varredura da pasta de entrada (substitui o watcher.ps1 do Organizador).
REM Registra FileAssets no Django com dedup SHA-256 + janela de estabilidade. Nunca move/imprime.
cd /d "%~dp0.."
set PY=%CD%\.venv\Scripts\python.exe
if not exist "%PY%" (
  echo Ambiente virtual nao encontrado. Rode scripts\INSTALAR.bat primeiro.
  pause & exit /b 1
)
schtasks /Create /TN "CentralGrafica_EscanearEntrada" /SC MINUTE /MO 15 /TR "cmd /c cd /d %CD% && \"%PY%\" manage.py escanear_entrada --estavel-min 30" /F
echo.
echo Tarefa criada (a cada 15 min). Ver status: scripts\tools\nssm.exe nao se aplica aqui.
echo Verificar: Arquivos ^> Monitor nesta Central, ou schtasks /Query /TN CentralGrafica_EscanearEntrada
pause
