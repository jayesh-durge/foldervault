"""Shared stdlib-only menu detection and launcher helpers for file managers."""
import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlparse

CONFIG = 'gocryptfs.conf'
MARKER = '.foldervault.json'
HIDDEN_SUFFIX = '.foldervault'
LEGACY_SUFFIX = '-decrypted'


def _is_safe_component_name(value) -> bool:
    return (
        isinstance(value, str)
        and value not in ('', '.', '..')
        and os.path.basename(value) == value
        and '/' not in value
        and '\\' not in value
        and '\0' not in value
    )


def _normalize_path(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith('file://'):
        parsed = urlparse(raw)
        if parsed.netloc not in ('', 'localhost'):
            return ''
        path_str = unquote(parsed.path)
        if os.name == 'nt' and path_str.startswith('/') and len(path_str) > 2 and path_str[2] == ':':
            path_str = path_str[1:]
        raw = path_str
    return os.path.normpath(os.path.abspath(os.path.expanduser(raw)))


def _is_mountpoint(path: str) -> bool:
    try:
        if os.path.ismount(path):
            return True
    except OSError:
        pass
    mountinfo = '/proc/self/mountinfo'
    if os.path.isfile(mountinfo):
        targets = {os.path.normpath(path)}
        try:
            targets.add(os.path.normpath(os.path.realpath(path)))
        except OSError:
            pass
        try:
            with open(mountinfo, encoding='utf-8', errors='replace') as f:
                for line in f:
                    parts = line.split(' ')
                    if len(parts) > 4:
                        mp = (
                            parts[4]
                            .replace('\\040', ' ')
                            .replace('\\011', '\t')
                            .replace('\\012', '\n')
                            .replace('\\134', '\\')
                        )
                        if mp in targets:
                            return True
        except OSError:
            pass
    return False


def is_vault_cipher(path: str) -> bool:
    cfg = os.path.join(path, CONFIG)
    return (
        os.path.isdir(path)
        and not os.path.islink(path)
        and os.path.isfile(cfg)
        and not os.path.islink(cfg)
    )


def hidden_cipher_for(path: str) -> str:
    parent, name = os.path.split(os.path.normpath(path))
    return os.path.join(parent, f'.{name}{HIDDEN_SUFFIX}')


def read_marker(cipher: str):
    marker = os.path.join(cipher, MARKER)
    if not os.path.isfile(marker) or os.path.islink(marker):
        return None
    try:
        with open(marker, encoding='utf-8') as f:
            data = json.load(f)
            return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def is_hidden_cipher_name(name: str) -> bool:
    return name.startswith('.') and name.endswith(HIDDEN_SUFFIX) and len(name) > 1 + len(HIDDEN_SUFFIX)


def plain_for_hidden_cipher(hidden: str) -> str:
    parent, name = os.path.split(os.path.normpath(hidden))
    plain_name = name[1:-len(HIDDEN_SUFFIX)]
    marker = read_marker(hidden)
    marked_name = marker.get('name') if marker else None
    if _is_safe_component_name(marked_name):
        plain_name = marked_name
    return os.path.join(parent, plain_name)


def get_menu_actions(path: str):
    """Return list of (action, label, tip) tuples for a directory path."""
    norm = _normalize_path(path)
    if not norm:
        return []
    name = os.path.basename(norm)
    hidden = hidden_cipher_for(norm)

    if is_hidden_cipher_name(name) and is_vault_cipher(norm):
        plain = plain_for_hidden_cipher(norm)
        if _is_mountpoint(plain):
            return [('lock', 'Lock Folder', 'Lock this folder without asking for your password')]
        return [('unlock', 'Unlock Folder', 'Unlock this folder with your password')]
    if is_vault_cipher(norm):
        return [('unlock', 'Unlock Folder', 'Unlock this folder with your password')]
    if is_vault_cipher(hidden):
        if _is_mountpoint(norm):
            return [('lock', 'Lock Folder', 'Lock this folder without asking for your password')]
        return [
            ('unlock', 'Unlock Folder', 'Unlock this folder with your password'),
            ('lock', 'Lock Folder', 'Lock this folder without asking for your password'),
        ]
    if norm.endswith(LEGACY_SUFFIX) and is_vault_cipher(norm[:-len(LEGACY_SUFFIX)]):
        return [('lock', 'Lock Folder', 'Lock this folder without asking for your password')]
    return [('encrypt', 'Lock Folder', 'Set a password and protect this folder')]


def _open_private_log(log_path: Path):
    flags = os.O_CREAT | os.O_APPEND | os.O_WRONLY | getattr(os, 'O_NOFOLLOW', 0)
    fd = os.open(log_path, flags, 0o600)
    return os.fdopen(fd, 'a', encoding='utf-8')


def launch_action(action: str, path: str):
    """Launch the FolderVault CLI/GUI executable detached from the file manager."""
    norm = _normalize_path(path)
    if not norm:
        return
    executable = Path.home() / '.local' / 'bin' / 'foldervault'
    if not executable.is_file():
        executable = Path('/usr/bin/foldervault')
    if not executable.is_file():
        found = shutil.which('foldervault')
        if found:
            executable = Path(found)

    cache = Path.home() / '.cache' / 'foldervault'
    cache.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(cache, 0o700)
    except OSError:
        pass
    log_path = cache / 'launcher.log'

    if not executable.is_file():
        try:
            with _open_private_log(log_path) as log:
                log.write(
                    f'FolderVault executable not found. Expected {Path.home() / ".local/bin/foldervault"}\n'
                )
        except OSError:
            pass
        return

    with _open_private_log(log_path) as log:
        log.write(f'\nLaunching: {action} {norm!r}\n')
        log.flush()
        try:
            subprocess.Popen(
                [str(executable), action, norm],
                cwd=os.path.dirname(norm) or None,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                start_new_session=True,
                close_fds=True,
            )
        except Exception as exc:
            log.write(f'Launch failed: {exc!r}\n')
            log.flush()
