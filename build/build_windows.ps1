$ErrorActionPreference = "Stop"

# Build FastBackup into a Windows executable (PyInstaller)
# Run from repo root:
#   powershell -ExecutionPolicy Bypass -File build\build_windows.ps1

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

$py = "python"
$pyiCmd = Get-Command pyinstaller -ErrorAction SilentlyContinue
$pyi = if ($pyiCmd) { $pyiCmd.Source } else { "$env:APPDATA\Python\Python314\Scripts\pyinstaller.exe" }

Write-Host "Building FastBackup..." -ForegroundColor Cyan

# Build using the spec so icon/assets are included consistently.
if (Test-Path $pyi) {
  & $pyi --noconfirm --clean "$root\build\FastBackup.spec"
} else {
  & $py -m PyInstaller --noconfirm --clean "$root\build\FastBackup.spec"
}

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller build failed with exit code $LASTEXITCODE"
}

Write-Host ""
Write-Host "Build complete." -ForegroundColor Green
Write-Host "App:       $root\dist\FastBackup\FastBackup.exe"
Write-Host "Installer: compile build\installer.iss with Inno Setup (optional)"