"""Nautilus right-click integration for FolderVault."""
import json
import os
import subprocess
from pathlib import Path
from gi.repository import Nautilus, GObject

CONFIG = 'gocryptfs.conf'
MARKER = '.foldervault.json'
HIDDEN_SUFFIX = '.foldervault'
LEGACY_SUFFIX = '-decrypted'


def _is_vault_cipher(path: str) -> bool:
    return os.path.isdir(path) and not os.path.islink(path) and os.path.isfile(os.path.join(path, CONFIG))


def _hidden_cipher_for(path: str) -> str:
    parent, name = os.path.split(os.path.normpath(path))
    return os.path.join(parent, f'.{name}{HIDDEN_SUFFIX}')


def _read_marker(cipher: str):
    marker = os.path.join(cipher, MARKER)
    if not os.path.isfile(marker):
        return None
    try:
        with open(marker, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return None


def _is_hidden_cipher_name(name: str) -> bool:
    return name.startswith('.') and name.endswith(HIDDEN_SUFFIX) and len(name) > 1 + len(HIDDEN_SUFFIX)


def _plain_for_hidden_cipher(hidden: str) -> str:
    parent, name = os.path.split(os.path.normpath(hidden))
    plain_name = name[1:-len(HIDDEN_SUFFIX)]
    marker = _read_marker(hidden)
    if marker and marker.get('name'):
        plain_name = marker['name']
    return os.path.join(parent, plain_name)


class FolderVaultExtension(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, files):
        if len(files) != 1 or not files[0].is_directory():
            return []
        location = files[0].get_location()
        path = location.get_path() if location else None
        if not path:
            return []

        norm = os.path.normpath(path)
        name = os.path.basename(norm)
        hidden = _hidden_cipher_for(norm)

        items = []
        if _is_hidden_cipher_name(name) and _is_vault_cipher(norm):
            plain = _plain_for_hidden_cipher(norm)
            if os.path.ismount(plain):
                actions = [('lock', 'Lock with FolderVault', 'Lock and hide the decrypted folder')]
            else:
                actions = [('unlock', 'Unlock with FolderVault', 'Decrypt and show this folder')]
        elif _is_vault_cipher(norm):
            actions = [('unlock', 'Unlock with FolderVault', 'Decrypt and replace with unlocked folder')]
        elif _is_vault_cipher(hidden):
            if os.path.ismount(norm):
                actions = [('lock', 'Lock with FolderVault', 'Lock this folder without asking for password')]
            else:
                actions = [
                    ('unlock', 'Unlock with FolderVault', 'Decrypt and show this folder'),
                    ('lock', 'Lock with FolderVault', 'Restore locked folder without asking for password'),
                ]
        elif norm.endswith(LEGACY_SUFFIX) and _is_vault_cipher(norm[:-len(LEGACY_SUFFIX)]):
            actions = [('lock', 'Lock with FolderVault', 'Unmount and lock this encrypted folder')]
        else:
            actions = [('encrypt', 'Encrypt with FolderVault…', 'Encrypt this folder with a password')]

        for action, label, tip in actions:
            item = Nautilus.MenuItem(
                name='FolderVault::' + action.title(), label=label, tip=tip
            )
            item.connect('activate', self._run, action, norm)
            items.append(item)
        return items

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
