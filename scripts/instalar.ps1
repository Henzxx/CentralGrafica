<#
.SYNOPSIS
  Instalacao reproduzivel do projeto em um Windows limpo (computador da empresa).
  Cria .venv, instala requirements.txt, gera .env com o IPv4 da LAN detectado,
  roda migrate + collectstatic. Idempotente: rodar de novo nao quebra nada.
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1
  powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1 -ComSeed
.NOTES
  Pre-requisitos: Python 3.12 (py -3.12) no PATH. PostgreSQL e opcional aqui
  (padrao SQLite para validacao rapida; use criar_banco_postgres.ps1 p/ Postgres).
#>
param(
    [switch]$ComSeed
)
$ErrorActionPreference = "Stop"
$Base = Split-Path -Parent $PSScriptRoot
Set-Location $Base
Write-Host "== CentralGrafica - instalacao ==" -ForegroundColor Cyan

# 1) Python 3.12 (caminho padrao do instalador -> py launcher -> python no PATH)
$py = $null; $pyArgs = @()
$candidato = Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe"
if (Test-Path $candidato) {
  $py = $candidato
} else {
  try { & py -3.12 --version *> $null; if ($LASTEXITCODE -eq 0) { $py = "py"; $pyArgs = @("-3.12") } } catch {}
}
if (-not $py) {
  $cmdPy = Get-Command python -ErrorAction SilentlyContinue
  if ($cmdPy -and $cmdPy.Source -notlike "*WindowsApps*") { $py = $cmdPy.Source }
}
if (-not $py) {
  throw "Python nao encontrado. Instale com: winget install --id Python.Python.3.12 -e --accept-package-agreements --accept-source-agreements"
}
Write-Host "Python: $py $pyArgs"

# 2) Ambiente virtual + dependencias
$venvPy = Join-Path $Base ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) {
  Write-Host "Criando .venv ..."
  & $py @pyArgs -m venv .venv
}
& $venvPy -m pip install --upgrade pip | Out-Null
Write-Host "Instalando requirements.txt ..."
& $venvPy -m pip install -r (Join-Path $Base "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install falhou." }

# 3) .env a partir do exemplo, com o IPv4 da LAN detectado
$envPath = Join-Path $Base ".env"
if (-not (Test-Path $envPath)) {
  $ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
         Where-Object { $_.IPAddress -like "192.168.*" -and $_.IPAddress -ne "192.168.1.1" } |
         Select-Object -First 1).IPAddress
  if (-not $ip) { $ip = "192.168.0.100" }
  $conteudo = Get-Content (Join-Path $Base ".env.example") -Raw
  $conteudo = $conteudo -replace "192\.168\.0\.100", $ip
  Set-Content -Path $envPath -Value $conteudo -Encoding UTF8
  Write-Host ".env criado com IP da LAN: $ip (ajuste ALLOWED_HOSTS/CSRF se o IP mudar)"
} else {
  Write-Host ".env ja existe - mantido."
}

# 4) Banco + estaticos
Write-Host "Rodando migrate ..."
& $venvPy manage.py migrate --noinput
if ($LASTEXITCODE -ne 0) { throw "migrate falhou (Postgres configurado sem servidor? volte DB_ENGINE=sqlite no .env)." }
& $venvPy manage.py collectstatic --noinput | Select-Object -Last 1
if ($ComSeed) {
  Write-Host "Aplicando seed ficticio (-ComSeed) ..."
  & $venvPy manage.py seed_ficticio
}
& $venvPy manage.py check

Write-Host ""
Write-Host "Instalacao concluida." -ForegroundColor Green
Write-Host "Dev:      .\.venv\Scripts\python.exe manage.py runserver 0.0.0.0:8000"
Write-Host "Servico:  scripts\INSTALAR_SERVICO.bat (como Administrador) e http://IP-DESTE-PC:8000"
Write-Host "Postgres: scripts\criar_banco_postgres.ps1 (opcional, recomendado p/ uso real)"
