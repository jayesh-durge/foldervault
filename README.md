# FolderVault (early prototype)

FolderVault adds Nautilus right-click actions for encrypting, unlocking and locking folders using **gocryptfs**. It is designed for Arch Linux and GTK4.

## Install

```bash
sudo pacman -S gocryptfs fuse3 python python-gobject gtk4 nautilus-python
chmod +x install.sh
./install.sh
```

Make sure `~/.local/bin` is in your PATH, then restart Nautilus:

```bash
nautilus -q
```

Open Nautilus again and right-click a directory.

## Workflow

- Encrypt: right-click a normal folder → **Encrypt with FolderVault…** → set and confirm a password.
- Unlock: right-click the encrypted folder → **Unlock with FolderVault** → enter password.
- Lock: right-click the `FolderName-decrypted` mount → **Lock with FolderVault**.

The encrypted directory retains its original name. The decrypted mount is its sibling with `-decrypted` appended.

## Safety notes

- Migration first renames the source to a hidden staging directory, initializes gocryptfs, copies data into the mounted view, and compares SHA-256 file manifests. The staged original is removed only after verification and successful unmount.
- If migration fails before the staged source is removed, FolderVault attempts to restore the original directory.
- Symlinks and special files are deliberately rejected in this first version rather than silently mishandled.
- Keep an independent backup. A successful hash comparison is not a substitute for a backup.
- Do not delete or rename the encrypted folder while it is unlocked.
- Passwords are passed to gocryptfs using an inherited file descriptor, not command-line arguments or environment variables.

## Current limitations / before daily use

This is an initial prototype, not a security-audited product. The Nautilus extension uses the Nautilus Python extension API; availability and ABI depend on the installed Nautilus build. The GTK4 password dialog is launched as a separate process. Locking fails safely if a process is using files in the mount. The first release does not support nested mount points, symlinks, ACL/xattr preservation, or special files. Validate it on disposable test data before using important folders.

## Manual commands

```bash
foldervault encrypt /path/to/Folder
foldervault unlock /path/to/Folder
foldervault lock /path/to/Folder-decrypted
```
