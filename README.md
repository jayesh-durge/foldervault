<p align="center">
  <img src="assets/foldervault.svg" alt="FolderVault logo" width="112" />
</p>

# FolderVault

FolderVault is a cross-platform desktop and CLI utility for in-place folder encryption with right-click file-manager integration. On Linux it delegates encryption and mounting to **gocryptfs** and **FUSE**; on Windows it delegates to **cppcryptfs** and **Dokany**.

When a folder is encrypted, its ciphertext and `.foldervault.json` layout marker live in a hidden sibling directory (`.<folder>.foldervault`). While unlocked, the decrypted files are mounted directly at the original folder path. Locking unmounts the vault without asking for a password and restores the encrypted directory in-place.

## Features

### Implemented

- **In-place folder encryption** with SHA-256 manifest verification before deleting the staged plaintext copy.
- **Passwordless locking**: flushes writes, moves working directory off the mount point, retries transient busy unmounts, and atomically restores the encrypted folder.
- **In-place unlocking** with automatic rollback if mounting fails (including wrong passwords).
- **Per-folder cross-process locking** (`flock` on Linux, `msvcrt.locking` on Windows) so concurrent operations on the same folder are rejected cleanly.
- **Interrupted-restore recovery** when a lock is interrupted between moving the empty mount placeholder aside and restoring the hidden cipher directory.
- **Legacy format-1 migration** from older `<folder>-decrypted` layouts into the hidden sibling format.
- **Desktop file-manager integration**:
  - Linux: Nautilus (GNOME Files), Dolphin (KDE Plasma 5 & 6), Nemo (Cinnamon), Caja (MATE), and Thunar (XFCE).
  - Windows: File Explorer (Windows 10 & 11).
- **GTK4 password UI** on Linux with automatic **Tkinter** fallback (used by default on Windows and minimal Linux systems).
- **CLI interface** (`encrypt`, `unlock`, `lock`, `toggle`, `status`, `--version`).
- **Separate installers, dependency checkers, and `--verify` / `-Verify` self-checks** for Linux and Windows.

### Current Limitations

- **No symlinks or special files**: initial encryption rejects symlinks and non-regular files instead of following or silently skipping them.
- **No password-change command**: lock/unlock preserves the existing `gocryptfs.conf` untouched.
- **Partial crash recovery**: recovery covers interruption between the two restore renames; there is no durable journal covering arbitrary power loss during initial migration/copying.
- **Windows dependency installation is manual**: `scripts/windows/install_deps.ps1` is intentionally read-only and does not download or execute installers.
- **Platform verification scope**: unit tests mock Windows/cppcryptfs and file-manager APIs; real mounted lifecycle tests require `/dev/fuse` on Linux or cppcryptfs + Dokany on Windows.

## Requirements and Dependencies

### Linux

- **Python** 3.9+
- **gocryptfs**
- **fuse3** (or legacy `fusermount`) and `/dev/fuse`
- **GUI toolkit**: GTK4 Python bindings (preferred) or Tkinter fallback
- **Optional file-manager Python bindings** (only for the file manager you use):
  - Nautilus: `nautilus-python` (Arch/Fedora/Void) or `python3-nautilus` (Debian/Ubuntu/openSUSE)
  - Nemo: `nemo-python` (Arch/Fedora) or `python3-nemo` (Debian/Ubuntu)
  - Caja: `caja-python` (Arch) or `python3-caja` (Debian/Ubuntu/Fedora)
  - Dolphin and Thunar require no extra Python binding packages

On **Arch Linux**, install the core packages with:

```bash
sudo pacman -S --needed gocryptfs fuse3 python python-gobject gtk4
# Optional, depending on your file manager:
sudo pacman -S --needed nautilus-python   # GNOME Files
sudo pacman -S --needed nemo-python       # Cinnamon
sudo pacman -S --needed caja-python       # MATE
```

`scripts/linux/install_deps.sh` also supports `apt-get`, `dnf`, `zypper`, `xbps-install`, and `apk`.

### Windows

