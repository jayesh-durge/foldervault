param([switch]$DryRun, [switch]$SkipDeps, [switch]$Verify, [switch]$Uninstall)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
& (Join-Path $Root 'scripts\windows\install.ps1') @PSBoundParameters
exit $LASTEXITCODE
