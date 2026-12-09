# Build the Windows app: dist\ShaadiLens\ShaadiLens.exe, plus ShaadiLens-Setup.exe when Inno Setup 6 is installed.
# Run from the project folder:  powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

py -3.11 -m pip install -q -r requirements.txt -r requirements-build.txt
if (-not (Test-Path "models\face_recognition_sface_2021dec.onnx")) { py -3.11 scripts\download_models.py }

py -3.11 -m PyInstaller --noconfirm --clean --onedir --name ShaadiLens `
  --add-data "static;static" `
  --add-data "models;models" `
  --add-data "sample_photos;sample_photos" `
  --icon scripts\shaadilens.ico `
  --windowed `
  --collect-all webview `
  --collect-all cv2 `
  --collect-submodules uvicorn `
  --hidden-import pillow_heif `
  --exclude-module matplotlib `
  --exclude-module tkinter `
  scripts\launcher.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
  & $iscc scripts\installer.iss
  if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }
  Write-Host "Installer: dist\ShaadiLens-Setup.exe"
} else {
  Write-Host "Inno Setup 6 not found, so no Setup.exe."
}
Compress-Archive -Force -Path dist\ShaadiLens -DestinationPath dist\ShaadiLens-windows.zip
Write-Host "Portable build: dist\ShaadiLens-windows.zip"
