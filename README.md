# FolderVault

Cross-platform folder encryption with file-manager right-click integration, backed by **gocryptfs** on Linux and **cppcryptfs** (gocryptfs-compatible) on Windows.

## Project structure

```text
foldervault/
  __init__.py
  core.py                  # Shared vault engine (gocryptfs on Linux, cppcryptfs on Windows)
  app.py                   # Shared CLI and GTK4 / Tkinter password UI
  menu.py                  # Shared file-manager state detection and launcher
file-managers/
  nautilus/foldervault.py    # GNOME Files (Nautilus) extension
  dolphin/foldervault.desktop # KDE Plasma 5 & 6 service menu
  nemo/foldervault.py        # Cinnamon (Nemo) extension
  caja/foldervault.py        # MATE (Caja) extension
  thunar/install_action.py   # XFCE (Thunar) custom action helper
  windows-explorer/
    foldervault_launch.pyw   # Windowless Windows File Explorer launcher
platforms/
  linux/
    install.sh               # Linux installer (auto-runs install_deps.sh)
    install_deps.sh          # Linux dependency installer (pacman/apt/dnf/zypper/xbps/apk)
  windows/
    install.ps1              # Windows installer (auto-runs install_deps.ps1)
    install_deps.ps1         # Windows dependency installer (winget/choco/scoop)
```

## Supported file managers

- **Linux**: Nautilus (GNOME Files), Dolphin (KDE Plasma 5 & 6), Nemo (Cinnamon), Caja (MATE), and Thunar (XFCE)
- **Windows**: File Explorer (Windows 10 & 11)

## Install on Linux

The installer automatically detects your package manager (`pacman`, `apt-get`, `dnf`, `zypper`, `xbps-install`, or `apk`), installs any missing dependencies (`gocryptfs`, `fuse3`, Python 3, GTK4 bindings or Tkinter fallback, and Python bindings for detected file managers), adds `~/.local/bin` to `PATH` if needed, and configures all supported file managers:

```bash
chmod +x platforms/linux/install.sh platforms/linux/install_deps.sh
./platforms/linux/install.sh
```

Useful flags:
- `./platforms/linux/install.sh --dry-run` — preview what dependencies would be installed without modifying the system.
- `./platforms/linux/install.sh --skip-deps` — skip automatic dependency installation.
- `./platforms/linux/install_deps.sh` — run dependency setup standalone.

Then restart your file manager:

- **Nautilus**: `nautilus -q`
- **Dolphin**: reopen Dolphin
- **Nemo**: `nemo -q`
- **Caja**: `caja -q`
- **Thunar**: `thunar -q`

## Install on Windows (File Explorer)

The installer automatically invokes `install_deps.ps1`, which uses `winget` (or `choco` / `scoop`) to install any missing dependencies (**Python 3** with Tkinter, **Dokany**, and **cppcryptfs**), adds `cppcryptfs` to your user `PATH`, and registers the right-click menu in File Explorer:

```powershell
.\platforms\windows\install.ps1
```

Useful flags:
- `.\platforms\windows\install.ps1 -DryRun` — preview dependency commands without making changes.
- `.\platforms\windows\install.ps1 -SkipDeps` — skip automatic dependency installation.
- `.\platforms\windows\install.ps1 -Uninstall` — remove the context menu and installed files.
- `.\platforms\windows\install_deps.ps1` — run dependency setup standalone.

Right-click any folder and choose **FolderVault (Encrypt / Lock / Unlock)** (on Windows 11, open **Show more options** or hold **Shift** while right-clicking).

## How it works

- **Encrypt** (first time): right-click a folder, set a password, and the folder is replaced in-place with its unlocked decrypted view. The encrypted data and vault metadata (`.foldervault.json`) live in a hidden sibling directory (`.<folder>.foldervault`, also marked with the Windows hidden attribute).
- **Lock**: lock the unlocked folder with **no password prompt** — FolderVault unmounts it and automatically restores the encrypted folder at the original path.
- **Unlock**: unlock the encrypted folder with your password — FolderVault automatically replaces it with the decrypted folder again.
- Password prompts submit when you press **Enter** (in confirm mode, Enter moves from the first field to the confirmation field before submitting).

## CLI usage

```bash
foldervault toggle /path/to/Folder
foldervault encrypt /path/to/Folder
foldervault unlock /path/to/Folder
foldervault lock /path/to/Folder
```

Use disposable test data first and keep independent backups of important files.
