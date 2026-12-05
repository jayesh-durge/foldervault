# FolderVault 0.1.4

FolderVault adds Nautilus right-click actions for encrypting, unlocking and locking folders using **gocryptfs** on Arch Linux.

## Install

```bash
sudo pacman -S gocryptfs fuse3 python python-gobject gtk4 nautilus-python
unzip FolderVault-0.1.3.zip
cd foldervault
chmod +x install.sh
./install.sh
nautilus -q
```

## Workflow

- Encrypt: right-click a normal folder → **Encrypt with FolderVault…** → set and confirm a password.
- Unlock: right-click the encrypted folder → **Unlock with FolderVault** → enter password.
- Lock: right-click the `FolderName-decrypted` mount → **Lock with FolderVault**.

The encrypted directory retains its original name. The decrypted mount is its sibling with `-decrypted` appended.

## Safety

This is an early prototype, not security-audited. Test with disposable data and maintain independent backups. Migration verifies file contents before removing the staged original. Current limitations include symlinks, special files, nested mount points, ACLs and extended attributes.

Passwords are passed to gocryptfs over an inherited file descriptor rather than command-line arguments or environment variables.


## Compact password prompt (0.1.4)

The password prompt is now a small, non-resizable GTK window with tighter spacing and a short instruction. It is modal within FolderVault. On Wayland/Hyprland, an application cannot universally force itself above every unrelated application; the compositor controls stacking.
