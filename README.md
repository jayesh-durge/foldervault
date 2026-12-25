# FolderVault

Cross-platform in-place folder encryption with right-click file-manager integration, backed by **gocryptfs** on Linux and **cppcryptfs** (gocryptfs-compatible, via **Dokany**) on Windows.

## Supported file managers

- **Linux**: Nautilus (GNOME Files), Dolphin (KDE Plasma 5 & 6), Nemo (Cinnamon), Caja (MATE), and Thunar (XFCE)
- **Windows**: File Explorer (Windows 10 & 11)

## Prerequisites (Python 3)

FolderVault requires **Python 3.9+**. The app installer and dependency script are kept **separate** on both Linux and Windows so you can either use the dependency script or install dependencies yourself.

- **Linux**: `scripts/linux/install_deps.sh` automatically installs Python 3 if it is missing (along with `gocryptfs`, `fuse3`, GTK4 bindings or Tkinter fallback, and file-manager bindings). You can also install Python yourself via your distro package manager (e.g., `sudo apt install python3`, `sudo dnf install python3`, or `sudo pacman -S python`) and skip `install_deps.sh` with `--skip-deps`.
- **Windows**: Install **Python 3.9+** from https://www.python.org/downloads/windows/ before running the installer. During setup, make sure to check:
  - **Add python.exe to PATH**
  - **tcl/tk and IDLE** (provides Tkinter for the password prompt dialogs)

  *(After installing Python, close and reopen PowerShell so `python` and `pythonw.exe` are on `PATH`.)*

## Install on Linux

FolderVault keeps dependency setup (`install_deps.sh`) and application setup (`install.sh`) as **two separate scripts**:

- `scripts/linux/install_deps.sh` — detects your package manager (`pacman`, `apt-get`, `dnf`, `zypper`, `xbps-install`, or `apk`) and installs missing system dependencies (`gocryptfs`, `fuse3`, Python 3, GTK4 bindings or Tkinter fallback, and Python bindings for detected file managers).
- `scripts/linux/install.sh` — installs FolderVault into `~/.local/bin` / `~/.local/lib/foldervault`, updates `PATH` if needed, refreshes KDE's service-menu cache (`kbuildsycoca6`/`kbuildsycoca5`), and configures detected file managers.

```bash
chmod +x scripts/linux/install.sh scripts/linux/install_deps.sh
```

**Option A — Run dependency setup and app install separately (or install deps manually):**

```bash
# 1. Install dependencies using the script (or install them manually with your package manager)
./scripts/linux/install_deps.sh

# 2. Install FolderVault only
./scripts/linux/install.sh --skip-deps
```

**Option B — Run the app installer directly (calls `install_deps.sh` automatically):**

```bash
./scripts/linux/install.sh
```

Useful flags:
- `./scripts/linux/install.sh --dry-run` — preview what would be installed without modifying the system.
- `./scripts/linux/install.sh --skip-deps` — skip running `install_deps.sh` (use this if you installed Python and other dependencies yourself).
- `./scripts/linux/install.sh --verify` — run the post-install pass/fail verification report standalone.
- `./scripts/linux/install_deps.sh` — run dependency setup standalone.

Then restart your file manager:

- **Nautilus**: `nautilus -q`
- **Dolphin**: reopen Dolphin
- **Nemo**: `nemo -q`
- **Caja**: `caja -q`
- **Thunar**: `thunar -q`

## Install on Windows (File Explorer)

### 1. Allow PowerShell script execution (if blocked)

If Windows PowerShell blocks local scripts with an error such as *"cannot be loaded because running scripts is disabled on this system"*, run this command **first** in your PowerShell window (it applies only to the current session and resets when you close PowerShell):

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

If you downloaded the repository as a `.zip` file, also unblock the downloaded scripts:

```powershell
Unblock-File .\install.ps1, .\uninstall.ps1, .\scripts\windows\*.ps1
```

*(Alternatively, run any script directly with `powershell -ExecutionPolicy Bypass -File .\scripts\windows\install.ps1` without changing the session policy. To allow local scripts permanently for your user account, you can use `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`.)*

