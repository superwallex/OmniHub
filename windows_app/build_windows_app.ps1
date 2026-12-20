# OmniHub Windows Standalone Build Script (PowerShell)
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Definition
$ProjectRoot = (Resolve-Path (Join-Path $ScriptDir "..")).Path
Set-Location $ProjectRoot

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  OmniHub Windows Standalone Build Script (PyInstaller)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python (3.11 / 3.12 recommended) not found. Install Python and check Add to PATH."
}

$VenvDir = Join-Path $ProjectRoot ".venv_win"
$VenvPy  = Join-Path $VenvDir "Scripts\python.exe"
$VenvPyi = Join-Path $VenvDir "Scripts\pyinstaller.exe"

if (-not (Test-Path $VenvPy)) {
    Write-Host "[1/4] Creating isolated build environment .venv_win ..." -ForegroundColor Yellow
    python -m venv $VenvDir
}

Write-Host "[2/4] Installing desktop and Colab bridge dependencies ..." -ForegroundColor Yellow
& $VenvPy -m pip install --upgrade pip -q
& $VenvPy -m pip install -r (Join-Path $ProjectRoot "windows_app\requirements-windows.txt")

Write-Host "[3/4] Generating multi-size AppIcon.ico ..." -ForegroundColor Yellow
& $VenvPy (Join-Path $ProjectRoot "windows_app\generate_icon.py")

Write-Host "[4/4] Building standalone OmniHub.exe with PyInstaller ..." -ForegroundColor Yellow
& $VenvPyi --noconfirm --clean `
    --distpath (Join-Path $ProjectRoot "dist") `
    --workpath (Join-Path $ProjectRoot "build\pyinstaller") `
    (Join-Path $ProjectRoot "windows_app\OmniHub.spec")

$ZipPath = Join-Path $ProjectRoot "OmniHub-Windows-x64.zip"
if (Test-Path $ZipPath) { Remove-Item -Force $ZipPath }

Write-Host "Packaging portable archive OmniHub-Windows-x64.zip ..." -ForegroundColor Yellow
Compress-Archive -Path (Join-Path $ProjectRoot "dist\OmniHub") -DestinationPath $ZipPath -Force

Write-Host ""
Write-Host "[DONE] Windows client build succeeded!" -ForegroundColor Green
Write-Host "  - Executable: $ProjectRoot\dist\OmniHub\OmniHub.exe"
Write-Host "  - Portable archive: $ZipPath"