- **Windows 10 or 11**
- **Python 3.9+** from https://www.python.org/downloads/windows/
  - Check **Add python.exe to PATH** and **tcl/tk and IDLE** during setup.
- **cppcryptfs & cppcryptfsctl 1.4.5.1**: https://github.com/bailey27/cppcryptfs/releases/tag/v1.4.5.1
- **Dokany 2.3.1.1000**: https://github.com/dokan-dev/dokany/releases/tag/v2.3.1.1000 (restart Windows after installing)

## Installation

Clone the repository first:

```bash
git clone https://github.com/jayesh-durge/foldervault.git
cd foldervault
```

### Linux

Root wrappers `./install.sh` and `./uninstall.sh` forward to `scripts/linux/install.sh` and `scripts/linux/uninstall.sh`.

1. Install dependencies (optional if you already installed them manually):

   ```bash
   ./scripts/linux/install_deps.sh
   ```

2. Install FolderVault into `~/.local/bin` and `~/.local/lib/foldervault`, create the desktop entry, and configure detected file managers:

   ```bash
   ./install.sh --skip-deps
   ```

   Or run dependency setup and installation in one step:

   ```bash
   ./install.sh
   ```

Useful options:

```bash
./install.sh --dry-run     # Preview without modifying the system
./install.sh --skip-deps   # Skip scripts/linux/install_deps.sh
./install.sh --verify      # Verify an existing installation
```

Restart your file manager so it loads the new menu entry:

- Nautilus: `nautilus -q`
- Dolphin: close and reopen Dolphin
- Nemo: `nemo -q`
- Caja: `caja -q`
- Thunar: `thunar -q`

### Windows

If PowerShell blocks local scripts in the current session, allow them temporarily:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

If you extracted a `.zip` download instead of cloning, unblock the scripts first:

```powershell
Unblock-File .\install.ps1, .\uninstall.ps1, .\scripts\windows\*.ps1
```

1. Check required dependencies (read-only; downloads and installs nothing):

   ```powershell
   .\scripts\windows\install_deps.ps1
   ```

2. Install any missing dependencies listed by the check, then install FolderVault into `%LOCALAPPDATA%\FolderVault` and register the per-user File Explorer context menu:

   ```powershell
   .\install.ps1 -SkipDeps
   ```

Useful options:

```powershell
.\install.ps1 -DryRun      # Preview without modifying the system
.\install.ps1 -SkipDeps    # Skip scripts\windows\install_deps.ps1
.\install.ps1 -Verify      # Verify an existing installation
.\install.ps1 -Uninstall   # Remove the app and context menu
```

No Administrator privileges are required for registering FolderVault itself (only Dokany installation requires elevation).

## Running the Application

- **From your file manager**: right-click a folder and select the FolderVault action (on Windows 11, open **Show more options** or hold **Shift** while right-clicking).
  - Nautilus, Nemo, and Caja show state-specific **Lock Folder** / **Unlock Folder** labels.
  - Dolphin, Thunar, and Windows Explorer show **FolderVault (Lock / Unlock)**, which invokes `toggle`.
- **From a terminal**:

  ```bash
  foldervault toggle /path/to/Folder
  ```

  If `~/.local/bin` is not yet in your `PATH`, open a new shell or run `~/.local/bin/foldervault`.

## Usage Guide

### 1. Encrypt a folder (first time)

1. Right-click a regular folder (or run `foldervault encrypt /path/to/Folder`).
2. Enter and confirm a password (at least 8 characters; newlines and NUL characters are rejected).
3. FolderVault moves the folder to a temporary staging sibling (`.<folder>.foldervault-source-<pid>`), initializes and mounts a hidden vault (`.<folder>.foldervault`), copies files, verifies a SHA-256 manifest of every file and directory, removes the staging copy, and leaves the folder unlocked at its original path.

### 2. Lock an unlocked folder

Right-click the unlocked folder and choose **Lock Folder** (or run `foldervault lock /path/to/Folder`). No password is requested. FolderVault flushes pending writes, unmounts the vault, writes `"state": "locked"` to `.foldervault.json`, and moves the hidden cipher directory back to the original folder path.