### 2. Dependencies vs. app installer (separate scripts)

On Windows, `install_deps.ps1` and `install.ps1` are kept **separate** so you can install dependencies on your own:

- `scripts\windows\install_deps.ps1` — **read-only dependency checker** (does not download or execute installers). It verifies **Python 3.9+** (with Tkinter), **cppcryptfs + cppcryptfsctl 1.4.5.1**, and **Dokany 2.3.1.1000**, and prints the official download links for anything missing:
  - Python 3.9+ (check **Add python.exe to PATH** and **tcl/tk and IDLE**): https://www.python.org/downloads/windows/
  - cppcryptfs 1.4.5.1: https://github.com/bailey27/cppcryptfs/releases/tag/v1.4.5.1
  - Dokany 2.3.1.1000 (**restart Windows** after installing): https://github.com/dokan-dev/dokany/releases/tag/v2.3.1.1000
- `scripts\windows\install.ps1` — installs FolderVault into `%LOCALAPPDATA%\FolderVault` and registers the per-user File Explorer context menu.

**Option A — Check/install dependencies separately, then install FolderVault:**

```powershell
# 1. Check required dependencies (no changes made)
.\scripts\windows\install_deps.ps1

# 2. After installing dependencies yourself, install FolderVault only
.\scripts\windows\install.ps1 -SkipDeps
```

**Option B — Run the app installer directly (runs `install_deps.ps1` check first):**

```powershell
.\scripts\windows\install.ps1
```

Useful flags:
- `.\scripts\windows\install.ps1 -DryRun` — preview what would be installed without making changes.
- `.\scripts\windows\install.ps1 -SkipDeps` — skip running `install_deps.ps1` (use this if you manage dependencies yourself).
- `.\scripts\windows\install.ps1 -Verify` — run the post-install pass/fail verification report standalone.
- `.\scripts\windows\install.ps1 -Uninstall` — remove the context menu and installed files.
- `.\scripts\windows\install_deps.ps1` — run the read-only dependency check standalone.

Right-click any folder and choose **FolderVault (Encrypt / Lock / Unlock)** (on Windows 11, open **Show more options** or hold **Shift** while right-clicking).

### Windows troubleshooting

- **"Location is not available" when opening an unlocked folder**:
  - Confirm **Dokany 2.3.x** is installed and that you **restarted Windows** after installing it.
  - Keep vaults on a local **NTFS** volume (not FAT32/exFAT or cloud-synced Files-On-Demand folders).
  - Run `cppcryptfsctl.exe --list` to check for stale mounts; unmount any stuck entry (or restart `cppcryptfs.exe`), then retry.
  - Check `%LOCALAPPDATA%\FolderVault\launcher.log` for the exact error message.
  - Some `cppcryptfs` setups require pre-adding an empty NTFS folder mount point in the `cppcryptfs` GUI (**Add Mount Point...**) before mounting to it from the CLI.

## How it works

- **Encrypt** (first time): right-click a folder, set a password (8+ characters), verify contents with SHA-256 manifests, and replace the folder in-place with its unlocked decrypted view. The encrypted data and `.foldervault.json` metadata live in a hidden sibling directory (`.<folder>.foldervault`, also marked with the Windows hidden attribute).
- **Lock**: right-click the unlocked folder — **no password prompt**. FolderVault flushes pending writes, moves its working directory off the mount, retries briefly if a file manager holds a transient handle, unmounts, and atomically restores the encrypted folder at the original path.
- **Unlock**: right-click the encrypted folder, enter your password, and FolderVault replaces it in-place with the decrypted view (rolling back cleanly on wrong password).
- Password prompts show inline validation errors and submit when you press **Enter** (in confirm mode, Enter moves from the first field to the confirmation field before submitting).
- On Windows, `cppcryptfs.exe --tray` is started automatically if `cppcryptfsctl.exe` reports it is not running yet.

## CLI usage

```bash
foldervault toggle /path/to/Folder
foldervault encrypt /path/to/Folder
foldervault unlock /path/to/Folder
foldervault lock /path/to/Folder
foldervault status /path/to/Folder
```

Use disposable test data first and keep independent backups of important files.
