# FolderVault 0.1.5

GTK4 + gocryptfs folder encryption with Nautilus context-menu integration.

## Update

Extract the archive and run:

```bash
cd foldervault
chmod +x install.sh
./install.sh
nautilus -q
```

This release removes unsupported `Gtk.PasswordEntry.set_activates_default()` calls. The Continue button remains the explicit submit action.

Test with disposable folders first and keep backups of important data.
