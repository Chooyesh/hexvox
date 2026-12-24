# Build pipeline for HexVox:
#   1. icon  2. pyinstaller (onedir)  3. stage installer payload  4. optional code signing
# Run from repo root:  powershell -ExecutionPolicy Bypass -File scripts\build.ps1
# Sign with a TRUSTED code-signing cert (corporate CA or purchased OV/EV):
#   ... -PfxPath cert.pfx -PfxPass <secret>
#   ... -Thumbprint A1B2C3...
# NOTE: a self-signed cert will NOT bypass a centrally managed Kaspersky policy.
param(
    [string]$PfxPath = "",
    [string]$PfxPass = "",
    [string]$Thumbprint = "",
    [string]$TimestampUrl = "http://timestamp.digicert.com"
)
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
    --collect-binaries "onnxruntime" `
    --collect-data "onnxruntime" `
    --collect-binaries "tokenizers" `
    --hidden-import "pystray._win32" `
    --hidden-import "winotify" `
    --hidden-import "winpos" `
    --hidden-import "settings_ui" `
    --hidden-import "punct" `
    "app\main.py"
if ($LASTEXITCODE -ne 0) { throw "pyinstaller failed" }

Write-Host "[3/3] staging installer payload" -ForegroundColor Cyan
$payload = Join-Path $root "installer\payload"
if (Test-Path $payload) { Remove-Item $payload -Recurse -Force }
New-Item -ItemType Directory -Force -Path "$payload\app" | Out-Null
Copy-Item "dist\HexVox\*" "$payload\app" -Recurse -Force

# ship already-downloaded models inside the installer (offline-friendly):
# ASR (GigaAM) + punctuation (punct-mmbert-*). Punct models keep an onnx/ subdir -> recurse.
$models = Join-Path $env:APPDATA "hexvox\models"
foreach ($m in @("gigaam-multilingual", "gigaam-v3-ru", "punct-mmbert-small", "punct-mmbert-base")) {
    $src = Join-Path $models $m
    New-Item -ItemType Directory -Force -Path "$payload\models\$m" | Out-Null
    if (Test-Path $src) {
        Copy-Item "$src\*" "$payload\models\$m" -Recurse -Force
        Write-Host "  bundled model: $m" -ForegroundColor Green
    } else {
        Write-Host "  model $m not downloaded yet - app will fetch it on demand" -ForegroundColor Yellow
    }
}

# [4/4] optional code signing (only runs when a cert is supplied)
if ($PfxPath -or $Thumbprint) {
    Write-Host "[4/4] signing" -ForegroundColor Cyan
    $st = Get-ChildItem "C:\Program Files (x86)\Windows Kits\10\bin\**\x64\signtool.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $st) { throw "signtool.exe not found - install the Windows SDK" }
    $signtool = $st.FullName
    if ($PfxPath) { $sel = @("/f", $PfxPath); if ($PfxPass) { $sel += @("/p", $PfxPass) } }
    else          { $sel = @("/sha1", $Thumbprint) }
    $targets = @("$payload\app\HexVox.exe")
    foreach ($t in $targets) {
        if (-not (Test-Path $t)) { Write-Host "  skip (missing): $t" -ForegroundColor Yellow; continue }
        & $signtool sign /fd SHA256 /tr $TimestampUrl /td SHA256 @sel $t
        if ($LASTEXITCODE -ne 0) { throw "signing failed: $t" }
        & $signtool verify /pa $t
        Write-Host "  signed: $t" -ForegroundColor Green
    }
    Write-Host "  (sign the installer too after ISCC: signtool sign ... installer\output\HexVox-Setup-*.exe)" -ForegroundColor Yellow
} else {
    Write-Host "[4/4] signing skipped (pass -PfxPath or -Thumbprint to enable)" -ForegroundColor Yellow
}

Write-Host "payload ready. Compile with Inno Setup:" -ForegroundColor Cyan
Write-Host '  & "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer\hexvox.iss'
