"""Nautilus right-click integration for FolderVault."""
import os
import subprocess
from pathlib import Path
from gi.repository import Nautilus, GObject


class FolderVaultExtension(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        if len(files) != 1 or not files[0].is_directory():
            return []
        location = files[0].get_location()
        path = location.get_path() if location else None
        if not path:
            return []

        if path.endswith('-decrypted'):
            action, label, tip = ('lock', 'Lock with FolderVault',
                                  'Unmount and lock this encrypted folder')
        elif os.path.isfile(os.path.join(path, 'gocryptfs.conf')):
            action, label, tip = ('unlock', 'Unlock with FolderVault',
                                  'Mount this encrypted folder')
        else:
            action, label, tip = ('encrypt', 'Encrypt with FolderVault…',
                                  'Encrypt this folder with a password')

        item = Nautilus.MenuItem(
            name='FolderVault::' + action.title(), label=label, tip=tip
        )
        item.connect('activate', self._run, action, path)
        return [item]

    def _run(self, _item, action, path):
        # Nautilus is launched by the desktop session, whose PATH often omits
        # ~/.local/bin. Resolve the installed executable explicitly.
        executable = Path.home() / '.local' / 'bin' / 'foldervault'
        if not executable.is_file():
            executable = Path('/usr/bin/foldervault')
        if not executable.is_file():
            # Keep a diagnostic instead of silently failing from a menu click.
            cache = Path.home() / '.cache' / 'foldervault'
            cache.mkdir(parents=True, exist_ok=True)
            (cache / 'launcher.log').write_text(
                f'FolderVault executable not found. Expected {Path.home() / ".local/bin/foldervault"}\n'
            )
            return

        cache = Path.home() / '.cache' / 'foldervault'
        cache.mkdir(parents=True, exist_ok=True)
        log = open(cache / 'launcher.log', 'a', encoding='utf-8')
        log.write(f'\nLaunching: {action} {path!r}\n')
        log.flush()
        try:
            subprocess.Popen(
                [str(executable), action, path],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
                close_fds=True,
            )
        except Exception as exc:
            log.write(f'Launch failed: {exc!r}\n')
            log.flush()
            log.close()
