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
    if (-not $Pm) { return $false }
    try {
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
    } catch {
        Write-Warning "Package manager install failed for $Name via ${Pm}: $($_.Exception.Message)"
        return $false
    }
    return $false
}

function Install-CppcryptfsFromGitHub {
    $TargetDir = Join-Path $env:LOCALAPPDATA "Programs\cppcryptfs"
    $IsArm = ($env:PROCESSOR_ARCHITECTURE -eq "ARM64")
    $GuiAsset = if ($IsArm) { "cppcryptfs_arm64.exe" } else { "cppcryptfs.exe" }
    $CtlAsset = if ($IsArm) { "cppcryptfsctl_arm64.exe" } else { "cppcryptfsctl.exe" }

    if ($DryRun) {
        Write-Host "[dry-run] Would download $GuiAsset and $CtlAsset from GitHub Releases (bailey27/cppcryptfs) to $TargetDir"
        return $true
    }

    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $Release = Invoke-RestMethod -Uri "https://api.github.com/repos/bailey27/cppcryptfs/releases/latest" -Headers @{ "User-Agent" = "FolderVault-Installer" }
        New-Item -ItemType Directory -Path $TargetDir -Force | Out-Null

        $GuiEntry = $Release.assets | Where-Object { $_.name -eq $GuiAsset } | Select-Object -First 1
        $CtlEntry = $Release.assets | Where-Object { $_.name -eq $CtlAsset } | Select-Object -First 1
        if (-not $GuiEntry) { $GuiEntry = $Release.assets | Where-Object { $_.name -eq "cppcryptfs.exe" } | Select-Object -First 1 }
        if (-not $CtlEntry) { $CtlEntry = $Release.assets | Where-Object { $_.name -eq "cppcryptfsctl.exe" } | Select-Object -First 1 }

        if (-not $GuiEntry -or -not $CtlEntry) {
            Write-Warning "Could not locate cppcryptfs executables in latest GitHub release."
            return $false
        }

        Write-Host "Downloading cppcryptfs.exe from GitHub Releases..."
        Invoke-WebRequest -Uri $GuiEntry.browser_download_url -OutFile (Join-Path $TargetDir "cppcryptfs.exe") -UseBasicParsing
        Write-Host "Downloading cppcryptfsctl.exe from GitHub Releases..."
        Invoke-WebRequest -Uri $CtlEntry.browser_download_url -OutFile (Join-Path $TargetDir "cppcryptfsctl.exe") -UseBasicParsing
        Add-UserPathEntry $TargetDir
        return $true
    } catch {
        Write-Warning "Direct GitHub download failed for cppcryptfs: $($_.Exception.Message)"
        return $false
    }
}

function Install-DokanyFromGitHub {
    if ($DryRun) {
        Write-Host "[dry-run] Would download Dokan installer from GitHub Releases (dokan-dev/dokany)"
        return $true
    }

    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        $Release = Invoke-RestMethod -Uri "https://api.github.com/repos/dokan-dev/dokany/releases/latest" -Headers @{ "User-Agent" = "FolderVault-Installer" }
        $Asset = $Release.assets | Where-Object { $_.name -match "^DokanSetup\.exe$" } | Select-Object -First 1
        if (-not $Asset) {
            $Asset = $Release.assets | Where-Object { $_.name -match "Dokan.*x64\.msi$" } | Select-Object -First 1
        }
        if (-not $Asset) {
            Write-Warning "Could not locate Dokan installer in latest GitHub release."
            return $false
        }

        $OutFile = Join-Path $env:TEMP $Asset.name
        Write-Host "Downloading $($Asset.name) from GitHub Releases..."
        Invoke-WebRequest -Uri $Asset.browser_download_url -OutFile $OutFile -UseBasicParsing
        Write-Host "Launching $($Asset.name) (approve UAC prompt if shown)..."
        if ($Asset.name -match "\.msi$") {
            $Proc = Start-Process -FilePath "msiexec.exe" -ArgumentList @("/i", "`"$OutFile`"", "/passive") -Wait -PassThru
        } else {
            $Proc = Start-Process -FilePath $OutFile -ArgumentList @("/quiet", "/norestart") -Wait -PassThru
        }
        return ($Proc.ExitCode -eq 0 -or $Proc.ExitCode -eq 3010)
    } catch {
        Write-Warning "Direct GitHub download failed for Dokany: $($_.Exception.Message)"
        return $false
    }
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
if ($pm) {
    Write-Host "Detected package manager: $pm"
} else {
    Write-Warning "No package manager (winget/choco/scoop) found; using direct GitHub Releases fallback where possible."
}

$hadFailure = $false

if ($needPython) {
    if (-not (Install-Package $pm "Python 3" "Python.Python.3.12" "python3" "python")) {
        Write-Warning "Could not install Python 3 automatically. Download it from https://www.python.org/downloads/windows/ (check 'Add python.exe to PATH')."
        $hadFailure = $true
    }
    if (-not $DryRun) { Refresh-Path }
}

if ($needDokany) {
    $dokOk = Install-Package $pm "Dokany" "dokan-dev.Dokany" "dokany2" $null
    if (-not $dokOk) {
        Write-Host "Trying direct GitHub Releases fallback for Dokany..."
        $dokOk = Install-DokanyFromGitHub
    }
    if (-not $dokOk) {
        Write-Warning "Could not install Dokany automatically. Download it from https://github.com/dokan-dev/dokany/releases"
        $hadFailure = $true
    }
    if (-not $DryRun) { Refresh-Path }
}

if ($needCppcryptfs) {
    $cppOk = Install-Package $pm "cppcryptfs" "BaileyBrown.cppcryptfs" "cppcryptfs" $null
    if (-not $cppOk -or (-not $DryRun -and -not (Find-CppcryptfsCtl))) {
        Write-Host "Trying direct GitHub Releases fallback for cppcryptfs..."
        $cppOk = Install-CppcryptfsFromGitHub
    }
    if (-not $cppOk) {
        Write-Warning "Could not install cppcryptfs automatically. Download cppcryptfs.exe and cppcryptfsctl.exe from https://github.com/bailey27/cppcryptfs/releases"
        $hadFailure = $true
    }
    if (-not $DryRun) { Refresh-Path }
}

if (-not $DryRun) {
    $cppCtl = Find-CppcryptfsCtl
    if ($cppCtl) {
        Add-UserPathEntry (Split-Path $cppCtl -Parent)
        $guiExe = Join-Path (Split-Path $cppCtl -Parent) "cppcryptfs.exe"
        if (-not (Test-Path $guiExe)) {
            Write-Warning "cppcryptfs.exe was not found next to cppcryptfsctl.exe; downloading it from GitHub Releases..."
            Install-CppcryptfsFromGitHub | Out-Null
        }
    } else {
        Write-Warning "cppcryptfsctl.exe was not found after installation. Reboot or add cppcryptfs to PATH."
    }
    if ($hadFailure) {
        Write-Warning "Some dependencies could not be installed automatically (see warnings above)."
        exit 1
    }
    Write-Host "Dependencies setup complete."
}
