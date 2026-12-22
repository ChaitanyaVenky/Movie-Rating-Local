$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

py -3 packaging\make_icon.py
py -3 -m PyInstaller --noconfirm --clean --windowed --name CineVault `
    --icon packaging\cinevault.ico --add-data "web;web" `
    --hidden-import uvicorn.logging --hidden-import uvicorn.loops.auto --hidden-import uvicorn.protocols.http.auto `
    --collect-all webview `
    desktop.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "C:\Program Files (x86)\Inno Setup 6\ISCC.exe", "C:\Program Files\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($iscc) {
    & $iscc packaging\installer.iss
    Write-Host "Installer: dist\CineVault-Setup.exe"
} else {
    Write-Host "Inno Setup not found - portable build only: dist\CineVault\CineVault.exe"
}
