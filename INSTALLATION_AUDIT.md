# Installation and Uninstallation Audit

## Entry points

- Linux source checkout: `./install.sh`; direct implementation `scripts/linux/install.sh`.
- Linux dependencies: automatically invoked `scripts/linux/install_deps.sh` (package manager/system package elevation may be required).
- Linux remove: `./uninstall.sh`.
- Windows source checkout: `./install.ps1`; direct implementation `scripts/windows/install.ps1`.
- Windows remove: `./uninstall.ps1` or `scripts/windows/install.ps1 -Uninstall`.

No FolderVault release assets or package build are configured, so no release download URL is invented. Root wrappers require the source tree or a source archive extracted first. They are not standalone network bootstrap scripts.

## Linux evidence

Install and verify were executed from the repository in an isolated temporary HOME with stub engine commands. The app launcher and package, desktop entry, and detected Nautilus/Caja hooks were installed. Verify: 11 pass, 2 warnings, 0 fail. Uninstall removed app package/launcher and named integrations. Encrypted vaults are outside install directories and were not touched. `XDG_DATA_HOME` and `XDG_CONFIG_HOME` are used for integration paths.

Dependencies are selected by package-manager command presence and package-name mapping; the script does not comprehensively validate distro/version/architecture or package candidate availability before install. Unavailable mappings can fail. Elevation uses sudo for system package installation. `--skip-deps` is an explicit escape hatch, not the default.

## Windows review

Windows uses `%LOCALAPPDATA%\FolderVault` and HKCU directory shell registration. This is user-scoped and does not require admin for app registration. `scripts/windows/install_deps.ps1` is read-only: it checks for Python, cppcryptfs/cppcryptfsctl, and Dokany 2.3, prints the required version and official release page for missing dependencies, and exits non-zero. It has no automatic GitHub download, winget, choco, or scoop installation path. `install.ps1` stops when this checker exits non-zero. Users must acquire and install missing dependencies themselves; verified automatic dependency installation is not implemented. Windows CI passed PowerShell parsing, per-user install/verify/uninstall, and unit tests. CI did not install the external encryption dependencies or exercise live Explorer or vault operations.

## Safety and limits

Ordinary uninstall removes application-owned exact paths and integration entries, not vaults. The Thunar action is removed by unique ID while preserving other actions. App-specific logs under the installation directory may be removed with the app. There is no database. Upgrade/repair is file replacement and integration re-registration; there are no schema migrations. Clean-container install and verify CI passed for Arch, Ubuntu 24.04, Fedora, openSUSE Tumbleweed, and Alpine. Windows install, verify, and uninstall passed CI; upgrade/repair and preservation of an actual Windows vault were NOT TESTED.

## Test commands

```sh
./install.sh --skip-deps
./install.sh --verify
./uninstall.sh
python -B -m unittest discover -s tests -v
```
