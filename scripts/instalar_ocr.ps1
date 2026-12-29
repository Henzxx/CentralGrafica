<#
.SYNOPSIS
  Instala Tesseract OCR (pt-BR) e aponta TESSERACT_BIN no .env deste PC.
  Idempotente: se o OCR e o idioma por ja existirem, so confere o .env.
#>
$ErrorActionPreference = "Stop"
$Base = Split-Path -Parent $PSScriptRoot
Set-Location $Base

winget install --id UB-Mannheim.TesseractOCR -e --accept-package-agreements --accept-source-agreements --disable-interactivity | Out-Null
$candidatos = @(
  "C:\Program Files\Tesseract-OCR\tesseract.exe",
  (Join-Path $env:LOCALAPPDATA "Programs\Tesseract-OCR\tesseract.exe")
)
$tess = $candidatos | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $tess) { throw "Tesseract nao encontrado apos a instalacao." }
Write-Host "Tesseract: $tess"

$tessdata = Join-Path (Split-Path $tess -Parent) "tessdata"
$por = Join-Path $tessdata "por.traineddata"
if (-not (Test-Path $por)) {
  Write-Host "Baixando idioma portugues (por.traineddata) ..."
  Invoke-WebRequest -UseBasicParsing "https://github.com/tesseract-ocr/tessdata/raw/main/por.traineddata" -OutFile $por
}
& $tess --list-langs

$envPath = Join-Path $Base ".env"
if (-not (Test-Path $envPath)) { throw "Arquivo .env nao encontrado. Rode scripts\instalar.ps1 antes." }
$conteudo = Get-Content $envPath -Raw
if ($conteudo -notmatch "(?m)^TESSERACT_BIN=") {
  Add-Content $envPath "`nTESSERACT_BIN=$tess" -Encoding UTF8
  Write-Host "TESSERACT_BIN gravado no .env"
} else {
  Write-Host "TESSERACT_BIN ja presente no .env - mantido."
}
Write-Host "OCR pronto. Reinicie o servidor para valer."
