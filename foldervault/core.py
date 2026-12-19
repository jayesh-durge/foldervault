"""Transactional in-place vault operations for FolderVault."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

from .backends import (
    IS_WINDOWS,
    VaultError,
    engine_init,
    engine_mount,
    engine_sync,
    engine_unmount,
    find_engine,
    is_mountpoint,
    rename_with_retry,
    rmtree_force,
    set_hidden,
)

CONFIG = 'gocryptfs.conf'
MARKER = '.foldervault.json'
HIDDEN_SUFFIX = '.foldervault'
LEGACY_SUFFIX = '-decrypted'


def normalize_input_path(raw: str) -> Path:
    """Convert a raw filesystem path or file:// URI into an absolute Path."""
    raw = raw.strip()
    if raw.startswith('file://'):
        parsed = urlparse(raw)
        path_str = unquote(parsed.path)
        if IS_WINDOWS and path_str.startswith('/') and len(path_str) > 2 and path_str[2] == ':':
            path_str = path_str[1:]
        raw = path_str
    # Guard against Windows Explorer quoting quirk when passing drive roots like "D:\".
    if IS_WINDOWS and len(raw) >= 3 and raw[1:3] == ':\\' and raw.endswith('"'):
        raw = raw[:-1]
    return Path(raw).expanduser().absolute()


def vault_marker(cipher: Path) -> Path:
    return cipher / MARKER


def hidden_cipher_for(folder: Path) -> Path:
    return folder.with_name(f'.{folder.name}{HIDDEN_SUFFIX}')


def is_hidden_cipher_name(name: str) -> bool:
    return name.startswith('.') and name.endswith(HIDDEN_SUFFIX) and len(name) > 1 + len(HIDDEN_SUFFIX)


def is_vault_cipher(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink() and (path / CONFIG).is_file()


def read_marker(cipher: Path) -> dict | None:
    p = vault_marker(cipher)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except Exception:
        return None


def plain_for_hidden_cipher(hidden: Path) -> Path | None:
    if not is_hidden_cipher_name(hidden.name):
        return None
    name = hidden.name[1:-len(HIDDEN_SUFFIX)]
    marker = read_marker(hidden)
    if marker and marker.get('name'):
        name = marker['name']
    return hidden.with_name(name)


def find_cipher_for_plain(plain: Path) -> Path | None:
    plain = plain.absolute()
    hidden = hidden_cipher_for(plain)
    if is_vault_cipher(hidden):
        return hidden
    if plain.name.endswith(LEGACY_SUFFIX):
        cipher = plain.with_name(plain.name[:-len(LEGACY_SUFFIX)])
        m = read_marker(cipher) if is_vault_cipher(cipher) else None
        if m and Path(m.get('mountpoint', '')).name == plain.name:
            return cipher
    return None


def get_folder_state(path: str | Path) -> str:
    """Return the FolderVault state for a directory path."""
    p = normalize_input_path(str(path))
    if is_hidden_cipher_name(p.name) and is_vault_cipher(p):
        plain = plain_for_hidden_cipher(p)
        if plain and is_mountpoint(plain):
            return 'hidden_cipher_mounted'
        return 'hidden_cipher_unmounted'
    if is_vault_cipher(p):
        return 'locked_inplace'
    hidden = hidden_cipher_for(p)
    if is_vault_cipher(hidden):
        if is_mountpoint(p):
            return 'unlocked_inplace'
        return 'detached_locked'
    if p.name.endswith(LEGACY_SUFFIX):
        cipher = p.with_name(p.name[:-len(LEGACY_SUFFIX)])
        m = read_marker(cipher) if is_vault_cipher(cipher) else None
        if m and Path(m.get('mountpoint', '')).name == p.name:
            return 'unlocked_legacy'
    return 'normal'


def _walk_manifest(root: Path):
    """Build a deterministic SHA-256 manifest of regular files and directories."""
    result = []
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs.sort()
        files.sort()
        bp = Path(base)
        for name in dirs:
            p = bp / name
            if p.is_symlink():
                raise VaultError(f'Symlinks are not supported in migration: {p}')
            result.append(('d', p.relative_to(root).as_posix(), 0, 0))
        for name in files:
            p = bp / name
            if p.is_symlink():
                raise VaultError(f'Symlinks are not supported in migration: {p}')
            if not p.is_file():
                raise VaultError(f'Unsupported special file: {p}')
            h = hashlib.sha256()
            with p.open('rb') as f:
                for chunk in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(chunk)
            st = p.stat()
            result.append(('f', p.relative_to(root).as_posix(), st.st_size, h.hexdigest()))
    return sorted(result)


def _copy_contents(src: Path, dst: Path) -> None:
    for item in src.iterdir():
        target = dst / item.name
        if item.is_symlink():
            raise VaultError(f'Symlinks are not supported: {item}')
        if item.is_dir():
            shutil.copytree(item, target, symlinks=False, copy_function=shutil.copy2)
        elif item.is_file():
            shutil.copy2(item, target)
        else:
            raise VaultError(f'Unsupported special file: {item}')


def _write_marker(cipher: Path, name: str, *, state: str = 'locked') -> None:
    existing = read_marker(cipher) or {}
    data = {
        'format': 2,
        'name': name,
        'mountpoint': name,
        'state': state,
        'created': existing.get('created', int(time.time())),
        'engine': 'gocryptfs',
    }
    p = vault_marker(cipher)
    fd, tmp = tempfile.mkstemp(prefix='.foldervault-', dir=cipher)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(data, f)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, p)
        set_hidden(p)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def _restore_cipher_in_place(plain: Path, hidden: Path) -> None:
    """Replace an empty unmounted directory at `plain` with `hidden` atomically."""
    if is_mountpoint(plain):
        raise VaultError('Cannot lock while folder is still mounted.')
    if plain.exists():
        if not plain.is_dir() or plain.is_symlink():
            raise VaultError(f'Mount path is not a regular directory: {plain}')
        try:
            entries = list(plain.iterdir())
        except OSError as exc:
            raise VaultError(
                f'Cannot inspect mount directory ({exc}). Close programs using this folder and try again.'
            ) from exc
        if entries:
            raise VaultError(
                f'Folder is not empty while unmounted: {plain}. Move those files out before locking.'
            )

    _write_marker(hidden, plain.name, state='locked')
    if plain.exists():
        temp_empty = plain.with_name(f'.{plain.name}.foldervault-empty-{os.getpid()}')
        if temp_empty.exists():
            raise VaultError(f'Temporary path already exists: {temp_empty}')
        rename_with_retry(plain, temp_empty)
        set_hidden(temp_empty)
        try:
            rename_with_retry(hidden, plain)
        except Exception:
            if not plain.exists() and temp_empty.exists():
                rename_with_retry(temp_empty, plain)
            raise
        temp_empty.rmdir()
    else:
        rename_with_retry(hidden, plain)


