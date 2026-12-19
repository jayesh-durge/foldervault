# FolderVault

Cross-platform in-place folder encryption with right-click file-manager integration, backed by **gocryptfs** on Linux and **cppcryptfs** (gocryptfs-compatible, via **Dokany**) on Windows.

## Supported file managers

- **Linux**: Nautilus (GNOME Files), Dolphin (KDE Plasma 5 & 6), Nemo (Cinnamon), Caja (MATE), and Thunar (XFCE)
- **Windows**: File Explorer (Windows 10 & 11)

## Install on Linux

The installer automatically detects your package manager (`pacman`, `apt-get`, `dnf`, `zypper`, `xbps-install`, or `apk`), installs any missing dependencies (`gocryptfs`, `fuse3`, Python 3, GTK4 bindings or Tkinter fallback, and Python bindings for detected file managers), updates `PATH` if needed, refreshes KDE's service-menu cache (`kbuildsycoca6`/`kbuildsycoca5`), and configures all supported file managers:

```bash
chmod +x scripts/linux/install.sh scripts/linux/install_deps.sh
./scripts/linux/install.sh
```

Useful flags:
- `./scripts/linux/install.sh --dry-run` — preview what would be installed without modifying the system.
- `./scripts/linux/install.sh --skip-deps` — skip automatic dependency installation.
- `./scripts/linux/install.sh --verify` — run the post-install pass/fail verification report standalone.
- `./scripts/linux/install_deps.sh` — run dependency setup standalone.

Then restart your file manager:

- **Nautilus**: `nautilus -q`
- **Dolphin**: reopen Dolphin
- **Nemo**: `nemo -q`
- **Caja**: `caja -q`
- **Thunar**: `thunar -q`

## Install on Windows (File Explorer)

The installer automatically runs `install_deps.ps1`, which installs any missing dependencies (**Python 3** with Tkinter, **Dokany**, and **cppcryptfs**) using `winget` (or `choco` / `scoop`), with an automatic **direct GitHub Releases fallback** for Dokany and cppcryptfs when a package manager is missing or unavailable:

```powershell
.\scripts\windows\install.ps1
```

Useful flags:
- `.\scripts\windows\install.ps1 -DryRun` — preview dependency commands without making changes.
- `.\scripts\windows\install.ps1 -SkipDeps` — skip automatic dependency installation.
- `.\scripts\windows\install.ps1 -Verify` — run the post-install pass/fail verification report standalone.
- `.\scripts\windows\install.ps1 -Uninstall` — remove the context menu and installed files.
- `.\scripts\windows\install_deps.ps1` — run dependency setup standalone.

Right-click any folder and choose **FolderVault (Encrypt / Lock / Unlock)** (on Windows 11, open **Show more options** or hold **Shift** while right-clicking).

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
