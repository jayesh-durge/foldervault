param(
    [switch]$Uninstall,
    [switch]$SkipDeps,
    [switch]$DryRun,
    [switch]$Verify
)

$ErrorActionPreference = "Stop"

$InstallDir = Join-Path $env:LOCALAPPDATA "FolderVault"
$RegKey = "HKCU:\Software\Classes\Directory\shell\FolderVault"

function Test-RealPython([string]$ExePath) {
    if (-not $ExePath -or -not (Test-Path -LiteralPath $ExePath -PathType Leaf)) { return $false }
    try {
        & $ExePath -B -c "import sys; sys.exit(0)" 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Find-PythonCli {
    foreach ($name in @("python.exe", "python")) {
        $cmds = Get-Command $name -All -ErrorAction SilentlyContinue
        foreach ($cmd in $cmds) {
            if ($cmd.Source -and (Test-RealPython $cmd.Source)) { return $cmd.Source }
        }
    }
    $pyLauncher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        try {
            $resolved = (& $pyLauncher.Source -3 -B -c "import sys; print(sys.executable)" 2>$null | Select-Object -First 1)
            if ($resolved -and (Test-RealPython $resolved.Trim())) { return $resolved.Trim() }
        } catch {}
    }
    return $null
}

function Find-PythonGui {
    $py = Find-PythonCli
    if ($py) {
        $sibling = Join-Path (Split-Path $py -Parent) "pythonw.exe"
        if (Test-Path -LiteralPath $sibling -PathType Leaf) { return $sibling }
        return $py
    }
    $cmds = Get-Command pythonw.exe -All -ErrorAction SilentlyContinue
    foreach ($cmd in $cmds) {
        if ($cmd.Source -and ($cmd.Source -notlike "*\WindowsApps\*")) { return $cmd.Source }
    }
    return $null
}

function Find-CppcryptfsCtlLocal {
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

function Test-DokanyLocal {
    $dll = Join-Path (Join-Path $env:SystemRoot "System32") "dokan2.dll"
    if (-not (Test-Path -LiteralPath $dll -PathType Leaf)) { return $false }
    $v = (Get-Item -LiteralPath $dll).VersionInfo
    return ($v.FileMajorPart -eq 2 -and $v.FileMinorPart -eq 3)
}

function Invoke-Verify {
    $stats = @{ passed = 0; warned = 0; failed = 0 }

    function Write-Pass([string]$Msg) { Write-Host "  [PASS] $Msg"; $stats.passed++ }
    function Write-Warn([string]$Msg) { Write-Host "  [WARN] $Msg"; $stats.warned++ }
    function Write-Fail([string]$Msg) { Write-Host "  [FAIL] $Msg"; $stats.failed++ }

    Write-Host ""
    Write-Host "Verifying FolderVault Windows installation..."

    # Python runtime and Tkinter GUI
    $pyCli = Find-PythonCli
    $pyGui = Find-PythonGui
    if ($pyGui) {
        Write-Pass "Python GUI runner found ($pyGui)"
    } else {
        Write-Fail "Python 3 not found in PATH"
    }

    if ($pyCli) {
        & $pyCli -c "import tkinter" 2>$null
        if ($LASTEXITCODE -eq 0) {
            Write-Pass "Tkinter GUI toolkit available"
        } else {
            Write-Fail "Tkinter is unavailable in $pyCli"
        }
    }

    # Installed package & launcher
    $launcher = Join-Path $InstallDir "foldervault_launch.pyw"
    if (Test-Path $launcher) {
        Write-Pass "Windowless launcher installed ($launcher)"
    } else {
        Write-Fail "Windowless launcher missing ($launcher)"
    }

    $requiredFiles = @(
        "foldervault\__init__.py",
        "foldervault\__main__.py",
        "foldervault\app.py",
        "foldervault\backends.py",
        "foldervault\core.py",
        "foldervault\menu.py",
        "foldervault\ui\__init__.py",
        "foldervault\ui\theme.py",
        "foldervault\ui\tk.py"
    )
    $missing = @()
    foreach ($rel in $requiredFiles) {
        if (-not (Test-Path (Join-Path $InstallDir $rel))) { $missing += $rel }
    }
    if ($missing.Count -eq 0) {
        Write-Pass "Core package files present ($InstallDir\foldervault)"
    } else {
        Write-Fail "Missing package files: $($missing -join ', ')"
    }

    # Verify CLI runs from installed package
    if ($pyCli -and (Test-Path (Join-Path $InstallDir "foldervault\__main__.py"))) {
        $oldPyPath = $env:PYTHONPATH
        try {
            $env:PYTHONPATH = $InstallDir
            & $pyCli -B -m foldervault --help | Out-Null
            if ($LASTEXITCODE -eq 0) {
                Write-Pass "Installed CLI runs cleanly (python -m foldervault --help)"
            } else {
                Write-Fail "Installed CLI failed (exit code $LASTEXITCODE)"
            }
        } finally {
            $env:PYTHONPATH = $oldPyPath
        }
    }

    # Explorer context menu registry keys
    $iconPath = Join-Path $InstallDir "assets\foldervault.ico"
    if (Test-Path -LiteralPath $iconPath -PathType Leaf) {
        Write-Pass "Menu bar icon installed ($iconPath)"
    } else {
        Write-Fail "Menu bar icon missing ($iconPath)"
    }

    $cmdKey = Join-Path $RegKey "command"
    if ((Test-Path $RegKey) -and (Test-Path $cmdKey)) {
        $cmdVal = (Get-ItemProperty -Path $cmdKey -Name "(Default)")."(Default)"
        if ($cmdVal -and ($cmdVal -like "*foldervault_launch.pyw*")) {
            Write-Pass "Explorer context menu registered ($RegKey)"
        } else {
            Write-Fail "Explorer context menu command looks invalid: $cmdVal"
        }
    } else {
        Write-Fail "Explorer context menu registry key missing ($RegKey)"
    }

    # External Windows encryption dependencies (warnings so CI without Dokany still verifies install cleanly)
    if (Test-DokanyLocal) {
        Write-Pass "Dokany 2.3 driver/library detected"
    } else {
        Write-Warn "Dokany 2.3 not detected yet (run scripts\windows\install_deps.ps1 to check required dependencies)"
    }

    $ctl = Find-CppcryptfsCtlLocal
    if ($ctl) {
        Write-Pass "cppcryptfsctl.exe found ($ctl)"
        $guiExe = Join-Path (Split-Path $ctl -Parent) "cppcryptfs.exe"
        if (Test-Path $guiExe) {
            Write-Pass "cppcryptfs.exe found ($guiExe)"
        } else {
            Write-Warn "cppcryptfs.exe not found next to cppcryptfsctl.exe"
        }
    } else {
        Write-Warn "cppcryptfsctl.exe not found yet (run scripts\windows\install_deps.ps1 to check required dependencies)"
    }

    Write-Host "Summary: $($stats.passed) passed, $($stats.warned) warnings, $($stats.failed) failed"
    return ($stats.failed -eq 0)
}

if ($Verify) {
    if (Invoke-Verify) { exit 0 } else { exit 1 }
}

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
    & $DepsScript
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'Install the missing dependencies listed above, then rerun setup.'
        exit 1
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

$PythonW = Find-PythonGui
if (-not $PythonW) {
    Write-Error "Python 3 is required and could not be found after dependency setup."
}

$Engine = Find-CppcryptfsCtlLocal
if (-not $Engine) {
    Write-Warning "cppcryptfsctl.exe was not found yet. Restart Windows if Dokany/cppcryptfs was just installed."
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$SourcePkg = Join-Path $RepoRoot "foldervault"
$SourceLauncher = Join-Path $RepoRoot "integrations\windows-explorer\foldervault_launch.pyw"
$TargetPkg = Join-Path $InstallDir "foldervault"
$LauncherPath = Join-Path $InstallDir "foldervault_launch.pyw"

$StagePkg = Join-Path $InstallDir "foldervault.install-$PID"
$BackupPkg = Join-Path $InstallDir "foldervault.previous-$PID"
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
foreach ($tmpDir in @($StagePkg, $BackupPkg)) {
    if (Test-Path -LiteralPath $tmpDir) { Remove-Item -LiteralPath $tmpDir -Recurse -Force }
}
Copy-Item -Path $SourcePkg -Destination $StagePkg -Recurse -Force
Get-ChildItem -Path $StagePkg -Directory -Filter "__pycache__" -Recurse -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
if (Test-Path -LiteralPath $TargetPkg) {
    Move-Item -LiteralPath $TargetPkg -Destination $BackupPkg
}
try {
    Move-Item -LiteralPath $StagePkg -Destination $TargetPkg
    if (Test-Path -LiteralPath $BackupPkg) {
        Remove-Item -LiteralPath $BackupPkg -Recurse -Force
    }
} catch {
    if ((Test-Path -LiteralPath $BackupPkg) -and -not (Test-Path -LiteralPath $TargetPkg)) {
        Move-Item -LiteralPath $BackupPkg -Destination $TargetPkg
    }
    throw
}
Copy-Item -Path $SourceLauncher -Destination $LauncherPath -Force
$SourceAssets = Join-Path $RepoRoot "assets"
$TargetAssets = Join-Path $InstallDir "assets"
New-Item -ItemType Directory -Path $TargetAssets -Force | Out-Null
foreach ($legacyAsset in @("folderlock-logo-block.svg", "folderlock-logo-block.ico")) {
    $legacyPath = Join-Path $TargetAssets $legacyAsset
    if (Test-Path -LiteralPath $legacyPath -PathType Leaf) {
        Remove-Item -LiteralPath $legacyPath -Force
    }
}
foreach ($assetName in @("foldervault.svg", "foldervault.ico", "eye.svg")) {
    $srcAsset = Join-Path $SourceAssets $assetName
    if (Test-Path -LiteralPath $srcAsset -PathType Leaf) {
        Copy-Item -Path $srcAsset -Destination (Join-Path $TargetAssets $assetName) -Force
    }
}
$IconPath = Join-Path $TargetAssets "foldervault.ico"

# Register per-user context menu on folders (no Administrator privileges required).
$CommandKey = Join-Path $RegKey "command"
New-Item -Path $CommandKey -Force | Out-Null
Set-ItemProperty -Path $RegKey -Name "(Default)" -Value "FolderVault (Lock / Unlock)"
Set-ItemProperty -Path $RegKey -Name "Icon" -Value $IconPath
$Cmd = "`"$PythonW`" `"$LauncherPath`" toggle `"%1`""
Set-ItemProperty -Path $CommandKey -Name "(Default)" -Value $Cmd

Write-Host ""
Write-Host "Installed FolderVault for Windows File Explorer."
Write-Host "Right-click any folder -> FolderVault (Lock / Unlock)."
Write-Host "(On Windows 11, click 'Show more options' or hold Shift while right-clicking.)"
Write-Host "To uninstall, run: .\scripts\windows\install.ps1 -Uninstall"

if (-not (Invoke-Verify)) {
    exit 1
}
