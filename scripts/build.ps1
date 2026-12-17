// Build pipeline for HexVox:
//   1. icon            2. pyinstaller (onedir)  3. stage installer payload with models
// Run from repo root:  powershell -ExecutionPolicy Bypass -File scripts\build.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"

Write-Host "[1/3] icon" -ForegroundColor Cyan
& $py "scripts\make_icon.py"

Write-Host "[2/3] pyinstaller" -ForegroundColor Cyan
& $py -m PyInstaller --noconfirm --clean --name HexVox --windowed --noconsole `
    --icon "resources\icon.ico" `
    --paths "app" `
    --collect-binaries "sherpa_onnx" `
    --collect-binaries "sounddevice" `
    --hidden-import "pystray._win32" `
    --hidden-import "winotify" `
    --hidden-import "winpos" `
    --hidden-import "settings_ui" `
    "app\main.py"
if ($LASTEXITCODE -ne 0) { throw "pyinstaller failed" }

Write-Host "[3/3] staging installer payload" -ForegroundColor Cyan
$payload = Join-Path $root "installer\payload"
if (Test-Path $payload) { Remove-Item $payload -Recurse -Force }
New-Item -ItemType Directory -Force -Path "$payload\app" | Out-Null
Copy-Item "dist\HexVox\*" "$payload\app" -Recurse -Force

# ship already-downloaded GigaAM models inside the installer (offline-friendly)
$models = Join-Path $env:APPDATA "hexvox\models"
foreach ($m in @("gigaam-multilingual", "gigaam-v3-ru")) {
    $src = Join-Path $models $m
    New-Item -ItemType Directory -Force -Path "$payload\models\$m" | Out-Null
    if (Test-Path $src) {
        Copy-Item "$src\*" "$payload\models\$m" -Force
        Write-Host "  bundled model: $m" -ForegroundColor Green
    } else {
        Write-Host "  model $m not downloaded yet - installer will fetch it on first run" -ForegroundColor Yellow
    }
}

Write-Host "payload ready. Compile with Inno Setup:" -ForegroundColor Cyan
Write-Host '  & "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\hexvox.iss'
