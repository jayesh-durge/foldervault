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

Then reopen Nautilus. Right-click a folder to encrypt it, or a vault/decrypted folder to unlock/lock it.

Use disposable test data first and keep independent backups of important files.
