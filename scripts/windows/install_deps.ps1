param()

$ErrorActionPreference = 'Stop'

# This script is deliberately read-only. Dependency installation is disabled;
# it only reports what is missing and where users can obtain it.
function Find-CppcryptfsCtl {
    $cmd = Get-Command cppcryptfsctl.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        (Join-Path $env:ProgramFiles 'cppcryptfs\cppcryptfsctl.exe'),
        (Join-Path ${env:ProgramFiles(x86)} 'cppcryptfs\cppcryptfsctl.exe'),
        (Join-Path $env:LOCALAPPDATA 'Programs\cppcryptfs\cppcryptfsctl.exe')
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -PathType Leaf)) { return $candidate }
    }
    return $null
}

function Test-DokanyPresent {
    $dll = Join-Path $env:SystemRoot 'System32\dokan2.dll'
    if (-not (Test-Path -LiteralPath $dll -PathType Leaf)) { return $false }
    $v = (Get-Item -LiteralPath $dll).VersionInfo
    return ($v.FileMajorPart -eq 2 -and $v.FileMinorPart -eq 3)
}

$missing = @()
if (-not (Get-Command pythonw.exe -ErrorAction SilentlyContinue) -and
    -not (Get-Command python.exe -ErrorAction SilentlyContinue) -and
    -not (Get-Command python -ErrorAction SilentlyContinue)) {
    $missing += [pscustomobject]@{ Name='Python'; Version='3.9+'; Url='https://www.python.org/downloads/windows/' }
}
$ctl = Find-CppcryptfsCtl
if (-not $ctl -or -not (Test-Path -LiteralPath (Join-Path (Split-Path $ctl -Parent) 'cppcryptfs.exe') -PathType Leaf)) {
    $missing += [pscustomobject]@{ Name='cppcryptfs and cppcryptfsctl'; Version='1.4.5.1'; Url='https://github.com/bailey27/cppcryptfs/releases/tag/v1.4.5.1' }
}
if (-not (Test-DokanyPresent)) {
    $missing += [pscustomobject]@{ Name='Dokany'; Version='2.3.1.1000'; Url='https://github.com/dokan-dev/dokany/releases/tag/v2.3.1.1000' }
}

if ($missing.Count -gt 0) {
    Write-Host 'FolderVault dependency check: FAILED (no dependencies were downloaded, installed, or executed).'
    foreach ($item in $missing) {
        Write-Host ("Missing: {0} {1}; official release: {2}" -f $item.Name, $item.Version, $item.Url)
        if ($item.Name -eq 'Python') {
            Write-Host '  During Python setup, check "Add Python to PATH" and "tcl/tk and IDLE" (for Tkinter).'
        }
    }
    exit 1
}

Write-Host 'FolderVault dependency check: all required dependencies are present. No changes were made.'
exit 0
