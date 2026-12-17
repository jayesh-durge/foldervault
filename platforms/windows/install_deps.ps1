param(
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"

function Refresh-Path {
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
}

function Add-UserPathEntry([string]$Dir) {
    if (-not $Dir -or -not (Test-Path $Dir)) { return }
    $current = [Environment]::GetEnvironmentVariable("Path", "User")
    if (-not $current) { $current = "" }
    $entries = $current -split ";" | Where-Object { $_ -ne "" }
    if ($entries -notcontains $Dir) {
        $updated = ($entries + $Dir) -join ";"
        if ($DryRun) {
            Write-Host "[dry-run] Add to user PATH: $Dir"
        } else {
            [Environment]::SetEnvironmentVariable("Path", $updated, "User")
            Refresh-Path
            Write-Host "Added to user PATH: $Dir"
        }
    }
}

function Find-CppcryptfsCtl {
    $cmd = Get-Command cppcryptfsctl.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    $candidates = @(
        (Join-Path $env:ProgramFiles "cppcryptfs\cppcryptfsctl.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "cppcryptfs\cppcryptfsctl.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\cppcryptfs\cppcryptfsctl.exe")
    )
    foreach ($c in $candidates) {
        if ($c -and (Test-Path $c)) { return $c }
    }
    return $null
}

function Has-Dokany {
    $sys32 = Join-Path $env:SystemRoot "System32"
    if ((Test-Path (Join-Path $sys32 "dokan2.dll")) -or (Test-Path (Join-Path $sys32 "dokan1.dll"))) {
        return $true
    }
    foreach ($base in @($env:ProgramFiles, ${env:ProgramFiles(x86)})) {
        if ($base -and (Test-Path (Join-Path $base "Dokan"))) { return $true }
    }
    return $false
}

function Has-Python {
    return [bool](
        (Get-Command pythonw.exe -ErrorAction SilentlyContinue) -or
        (Get-Command python.exe -ErrorAction SilentlyContinue) -or
        (Get-Command python -ErrorAction SilentlyContinue)
    )
}

function Detect-PackageManager {
    foreach ($pm in @("winget", "choco", "scoop")) {
        if (Get-Command $pm -ErrorAction SilentlyContinue) { return $pm }
    }
    return $null
}

function Install-Package([string]$Pm, [string]$Name, [string]$WingetId, [string]$ChocoId, [string]$ScoopId) {
    switch ($Pm) {
        "winget" {
            if (-not $WingetId) { return $false }
            $args = @("install", "--id", $WingetId, "--exact", "--silent", "--accept-package-agreements", "--accept-source-agreements")
            if ($DryRun) {
                Write-Host "[dry-run] winget $($args -join ' ')"
                return $true
            }
            Write-Host "Installing $Name via winget ($WingetId)..."
            & winget @args
            return ($LASTEXITCODE -eq 0)
        }
        "choco" {
            if (-not $ChocoId) { return $false }
            $args = @("install", $ChocoId, "-y")
            if ($DryRun) {
                Write-Host "[dry-run] choco $($args -join ' ')"
                return $true
            }
            Write-Host "Installing $Name via choco ($ChocoId)..."
            & choco @args
            return ($LASTEXITCODE -eq 0)
        }
        "scoop" {
            if (-not $ScoopId) { return $false }
            $args = @("install", $ScoopId)
            if ($DryRun) {
                Write-Host "[dry-run] scoop $($args -join ' ')"
                return $true
            }
            Write-Host "Installing $Name via scoop ($ScoopId)..."
            & scoop @args
            return ($LASTEXITCODE -eq 0)
        }
    }
    return $false
}

$needPython = -not (Has-Python)
$needDokany = -not (Has-Dokany)
$cppCtl = Find-CppcryptfsCtl
$needCppcryptfs = -not [bool]$cppCtl

if (-not $needPython -and -not $needDokany -and -not $needCppcryptfs) {
    Add-UserPathEntry (Split-Path $cppCtl -Parent)
    Write-Host "All required Windows dependencies are already installed."
    exit 0
}

$pm = Detect-PackageManager
if (-not $pm) {
    Write-Warning "No supported Windows package manager found (winget, choco, or scoop)."
    if ($needPython)     { Write-Warning "Install Python 3:    https://www.python.org/downloads/windows/" }
    if ($needDokany)     { Write-Warning "Install Dokany:      https://github.com/dokan-dev/dokany/releases" }
    if ($needCppcryptfs) { Write-Warning "Install cppcryptfs:  https://github.com/bailey27/cppcryptfs/releases" }
    exit 1
}

Write-Host "Detected package manager: $pm"

if ($needPython) {
    if (-not (Install-Package $pm "Python 3" "Python.Python.3.12" "python3" "python")) {
        Write-Error "Failed to install Python 3 automatically. Install it from https://www.python.org/downloads/windows/"
    }
    if (-not $DryRun) { Refresh-Path }
}

if ($needDokany) {
    if (-not (Install-Package $pm "Dokany" "dokan-dev.Dokany" "dokany" $null)) {
        Write-Warning "Could not install Dokany via $pm. Install it from https://github.com/dokan-dev/dokany/releases"
    }
    if (-not $DryRun) { Refresh-Path }
}

if ($needCppcryptfs) {
    if (-not (Install-Package $pm "cppcryptfs" "BaileyBrown.cppcryptfs" "cppcryptfs" $null)) {
        Write-Warning "Could not install cppcryptfs via $pm. Install it from https://github.com/bailey27/cppcryptfs/releases"
    }
    if (-not $DryRun) { Refresh-Path }
}

if (-not $DryRun) {
    $cppCtl = Find-CppcryptfsCtl
    if ($cppCtl) {
        Add-UserPathEntry (Split-Path $cppCtl -Parent)
    } else {
        Write-Warning "cppcryptfsctl.exe was not found after installation. Reboot or add cppcryptfs to PATH."
    }
    Write-Host "Dependencies setup complete."
}
