# build.ps1 — produce a Windows build of OpenVerse
$ErrorActionPreference = "Stop"

Write-Host "==> Cleaning previous build artefacts"
Remove-Item -Recurse -Force build, dist -ErrorAction SilentlyContinue

Write-Host "==> Running PyInstaller with Qt Quick plugins collected"
python -m PyInstaller `
    --clean `
    --noconfirm `
    --collect-qt-plugins qtquick `
    --collect-qt-plugins imageformats `
    --hidden-import PySide6.QtQuick `
    --hidden-import PySide6.QtQml `
    --hidden-import presentation.qml_adapter `
    --hidden-import presentation.qml_audience `
    --hidden-import presentation.qml_preview_window `
    --add-data "presentation/qml;presentation/qml" `
    --name OpenVerse `
    build.spec

Write-Host "==> Build complete: .\dist\OpenVerse\OpenVerse.exe"