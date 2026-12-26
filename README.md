<div align="center">

<h1>
  <img src="assets/foldervault.svg" alt="FolderVault logo" width="44" height="44" align="absmiddle">
  &nbsp;FolderVault
</h1>

**Simple, in-place folder encryption right from your file manager.**<br>
Right-click any folder on **Linux** or **Windows** to lock and unlock it — powered by **gocryptfs** and **cppcryptfs**, with a unified UI across both platforms.

<br>

[![Release](https://img.shields.io/badge/release-v0.2.0-2563EB?style=flat-square)](https://github.com/jayesh-durge/foldervault/releases/latest)
[![CI](https://img.shields.io/github/actions/workflow/status/jayesh-durge/foldervault/ci.yml?branch=main&style=flat-square&logo=githubactions&logoColor=white&label=CI)](https://github.com/jayesh-durge/foldervault/actions/workflows/ci.yml)
![Platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20Windows-374151?style=flat-square)
![Python](https://img.shields.io/badge/python-3.9%2B-3776AB?style=flat-square&logo=python&logoColor=white)
[![License: MIT](https://img.shields.io/badge/license-MIT-16A34A?style=flat-square)](LICENSE)

<br>

<a href="https://github.com/jayesh-durge/foldervault/releases/latest">
  <img src="https://img.shields.io/badge/Download%20Latest%20Release-Linux%20%26%20Windows-2563EB?style=for-the-badge&logo=github&logoColor=white" alt="Download Latest Release">
</a>

<br>

[Screenshots](#-screenshots) · [Why FolderVault](#-why-foldervault) · [Features](#-features) · [How It Works](#-how-it-works) · [Download & Install](#-download--install) · [Security](#-security) · [CLI](#-cli-reference)

</div>

---

## 🎯 Why FolderVault?

> [!WARNING]
> **The Problem**<br>
> Encrypting a single folder on a desktop OS is usually inconvenient:
> - **Juggling two folders** — tools ask you to maintain separate ciphertext and mountpoint directories.
> - **Command-line friction** — remembering flags, mount paths, and unmount commands for everyday folders.
> - **Inconsistent across OSes** — completely different tools, prompts, and workflows between Linux and Windows.

> [!TIP]
> **The Solution**<br>
> **FolderVault makes folder encryption feel built into your OS.**
> - **True in-place workflow** — your folder stays at its exact original path whether locked or unlocked.
> - **Right-click simplicity** — integrated into Nautilus, Dolphin, Nemo, Caja, Thunar, and Windows File Explorer.
> - **Uniform experience** — matching prompts, modal popup dialogs, tooltips, and status messages across Linux (GTK4) and Windows (Tkinter).
> - **Proven cryptography** — zero custom crypto; delegates encryption and mounting to **gocryptfs** (Linux) and **cppcryptfs** (Windows).

---

## 📸 Screenshots

FolderVault uses a single, consistent dialog design across **Linux (GTK4)** and **Windows (Tkinter)** — identical layout, prompts, icons, and confirmation popups on both platforms.

| 1. Encrypt Folder Setup | 2. Encrypted Confirmation |
| :---: | :---: |
| <img src="docs/screenshots/01-encrypt-folder-dialog.jpg" alt="Encrypt folder password setup dialog" width="420"> | <img src="docs/screenshots/02-encrypted-confirmation-popup.jpg" alt="Encrypted and unlocked confirmation popup" width="420"> |
| <sub>Create and confirm a password (8+ characters) with visibility toggles.</sub> | <sub>Confirmation shown once encryption finishes and the vault is ready.</sub> |

| 3. Unlock Password Prompt | 4. Unlocked Confirmation |
| :---: | :---: |
| <img src="docs/screenshots/03-unlock-folder-dialog.jpg" alt="Unlock folder password prompt dialog" width="420"> | <img src="docs/screenshots/04-unlocked-confirmation-popup.jpg" alt="Unlocked confirmation popup" width="420"> |
| <sub>Enter your vault password to mount files back at the original path.</sub> | <sub>Confirmation shown when the decrypted folder is mounted in-place.</sub> |

---

## ✨ Features

| Feature | What it does |
|---|---|
| **In-place encryption** | Migrates files into a hidden sibling cipher directory (`.<folder>.foldervault`) and verifies a **SHA-256 manifest** before removing the staged plaintext copy. |
| **Passwordless locking** | Flushes pending writes, moves off the mount point, retries transient busy unmounts, and restores the encrypted directory in-place. |
| **Safe unlock & rollback** | Mounts decrypted content at the original path; if mounting fails (including wrong passwords), rolls back and restores the locked directory. |
| **Cross-process locking** | Private per-user lock files (`flock` on Linux, `msvcrt.locking` on Windows) prevent concurrent operations on the same folder. |
| **Crash-safe restore recovery** | Recovers cleanly if a lock is interrupted between the two restore renames; never overwrites non-empty destinations. |
| **Legacy migration** | Seamlessly upgrades older format-1 `<folder>-decrypted` layouts into the hidden sibling format. |
| **Cross-OS uniform UI** | Shared `theme.py` keeps prompts, confirmation popups, tooltips, and status text aligned between **GTK4** and **Tkinter**. |
| **Self-verifying installers** | Dedicated Linux (`--verify`) and Windows (`-Verify`) installers check dependencies, package files, assets, and menu hooks. |

---

## 🖥 Supported Platforms & File Managers

| Platform | File Manager | Menu Label | GUI Toolkit | Encryption Engine |
|---|---|---|---|---|
| **Linux** | Nautilus (GNOME Files) | `Lock Folder` / `Unlock Folder` | GTK4 *(Tkinter fallback)* | `gocryptfs` + `fuse3` |
| **Linux** | Nemo (Cinnamon) | `Lock Folder` / `Unlock Folder` | GTK4 *(Tkinter fallback)* | `gocryptfs` + `fuse3` |
| **Linux** | Caja (MATE) | `Lock Folder` / `Unlock Folder` | GTK4 *(Tkinter fallback)* | `gocryptfs` + `fuse3` |
| **Linux** | Dolphin (KDE Plasma 5 & 6) | `FolderVault (Lock / Unlock)` | GTK4 *(Tkinter fallback)* | `gocryptfs` + `fuse3` |
| **Linux** | Thunar (XFCE) | `FolderVault (Lock / Unlock)` | GTK4 *(Tkinter fallback)* | `gocryptfs` + `fuse3` |
| **Windows 10 / 11** | File Explorer | `FolderVault (Lock / Unlock)` | Tkinter | `cppcryptfs` + `Dokany` |

---

## 🔄 How It Works

```mermaid
flowchart LR
    A["📂 Docs/<br/>(normal folder)"] -->|"Encrypt + password<br/>(SHA-256 verified)"| B["🔓 Docs/ (mounted plaintext)<br/>+ .Docs.foldervault/ (hidden cipher)"]
    B -->|"Lock (no password)"| C["🔒 Docs/<br/>(ciphertext in-place)"]
    C -->|"Unlock + password"| B
```

1. **Encrypt** — moves the folder to a temporary staging sibling (`.<folder>.foldervault-source-<pid>`), initializes and mounts `.<folder>.foldervault`, copies files, verifies a SHA-256 manifest of every file and directory, removes the staging copy, and leaves the folder unlocked at its original path.
2. **Lock** — flushes writes, unmounts the vault, marks `.foldervault.json` as `"locked"`, and moves the hidden cipher directory back to the original folder path. No password is requested.
3. **Unlock** — moves the cipher directory back to `.<folder>.foldervault` and mounts the decrypted view at the original path. Any mount failure rolls back automatically.

---

## 📦 Download & Install

> [!NOTE]
> **All downloads, prerequisites, and step-by-step setup instructions live on the Releases page** to keep them in one up-to-date place:
>
> [![Open Releases](https://img.shields.io/badge/Go%20to%20Releases-v0.2.0%20Downloads%20%26%20Setup-2563EB?style=for-the-badge&logo=github&logoColor=white)](https://github.com/jayesh-durge/foldervault/releases/latest)
>
> On the release page you'll find:
> - **Separate OS-specific archives** — Linux (`.zip`) and Windows (`.zip`) containing only the files and integrations for that platform.
> - **Step-by-step install, verify, and uninstall commands** for Linux (`install.sh`) and Windows (`install.ps1`).
> - **Required dependencies & official links** (automatic on Linux; one-time prerequisite list on Windows).
> - **SHA-256 checksums** (`SHA256SUMS.txt`) to verify your download.

<details>
<summary><b>Build or install from source (developers)</b></summary>

```bash
git clone https://github.com/jayesh-durge/foldervault.git
cd foldervault

./install.sh          # Linux (supports --dry-run, --skip-deps, --verify)
# or: .\install.ps1   # Windows PowerShell (supports -DryRun, -SkipDeps, -Verify, -Uninstall)
```

To remove FolderVault later without touching any encrypted folders, run `./uninstall.sh` (Linux) or `.\uninstall.ps1` (Windows).

</details>

---

## 💻 CLI Reference

```bash
foldervault encrypt /path/to/Folder   # Encrypt and leave unlocked
foldervault unlock  /path/to/Folder   # Unlock in-place
foldervault lock    /path/to/Folder   # Lock without asking for a password
foldervault toggle  /path/to/Folder   # Encrypt / unlock / lock based on state
foldervault status  /path/to/Folder   # Print detected folder state
foldervault --version                 # Print version
```

**Possible `status` outputs:**<br>
`normal` · `locked_inplace` · `unlocked_inplace` · `detached_locked` · `hidden_cipher_mounted` · `hidden_cipher_unmounted` · `unlocked_legacy`

> Password prompts submit on **Enter** (in confirm mode, Enter moves focus from the first field to the confirmation field before submitting). Passwords must be at least 8 characters and cannot contain newlines or NUL bytes.

---

## 🛡 Security

| Area | Design |
|---|---|
| **No custom crypto** | Key derivation, authentication, and file encryption are delegated entirely to `gocryptfs` (Linux) and `cppcryptfs` (Windows). |
| **Safe password transport** | Never placed in argv, environment variables, or marker files. Linux uses an inherited pipe FD (`-passfile /proc/self/fd/<fd>`); Windows writes to `cppcryptfsctl.exe` stdin. |
| **Untrusted marker handling** | `.foldervault.json` is strictly validated as a JSON object with single safe path components (no separators or traversal segments). |
| **Symlink & path guards** | Symlinks and special files are rejected during initial encryption; broken symlinks block restore/recovery. |
| **Private locks & logs** | Operation locks (`0o600`, `O_NOFOLLOW` on POSIX) live in private per-user directories (`$XDG_RUNTIME_DIR/foldervault/locks` or `~/.cache/foldervault/locks` on Linux; `%LOCALAPPDATA%\FolderVault\locks` on Windows), never beside your vaults. |
| **Session boundary** | Unlocked files are accessible to your active user account. FolderVault protects data **at rest**, not against a compromised unlocked session. |

> [!CAUTION]
> No encryption tool eliminates all risk of data loss from hardware failure, driver crashes, or forgotten passwords. Always test on disposable folders first and maintain independent backups of important data.

---

## 🗂 Project Structure

<details>
<summary><b>Expand directory tree</b></summary>

```text
assets/
├── eye.svg                     # Password visibility toggle icon
├── foldervault.ico             # Windows application and context-menu icon
└── foldervault.svg             # Scalable application logo and dialog badge
docs/
└── screenshots/                # Standard UI showcase screenshots
    ├── 01-encrypt-folder-dialog.jpg
    ├── 02-encrypted-confirmation-popup.jpg
    ├── 03-unlock-folder-dialog.jpg
    └── 04-unlocked-confirmation-popup.jpg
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
    ├── theme.py                # Shared UI strings, palette, SVG helper, and asset lookup
    └── tk.py                   # Tkinter dialogs (Windows default + Linux fallback)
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

</details>

---

## ⚠ Current Limitations

- **No symlinks or special files** during initial encryption (rejected rather than followed or silently skipped).
- **No password-change command** — lock/unlock preserves the existing `gocryptfs.conf` untouched.
- **Partial crash recovery** — handles interruptions between the two restore renames; there is no durable journal for arbitrary power loss mid-copy.
- **Manual Windows prerequisite setup** — `install_deps.ps1` reports missing tools rather than downloading installers.
- **No standalone `.exe`** — Windows installs via `install.ps1` with Python, cppcryptfs, and Dokany.

---

## 🔧 Troubleshooting

<details>
<summary><b>Common fixes (Linux & Windows)</b></summary>

- **`gocryptfs is not installed` (Linux):** Run `./scripts/linux/install_deps.sh` or install `gocryptfs` and `fuse3` with your distro's package manager.
- **File-manager menu missing (Linux):** Ensure the Python binding package for Nautilus/Nemo/Caja is installed, run `./install.sh --verify`, and restart the file manager (`nautilus -q`, `nemo -q`, `caja -q`, `thunar -q`, or reopen Dolphin).
- **Folder fails to lock ("still mounted" / "busy"):** Close terminals, editors, and file-manager tabs positioned inside the folder, then retry.
- **Interrupted lock or leftover `.<folder>.foldervault-empty-*` directory:** Run `foldervault lock /path/to/Folder` (or unlock directly). FolderVault completes recovery only when the destination is absent and never overwrites non-empty directories.
- **"Location is not available" when opening an unlocked folder (Windows):**
  - Confirm Dokany 2.3.x is installed and Windows was restarted afterward.
  - Keep vaults on a local NTFS volume (avoid FAT32/exFAT or cloud-synced placeholder folders).
  - Run `cppcryptfsctl.exe --list` to check for stale mounts and inspect `%LOCALAPPDATA%\FolderVault\launcher.log`.
- **Old `.foldervault-operation-<hash>.lock` files beside folders:** Safe to delete when no FolderVault process is running; newer versions store locks in private per-user directories.

</details>

---

## 🧪 Development & Contributing

<details>
<summary><b>Testing, CI & PR guidelines</b></summary>

Run the full test suite and static checks locally:

```bash
python3 -B -m unittest discover -s tests -v
python3 -B -m compileall -q foldervault integrations tests
bash -n install.sh uninstall.sh scripts/linux/install.sh scripts/linux/install_deps.sh scripts/linux/uninstall.sh
```

`tests/test_real_gocryptfs.py` runs real `gocryptfs -init` whenever `gocryptfs` is installed and executes the full mounted encrypt → lock → wrong password → unlock → relock cycle when `/dev/fuse` is available.

**CI coverage** (`.github/workflows/ci.yml`): Unit tests & static checks (Ubuntu) · Windows install/verify/tests · Clean container installs on **Arch Linux**, **Ubuntu 24.04**, **Fedora**, **openSUSE Tumbleweed**, and **Alpine**.

**Contributing:**
1. Fork the repo and branch from `main`.
2. Keep changes focused and add regression tests in `tests/`.
3. Run the checks above and note any platform checks you could not run locally in your PR description.

</details>

---

<div align="center">

**License:** [MIT License](LICENSE) · Copyright © 2026 FolderVault contributors

</div>
