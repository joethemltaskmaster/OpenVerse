# OpenVerse four-configuration VAD benchmark launcher.
# Keep this file and benchmark_openverse_vad_runner.py in the OpenVerse project root.

$ErrorActionPreference = "Stop"

$projectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = Join-Path $projectRoot ".venv\Scripts\python.exe"
$benchmark = Join-Path $projectRoot "benchmark_openverse_vad_runner.py"
$audioPath = Join-Path $projectRoot "sermon.mp3"

if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw "Project Python executable not found: $python"
}
if (-not (Test-Path -LiteralPath $benchmark -PathType Leaf)) {
    throw "Benchmark Python file not found: $benchmark"
}
if (-not (Test-Path -LiteralPath $audioPath -PathType Leaf)) {
    throw "Benchmark audio file not found: $audioPath"
}

Write-Host "OpenVerse VAD benchmark"
Write-Host "Project: $projectRoot"
Write-Host "Python:  $python"
Write-Host "Audio:   $audioPath"

& $python $benchmark --audio $audioPath
$exitCode = $LASTEXITCODE

if ($exitCode -ne 0) {
    throw "VAD benchmark failed with Python exit code $exitCode."
}