### 3. Unlock a locked folder

Right-click the locked folder and choose **Unlock Folder** (or run `foldervault unlock /path/to/Folder`). Enter your password. FolderVault moves the cipher directory to `.<folder>.foldervault` and mounts the decrypted view at the original path. If mounting fails (for example, wrong password), it unmounts if needed and moves the cipher directory back.

### 4. Inspect state and CLI commands

```bash
foldervault status /path/to/Folder
foldervault encrypt /path/to/Folder
foldervault unlock /path/to/Folder
foldervault lock /path/to/Folder
foldervault toggle /path/to/Folder
foldervault --version
```

Possible `status` outputs: `normal`, `locked_inplace`, `unlocked_inplace`, `detached_locked`, `hidden_cipher_mounted`, `hidden_cipher_unmounted`, and `unlocked_legacy`.

Password prompts submit on **Enter** (in confirm mode, pressing Enter in the first field moves focus to the confirmation field before submitting).

On Windows, `cppcryptfs.exe --tray` is launched automatically if `cppcryptfsctl.exe` returns exit code `2` (tray service not yet running).

## Project Structure

```text
assets/
├── eye.svg                     # Password visibility toggle icon
├── foldervault.ico             # Windows application and context-menu icon
└── foldervault.svg             # Scalable application logo and dialog badge
foldervault/
├── __init__.py                 # Package metadata and version
├── __main__.py                 # `python -m foldervault` entry point
├── app.py                      # CLI argument parsing and action routing
├── backends.py                 # gocryptfs (Linux) and cppcryptfs (Windows) backends
├── core.py                     # Transactional encrypt/unlock/lock, validation, recovery
├── menu.py                     # Stdlib-only state detection and launcher for FM hooks
└── ui/
    ├── __init__.py
    ├── gtk.py                  # GTK4 password and message dialogs
    ├── theme.py                # Shared UI strings, palette, and asset lookup
    └── tk.py                   # Tkinter fallback dialogs
integrations/
├── caja/foldervault.py         # MATE Caja extension
├── dolphin/foldervault.desktop # KDE Dolphin service menu template
├── nautilus/foldervault.py     # GNOME Nautilus extension
├── nemo/foldervault.py         # Cinnamon Nemo extension
├── thunar/install_action.py    # XFCE Thunar uca.xml installer
└── windows-explorer/
    └── foldervault_launch.pyw  # Windowless pythonw.exe launcher with logging
scripts/
├── linux/
│   ├── install.sh              # Linux installer and --verify check
│   ├── install_deps.sh         # Multi-distro dependency installer
│   └── uninstall.sh            # Linux uninstaller
└── windows/
    ├── install.ps1             # Windows installer, -Verify, and -Uninstall
    └── install_deps.ps1        # Read-only Windows dependency checker
tests/
├── test_core.py                # Core lifecycle, recovery, locking, backend contract tests
├── test_integrations.py        # File-manager hooks, XML/desktop entries, installer tests
└── test_real_gocryptfs.py      # Real gocryptfs init and FUSE lifecycle tests
install.sh / uninstall.sh       # Root Linux convenience wrappers
install.ps1 / uninstall.ps1     # Root Windows convenience wrappers
pyproject.toml                  # Python packaging configuration
.github/workflows/ci.yml        # GitHub Actions unit, Linux container, and Windows checks
```

## Development and Building

Install the package locally (editable mode) or run directly from the repository root:

```bash
python3 -B -m foldervault --help
```

Run the test suite and static checks:

```bash
python3 -B -m unittest discover -s tests -v
python3 -B -m compileall -q foldervault integrations tests
bash -n install.sh uninstall.sh scripts/linux/install.sh scripts/linux/install_deps.sh scripts/linux/uninstall.sh
```

`tests/test_real_gocryptfs.py` runs real `gocryptfs -init` whenever `gocryptfs` is installed and runs the full mounted encrypt → lock → wrong password → unlock → relock cycle when `/dev/fuse` is usable.