def encrypt_folder(source: str, password: str, *, keep_unlocked: bool = True) -> dict:
    """Encrypt `source` in-place using a hidden backing vault and SHA-256 verification."""
    src = normalize_input_path(source)
    if not src.is_dir() or src.is_symlink():
        raise VaultError('Select a real directory, not a symlink.')
    if src == src.parent:
        raise VaultError('Cannot encrypt a filesystem root or drive root directory.')
    if not password or len(password) < 8:
        raise VaultError('Use a password of at least 8 characters.')
    find_engine()
    if is_mountpoint(src):
        raise VaultError('The selected folder is already a mount point.')
    if get_folder_state(src) != 'normal':
        raise VaultError('This folder is already managed by FolderVault.')

    hidden = hidden_cipher_for(src)
    if hidden.exists():
        raise VaultError(f'Hidden vault path already exists: {hidden}')
    staging = src.parent / f'.{src.name}.foldervault-source-{os.getpid()}'
    if staging.exists():
        raise VaultError(f'Temporary path already exists: {staging}')

    original_manifest = _walk_manifest(src)
    moved = hidden_created = mount_created = mounted = False
    try:
        rename_with_retry(src, staging)
        moved = True
        set_hidden(staging)
        hidden.mkdir(mode=0o700)
        hidden_created = True
        set_hidden(hidden)
        engine_init(hidden, password)
        src.mkdir(mode=0o700)
        mount_created = True
        engine_mount(hidden, src, password)
        mounted = True
        _copy_contents(staging, src)
        if _walk_manifest(src) != original_manifest:
            raise VaultError(
                'Verification failed: decrypted copy does not match the original. '
                'Original data has been preserved for rollback.'
            )
        _write_marker(hidden, src.name, state='unlocked' if keep_unlocked else 'locked')
        engine_sync(src)
        engine_sync(hidden)
        engine_unmount(src)
        mounted = False
        if not (hidden / CONFIG).is_file():
            raise VaultError('Verification failed: gocryptfs config is missing.')
        rmtree_force(staging)
        if keep_unlocked:
            engine_mount(hidden, src, password)
            mounted = True
        else:
            _restore_cipher_in_place(src, hidden)
        return {'cipher': str(hidden if mounted else src), 'plain': str(src), 'unlocked': mounted}
    except Exception:
        if mounted and src.exists():
            try:
                engine_unmount(src, check=False)
            except Exception:
                pass
        if moved and staging.exists():
            if hidden_created and hidden.exists():
                rmtree_force(hidden)
            if mount_created and src.exists() and not is_mountpoint(src):
                rmtree_force(src)
            if not src.exists():
                rename_with_retry(staging, src)
        elif hidden.exists() and not is_mountpoint(src):
            try:
                _write_marker(hidden, src.name, state='locked')
            except Exception:
                pass
        raise


