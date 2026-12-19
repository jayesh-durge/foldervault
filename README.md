# FolderVault 0.1.6

Nautilus right-click integration for gocryptfs folder vaults on Arch Linux.

## Dependencies

```bash
sudo pacman -S gocryptfs fuse3 python python-gobject gtk4 nautilus-python
```

## Install

```bash
chmod +x install.sh
./install.sh
nautilus -q
```

Then reopen Nautilus. Right-click a folder to encrypt it, unlock it, or lock it.

## How it works

- **Encrypt** (first time): right-click a folder → **Encrypt with FolderVault…**, set a password, and the folder is replaced in-place with its unlocked decrypted view. The encrypted data and vault metadata (`.foldervault.json`) live in a hidden sibling directory (`.<folder>.foldervault`).
- **Lock**: right-click the unlocked folder → **Lock with FolderVault**. No password is asked — FolderVault unmounts it and automatically restores the encrypted folder at the original path.
- **Unlock**: right-click the encrypted folder → **Unlock with FolderVault**, enter your password, and FolderVault automatically replaces it with the decrypted folder again (moving the encrypted data back into `.<folder>.foldervault`).

Use disposable test data first and keep independent backups of important files.
