$ErrorActionPreference = "Stop"
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$VirtualRoot = Join-Path $ProjectRoot ".venv"
$VirtualPython = Join-Path $VirtualRoot "Scripts\python.exe"

if (-not (Test-Path -LiteralPath $VirtualPython)) {
    Write-Host "Criando ambiente virtual do James..."
    New-Item -ItemType Directory -Path $VirtualRoot -Force | Out-Null
    py -3.13 -m venv $VirtualRoot
}

& $VirtualPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $VirtualPython -m pip install -r (Join-Path $ProjectRoot "requirements-dev.txt")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
& $VirtualPython -m pip install -e $ProjectRoot
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$env:PYTHONPATH = Join-Path $ProjectRoot "src"
& $VirtualPython -m james_partner.face_models (Join-Path $ProjectRoot ".james_data")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $VirtualPython -m james_partner.local_resources (Join-Path $ProjectRoot ".james_data")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

& $VirtualPython -m james_partner.knowledge_sources (Join-Path $ProjectRoot ".james_data")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

Write-Host ""
Write-Host "James instalado."
Write-Host "Modo local gratuito e documentação técnica prontos."
Write-Host "No Prompt de Comando: start_james.bat"
Write-Host "No PowerShell: .\start_james.ps1"