def unlock_folder(cipher_path: str, password: str) -> str:
    """Unlock a locked vault in-place, moving encrypted data to a hidden sibling directory."""
    path = normalize_input_path(cipher_path)
    state = get_folder_state(path)

    if state in ('unlocked_inplace', 'hidden_cipher_mounted'):
        raise VaultError('This vault is already unlocked.')

    if state == 'hidden_cipher_unmounted':
        plain = plain_for_hidden_cipher(path)
        if not plain:
            raise VaultError('Cannot determine folder path for this hidden vault.')
        return unlock_folder(str(plain), password)

    if state == 'detached_locked':
        plain = path
        hidden = hidden_cipher_for(plain)
        if plain.exists() and any(plain.iterdir()):
            raise VaultError(f'Folder is not empty: {plain}')
        plain.mkdir(mode=0o700, exist_ok=True)
        _write_marker(hidden, plain.name, state='unlocked')
        try:
            engine_mount(hidden, plain, password)
        except Exception:
            _write_marker(hidden, plain.name, state='locked')
            raise
        return str(plain)

    if state != 'locked_inplace':
        raise VaultError('This folder is not a gocryptfs encrypted directory.')

    plain = path
    marker = read_marker(plain)
    if marker and marker.get('format') == 1 and marker.get('mountpoint'):
        legacy_plain = plain.with_name(marker['mountpoint'])
        if legacy_plain != plain:
            if is_mountpoint(legacy_plain):
                raise VaultError('This vault is already unlocked.')
            if legacy_plain.exists() and not any(legacy_plain.iterdir()):
                legacy_plain.rmdir()
            elif legacy_plain.exists():
                raise VaultError(f'Legacy mount directory is not empty: {legacy_plain}')

    hidden = hidden_cipher_for(plain)
    if hidden.exists():
        raise VaultError(f'Hidden vault path already exists: {hidden}')

    rename_with_retry(plain, hidden)
    set_hidden(hidden)
    mount_created = False
    try:
        plain.mkdir(mode=0o700)
        mount_created = True
        _write_marker(hidden, plain.name, state='unlocked')
        engine_mount(hidden, plain, password)
    except Exception:
        if is_mountpoint(plain):
            try:
                engine_unmount(plain, check=False)
            except Exception:
                pass
        if mount_created and plain.exists() and not is_mountpoint(plain):
            try:
                plain.rmdir()
            except OSError:
                pass
        _write_marker(hidden, plain.name, state='locked')
        if not plain.exists() and hidden.exists():
            rename_with_retry(hidden, plain)
        raise
    return str(plain)


def lock_folder(plain_path: str) -> str:
    """Unmount and lock an unlocked vault without asking for a password."""
    path = normalize_input_path(plain_path)
    state = get_folder_state(path)

    if state in ('hidden_cipher_mounted', 'hidden_cipher_unmounted'):
        plain = plain_for_hidden_cipher(path)
        if not plain:
            raise VaultError('Cannot determine folder path for this hidden vault.')
        return lock_folder(str(plain))

    if state == 'unlocked_inplace':
        hidden = hidden_cipher_for(path)
        engine_sync(path)
        engine_unmount(path)
        _restore_cipher_in_place(path, hidden)
        return str(path)

    if state == 'detached_locked':
        hidden = hidden_cipher_for(path)
        _restore_cipher_in_place(path, hidden)
        return str(path)

    if state == 'unlocked_legacy':
        cipher = find_cipher_for_plain(path)
        if not cipher:
            raise VaultError('This does not appear to be a FolderVault decrypted folder.')
        if is_mountpoint(path):
            engine_sync(path)
            engine_unmount(path)
        if path.exists() and not any(path.iterdir()):
            path.rmdir()
        return str(cipher)

    if state == 'locked_inplace':
        raise VaultError('This vault is already locked.')

    raise VaultError('This does not appear to be a FolderVault folder.')
