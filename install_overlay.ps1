param(
    [Parameter(Mandatory = $true)]
    [string]$ProjectRoot,

    [switch]$Apply
)

$ErrorActionPreference = 'Stop'
$SourceRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$ResolvedProjectRoot = (Resolve-Path -LiteralPath $ProjectRoot).Path
$BackupName = '_openverse_layout_fix_backup_' + (Get-Date -Format 'yyyyMMdd_HHmmss')
$BackupRoot = Join-Path $ResolvedProjectRoot $BackupName

# Only copy code, packages and tests. Keep README and this installer at the
# extracted overlay root, and never copy Python/cache artifacts.
$Files = Get-ChildItem -LiteralPath $SourceRoot -Recurse -File | Where-Object {
    $relative = $_.FullName.Substring($SourceRoot.Length).TrimStart([char[]]@([char]'\', [char]'/'))
    $relative -notmatch '(^|[\\/])(__pycache__|\.pytest_cache)([\\/]|$)' -and
    $relative -notmatch '\.pyc$' -and
    $relative -notin @('README.md', 'install_overlay.ps1', 'content/store.py.README')
}

if (-not $Files) {
    throw "No overlay files found in $SourceRoot"
}

Write-Host "OpenVerse overlay source: $SourceRoot" -ForegroundColor Cyan
Write-Host "Target project:          $ResolvedProjectRoot" -ForegroundColor Cyan
Write-Host "Files to copy:            $($Files.Count)" -ForegroundColor Cyan
Write-Host ''

$Existing = @()
foreach ($file in $Files) {
    $relative = $file.FullName.Substring($SourceRoot.Length).TrimStart([char[]]@([char]'\', [char]'/'))
    $destination = Join-Path $ResolvedProjectRoot $relative
    if (Test-Path -LiteralPath $destination -PathType Leaf) {
        $Existing += $relative
    }
    Write-Host ("  {0}{1}" -f $relative, $(if (Test-Path -LiteralPath $destination) { '  [will replace]' } else { '  [new]' }))
}

if (-not $Apply) {
    Write-Host ''
    Write-Host 'DRY RUN ONLY: no files were copied or changed.' -ForegroundColor Yellow
    Write-Host 'Review the list, then run again with -Apply to install.' -ForegroundColor Yellow
    exit 0
}

if ($Existing.Count -gt 0) {
    New-Item -ItemType Directory -Path $BackupRoot -Force | Out-Null
    foreach ($relative in $Existing) {
        $current = Join-Path $ResolvedProjectRoot $relative
        $backup = Join-Path $BackupRoot $relative
        $backupParent = Split-Path -Parent $backup
        New-Item -ItemType Directory -Path $backupParent -Force | Out-Null
        Copy-Item -LiteralPath $current -Destination $backup -Force
    }
}

foreach ($file in $Files) {
    $relative = $file.FullName.Substring($SourceRoot.Length).TrimStart([char[]]@([char]'\', [char]'/'))
    $destination = Join-Path $ResolvedProjectRoot $relative
    $destinationParent = Split-Path -Parent $destination
    New-Item -ItemType Directory -Path $destinationParent -Force | Out-Null
    Copy-Item -LiteralPath $file.FullName -Destination $destination -Force
}

Write-Host ''
Write-Host 'Overlay copied successfully.' -ForegroundColor Green
if ($Existing.Count -gt 0) {
    Write-Host "Backup of replaced files: $BackupRoot" -ForegroundColor Green
} else {
    Write-Host 'No existing files needed backup.' -ForegroundColor Green
}
Write-Host 'Next: run python -m compileall -q . and pytest -q from the project root.' -ForegroundColor Cyan