To build a Python package distribution from `pyproject.toml`, use any PEP 517 build frontend (for example, `python3 -m build`). Note that desktop integration and `gocryptfs`/`cppcryptfs` still require the platform install scripts and external binaries.

## Security Considerations

- **Cryptographic boundary**: FolderVault does not implement custom cryptography. Key derivation, authentication, and file encryption are delegated to `gocryptfs` (Linux) or `cppcryptfs` (Windows).
- **Password transport**: Passwords are never passed via command-line arguments, environment variables, or marker files. On Linux they are sent over an inherited pipe file descriptor (`-passfile /proc/self/fd/<fd>`); on Windows they are written to `cppcryptfsctl.exe` stdin. Embedded `\n`, `\r`, and `\0` characters are rejected to prevent silent truncation.
- **Data while unlocked**: Decrypted files are mounted normally and accessible to the logged-in user and any process running under that user account. FolderVault protects data at rest, not against a compromised active session.
- **Marker and path safety**: `.foldervault.json` is treated as untrusted input. Both `core.py` and `menu.py` require a JSON object and validate `name` / `mountpoint` as single safe path components without separators or traversal segments.
- **Symlinks and private files**: Source symlinks are rejected during migration. Lock files (`0o600` with `O_NOFOLLOW` on POSIX, stored in a private per-user lock directory rather than beside your folders) and Linux launcher logs (`~/.cache/foldervault`, `0o700` dir / `0o600` file) avoid exposing metadata to other local users.
- **Independent backups**: No tool eliminates all risk of data loss from power failure, driver crashes, or forgotten passwords. Test with disposable folders first and keep independent backups of important data.

## Troubleshooting

- **`gocryptfs is not installed` (Linux)**: Run `./scripts/linux/install_deps.sh` or install `gocryptfs` and `fuse3` with your distribution's package manager.
- **File-manager menu does not appear (Linux)**: Ensure the matching Python binding package is installed (Nautilus/Nemo/Caja), run `./install.sh --verify`, and restart the file manager (`nautilus -q`, `nemo -q`, `caja -q`, `thunar -q`, or reopen Dolphin).
- **Folder fails to lock ("still mounted" / "busy")**: Close terminals, editors, and file-manager tabs positioned inside the folder and retry locking.
- **Interrupted lock or leftover `.<folder>.foldervault-empty-*` directory**: Run `foldervault lock /path/to/Folder` (or unlock directly). FolderVault automatically finishes the restore only when the destination is absent and never overwrites non-empty directories.
- **"Location is not available" when opening an unlocked folder (Windows)**:
  - Verify Dokany 2.3.x is installed and Windows was restarted afterward.
  - Keep vaults on a local NTFS volume (not FAT32/exFAT or cloud-synced placeholder folders).
  - Run `cppcryptfsctl.exe --list` to check for stale mounts and inspect `%LOCALAPPDATA%\FolderVault\launcher.log`.
- **Old `.foldervault-operation-<hash>.lock` files beside folders**: Earlier versions created empty sibling lock files beside encrypted folders. Newer versions store locks privately in `%LOCALAPPDATA%\FolderVault\locks` (Windows) or `$XDG_RUNTIME_DIR/foldervault/locks` / `~/.cache/foldervault/locks` (Linux). Any old sibling lock files left from earlier versions can be safely deleted when no FolderVault process is running.

## Uninstallation

Removing FolderVault deletes **only** the application files and file-manager integrations. It never deletes your encrypted vaults, `.foldervault.json` markers, or user data.

### Linux

```bash
./uninstall.sh
```

Logs in `~/.cache/foldervault` are preserved; delete that directory manually if desired.

### Windows

```powershell
.\uninstall.ps1
```

## Contributing

1. Fork the repository and create a branch from `main`.
2. Keep changes focused and add regression tests in `tests/` for behavioral or security fixes.
3. Run the unit tests, byte-compilation check, and shell syntax checks listed in [Development and Building](#development-and-building).
4. Open a pull request describing the change and how it was verified (note which platform checks could not be executed in your environment).

## License

MIT License. See [LICENSE](LICENSE) for full terms.
