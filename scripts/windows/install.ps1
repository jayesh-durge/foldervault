param(
    [switch]$Uninstall,
    [switch]$SkipDeps,
    [switch]$DryRun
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

if (-not $SkipDeps) {
    $DepsScript = Join-Path $PSScriptRoot "install_deps.ps1"
    & $DepsScript -DryRun:$DryRun
    if ($LASTEXITCODE -ne 0 -and -not $DryRun) {
        Write-Warning "Dependency installation finished with warnings or errors; continuing setup."
    }
    if (-not $DryRun) {
        $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
        $user = [Environment]::GetEnvironmentVariable("Path", "User")
        $env:Path = "$machine;$user"
    }
}

if ($DryRun) {
    Write-Host "[dry-run] Would install FolderVault to $InstallDir and register Windows File Explorer context menu."
    exit 0
}

$PythonW = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $PythonW) {
    $Python = (Get-Command python.exe -ErrorAction SilentlyContinue).Source
    if (-not $Python) {
        $Python = (Get-Command python -ErrorAction SilentlyContinue).Source
    }
    if (-not $Python) {
        Write-Error "Python 3 is required and could not be found after dependency setup."
    }
    $Candidate = Join-Path (Split-Path $Python) "pythonw.exe"
    $PythonW = if (Test-Path $Candidate) { $Candidate } else { $Python }
}

$Engine = Get-Command cppcryptfsctl.exe -ErrorAction SilentlyContinue
if (-not $Engine) {
    $DefaultCtl = @(
        (Join-Path $env:ProgramFiles "cppcryptfs\cppcryptfsctl.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "cppcryptfs\cppcryptfsctl.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\cppcryptfs\cppcryptfsctl.exe")
    ) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if (-not $DefaultCtl) {
        Write-Warning "cppcryptfsctl.exe was not found yet. Restart Windows if Dokany/cppcryptfs was just installed."
    }
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$SourcePkg = Join-Path $RepoRoot "foldervault"
$SourceLauncher = Join-Path $RepoRoot "integrations\windows-explorer\foldervault_launch.pyw"
$TargetPkg = Join-Path $InstallDir "foldervault"
$LauncherPath = Join-Path $InstallDir "foldervault_launch.pyw"

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
if (Test-Path $TargetPkg) {
    Remove-Item -Path $TargetPkg -Recurse -Force
}
Copy-Item -Path $SourcePkg -Destination $TargetPkg -Recurse -Force
Get-ChildItem -Path $TargetPkg -Directory -Filter "__pycache__" -Recurse -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
Copy-Item -Path $SourceLauncher -Destination $LauncherPath -Force

# Register per-user context menu on folders (no Administrator privileges required).
$CommandKey = Join-Path $RegKey "command"
New-Item -Path $CommandKey -Force | Out-Null
Set-ItemProperty -Path $RegKey -Name "(Default)" -Value "FolderVault (Encrypt / Lock / Unlock)"
Set-ItemProperty -Path $RegKey -Name "Icon" -Value "shell32.dll,47"
$Cmd = "`"$PythonW`" `"$LauncherPath`" toggle `"%1`""
Set-ItemProperty -Path $CommandKey -Name "(Default)" -Value $Cmd

Write-Host ""
Write-Host "Installed FolderVault for Windows File Explorer."
Write-Host "Right-click any folder -> FolderVault (Encrypt / Lock / Unlock)."
Write-Host "(On Windows 11, click 'Show more options' or hold Shift while right-clicking.)"
Write-Host "To uninstall, run: .\scripts\windows\install.ps1 -Uninstall"
