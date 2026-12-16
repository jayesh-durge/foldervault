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
  linux/install.sh           # Linux installer
  windows/install.ps1        # Windows installer
```

## Supported file managers

- **Linux**: Nautilus (GNOME Files), Dolphin (KDE Plasma 5 & 6), Nemo (Cinnamon), Caja (MATE), and Thunar (XFCE)
- **Windows**: File Explorer (Windows 10 & 11)

## Install on Linux

Dependencies (Arch Linux example — use your distro's equivalent packages):

```bash
sudo pacman -S gocryptfs fuse3 python python-gobject gtk4
# Optional per file manager: nautilus-python / dolphin / nemo-python / caja-python / thunar
```

If GTK4 bindings are not installed, FolderVault automatically falls back to Tkinter (`tk` / `python3-tk`).

```bash
chmod +x platforms/linux/install.sh
./platforms/linux/install.sh
```

Then restart your file manager:

- **Nautilus**: `nautilus -q`
- **Dolphin**: reopen Dolphin
- **Nemo**: `nemo -q`
- **Caja**: `caja -q`
- **Thunar**: `thunar -q`

## Install on Windows (File Explorer)

Requirements:
- Python 3 (with Tkinter, included by default)
- [cppcryptfs](https://github.com/bailey27/cppcryptfs) (`cppcryptfsctl.exe` on `PATH`) with Dokany or WinFsp

In PowerShell from this repository root (no Administrator rights required):

```powershell
.\platforms\windows\install.ps1
```

To remove the context menu and installed files:

```powershell
.\platforms\windows\install.ps1 -Uninstall
```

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
