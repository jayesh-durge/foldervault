param(
    [switch]$Uninstall
)

$ErrorActionPreference = "Stop"

$InstallDir = Join-Path $env:LOCALAPPDATA "FolderVault"
$RegKey = "HKCU:\Software\Classes\Directory\shell\FolderVault"

if ($Uninstall) {
    if (Test-Path $RegKey) {
        Remove-Item -Path $RegKey -Recurse -Force
    }
    if (Test-Path $InstallDir) {
        Remove-Item -Path $InstallDir -Recurse -Force
    }
    Write-Host "Uninstalled FolderVault from Windows File Explorer."
    exit 0
}

$PythonW = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $PythonW) {
    $Python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
    if (-not $Python) {
        $Python = (Get-Command python -ErrorAction SilentlyContinue).Source
    }
    if (-not $Python) {
        Write-Error "Python 3 is required. Install it from python.org and make sure python is in PATH."
    }
    $Candidate = Join-Path (Split-Path $Python) "pythonw.exe"
    $PythonW = if (Test-Path $Candidate) { $Candidate } else { $Python }
}

$Engine = Get-Command cppcryptfsctl.exe -ErrorAction SilentlyContinue
if (-not $Engine) {
    Write-Warning "cppcryptfsctl.exe was not found in PATH."
    Write-Warning "Install cppcryptfs (gocryptfs-compatible Windows engine) and Dokany/WinFsp before using FolderVault."
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$SourcePkg = Join-Path $RepoRoot "foldervault"
$SourceLauncher = Join-Path $RepoRoot "file-managers\windows-explorer\foldervault_launch.pyw"
$TargetPkg = Join-Path $InstallDir "foldervault"
$LauncherPath = Join-Path $InstallDir "foldervault_launch.pyw"

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
if (Test-Path $TargetPkg) {
    Remove-Item -Path $TargetPkg -Recurse -Force
}
Copy-Item -Path $SourcePkg -Destination $TargetPkg -Recurse -Force
Copy-Item -Path $SourceLauncher -Destination $LauncherPath -Force

# Register per-user context menu on folders (no Administrator privileges required).
$CommandKey = Join-Path $RegKey "command"
New-Item -Path $CommandKey -Force | Out-Null
Set-ItemProperty -Path $RegKey -Name "(Default)" -Value "FolderVault (Encrypt / Lock / Unlock)"
Set-ItemProperty -Path $RegKey -Name "Icon" -Value "shell32.dll,47"
$Cmd = "`"$PythonW`" `"$LauncherPath`" toggle `"%V`""
Set-ItemProperty -Path $CommandKey -Name "(Default)" -Value $Cmd

Write-Host ""
Write-Host "Installed FolderVault for Windows File Explorer."
Write-Host "Right-click any folder -> FolderVault (Encrypt / Lock / Unlock)."
Write-Host "(On Windows 11, click 'Show more options' or hold Shift while right-clicking.)"
Write-Host "To uninstall, run: .\platforms\windows\install.ps1 -Uninstall"
