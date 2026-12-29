<#
.SYNOPSIS
  Agenda a triagem diaria do WhatsApp as 17:00 (CentralGrafica_TriagemWhatsApp).
  NAO executa a varredura agora; so cria a tarefa. StartWhenAvailable = catch-up
  (roda ao religar se o PC estava desligado as 17:00).
.NOTES
  Executar apos aprovar o smoke dos testes. Remover: scripts\DESINSTALAR_TRIAGEM.bat
#>
$ErrorActionPreference = "Stop"
$Base = Split-Path -Parent $PSScriptRoot
Set-Location $Base
$py = Join-Path $Base ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Ambiente virtual nao encontrado. Rode scripts\INSTALAR.bat primeiro." }
$acao = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c cd /d `"$Base`" && `"$py`" manage.py escanear_whatsapp"
$gatilho = New-ScheduledTaskTrigger -Daily -At 17:00
$config = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName "CentralGrafica_TriagemWhatsApp" -Action $acao -Trigger $gatilho `
    -Settings $config -Description "Triagem MEGACOPIAS: ingere Downloads/WhatsApp p/ INTAKE_DIR (17h)" -Force | Out-Null
Write-Host "Tarefa CentralGrafica_TriagemWhatsApp criada (diaria 17:00, com catch-up)." -ForegroundColor Green
Write-Host "Verificar: schtasks /Query /TN CentralGrafica_TriagemWhatsApp"
