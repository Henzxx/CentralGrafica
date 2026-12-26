<#
.SYNOPSIS
  Cria o usuario do app (central_app, senha gerada) e o banco central_grafica no
  PostgreSQL local, atualiza o .env (DB_ENGINE=postgres) e roda migrate.
  A senha do superusuario e pedida de forma segura (nao vai para o git nem para historico).
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File scripts\criar_banco_postgres.ps1
  powershell -ExecutionPolicy Bypass -File scripts\criar_banco_postgres.ps1 -Simular
.NOTES
  Pre-requisito: PostgreSQL 17 instalado e servico rodando
  (winget install --id PostgreSQL.PostgreSQL.17 -e --accept-package-agreements --accept-source-agreements).
  -Simular apenas imprime as acoes, sem executar nada.
#>
param(
    [string]$SenhaPostgres,
    [switch]$Simular
)
$ErrorActionPreference = "Stop"
$Base = Split-Path -Parent $PSScriptRoot
Set-Location $Base

$psql = "C:\Program Files\PostgreSQL\17\bin\psql.exe"
if (-not (Test-Path $psql)) { throw "psql nao encontrado em $psql. Instale o PostgreSQL 17 primeiro." }
$svc = Get-Service postgresql-x64-17 -ErrorAction SilentlyContinue
if ($svc -and $svc.Status -ne "Running") { throw "Servico postgresql-x64-17 nao esta Running. Inicie com: Start-Service postgresql-x64-17 (como Admin)." }

if (-not $SenhaPostgres -and -not $Simular) {
  $segura = Read-Host "Senha do superusuario postgres" -AsSecureString
  $SenhaPostgres = [System.Net.NetworkCredential]::new("", $segura).Password
}
$senhaApp = "Cg-" + [guid]::NewGuid().ToString("N").Substring(0, 20)

$sql = @"
DROP DATABASE IF EXISTS central_grafica;
DROP ROLE IF EXISTS central_app;
CREATE ROLE central_app LOGIN PASSWORD '$senhaApp' CREATEDB;
CREATE DATABASE central_grafica OWNER central_app;
"@

if ($Simular) {
  Write-Host "[SIMULAR] psql -h 127.0.0.1 -U postgres executaria:"
  Write-Host ($sql -replace "PASSWORD '[^']+'", "PASSWORD '********'")
  Write-Host "[SIMULAR] .env seria atualizado: DB_ENGINE=postgres DB_USER=central_app DB_NAME=central_grafica (senha gravada so no .env)"
  Write-Host "[SIMULAR] migrate seria executado. Nada foi alterado."
  return
}

$env:PGPASSWORD = $SenhaPostgres
& $psql -h 127.0.0.1 -U postgres -v ON_ERROR_STOP=1 -c $sql
if ($LASTEXITCODE -ne 0) { throw "Falha ao criar banco/usuario (senha do postgres incorreta?)." }
Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue

# Atualiza .env (cria a partir do exemplo se nao existir)
$envPath = Join-Path $Base ".env"
if (-not (Test-Path $envPath)) { Copy-Item (Join-Path $Base ".env.example") $envPath }
$mapa = @{ DB_ENGINE = "postgres"; DB_USER = "central_app"; DB_PASSWORD = $senhaApp; DB_NAME = "central_grafica"; DB_HOST = "127.0.0.1"; DB_PORT = "5432" }
$linhas = Get-Content $envPath | ForEach-Object {
  if ($_ -match "^([A-Z_]+)=" -and $mapa.ContainsKey($Matches[1])) { "$($Matches[1])=$($mapa[$Matches[1]])" } else { $_ }
}
$linhas | Set-Content $envPath -Encoding UTF8
Write-Host "Banco central_grafica criado; .env atualizado (senha do app apenas no .env)." -ForegroundColor Green

$venvPy = Join-Path $Base ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) { throw "Rode antes: scripts\INSTALAR.bat (cria .venv e dependencias)." }
& $venvPy -m pip install -q "psycopg[binary]>=3.2"
& $venvPy manage.py migrate --noinput
Write-Host "Migrate no PostgreSQL concluido." -ForegroundColor Green
