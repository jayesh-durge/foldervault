"""Transactional in-place vault operations for FolderVault."""
from __future__ import annotations

import hashlib
import inspect
import json
import os
import re
import shutil
import tempfile
import threading
import time
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from urllib.parse import unquote, urlparse

from .backends import (
    IS_WINDOWS,
    VaultError,
    clear_hidden,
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
MIN_PASSWORD_LENGTH = 8
_operation_locks = threading.local()


def validate_new_password(password: str | None) -> str | None:
    """Return an error message if a new vault password is invalid, else None."""
    if not password:
        return 'Enter a password.'
    if any(ch in password for ch in ('\n', '\r', '\0')):
        return 'Passwords cannot contain newline or NUL characters.'
    if len(password) < MIN_PASSWORD_LENGTH:
        return f'Password must be at least {MIN_PASSWORD_LENGTH} characters.'
    return None


def _is_safe_component_name(value: object) -> bool:
    """Return True only when `value` is a single non-special path component."""
    return (
        isinstance(value, str)
        and value not in ('', '.', '..')
        and Path(value).name == value
        and '/' not in value
        and '\\' not in value
        and '\0' not in value
    )


def _lock_identity(raw: str | Path) -> tuple[Path, str]:
    path = normalize_input_path(str(raw))
    if is_hidden_cipher_name(path.name):
        plain = plain_for_hidden_cipher(path)
        if plain is not None:
            path = plain
    canonical = os.path.normcase(str(path.resolve(strict=False)))
    digest = hashlib.sha256(canonical.encode('utf-8', errors='surrogatepass')).hexdigest()
    return path.parent, digest


def _operation_lock_dir() -> Path:
    """Return a private per-user directory for cross-process operation locks."""
    if IS_WINDOWS:
        base = os.environ.get('LOCALAPPDATA') or str(Path.home() / 'AppData' / 'Local')
        lock_dir = Path(base) / 'FolderVault' / 'locks'
    else:
        runtime = os.environ.get('XDG_RUNTIME_DIR')
        if runtime and os.path.isabs(runtime) and os.path.isdir(runtime) and not os.path.islink(runtime):
            base_dir = Path(runtime)
        else:
            cache = os.environ.get('XDG_CACHE_HOME')
            base_dir = Path(cache) if cache and os.path.isabs(cache) else Path.home() / '.cache'
        lock_dir = base_dir / 'foldervault' / 'locks'
    if lock_dir.is_symlink():
        raise VaultError(f'Refusing to use symlinked lock directory: {lock_dir}')
    try:
        lock_dir.mkdir(parents=True, exist_ok=True)
        if not IS_WINDOWS:
            os.chmod(lock_dir, 0o700)
    except OSError as exc:
        raise VaultError(f'Cannot create folder operation lock directory {lock_dir}: {exc}') from exc
    return lock_dir


@contextmanager
def _folder_operation_lock(raw: str | Path):
    """Nonblocking process lock stored in a private per-user lock directory."""
    _parent, digest = _lock_identity(raw)
    key = digest
    held = getattr(_operation_locks, 'held', None)
    if held is None:
        held = _operation_locks.held = {}
    if key in held:
        held[key][1] += 1
        try:
            yield
        finally:
            held[key][1] -= 1
        return

    lock_dir = _operation_lock_dir()
    lock_path = lock_dir / f'.foldervault-operation-{digest}.lock'
    open_flags = os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0)
    try:
        fd = os.open(lock_path, open_flags, 0o600)
        lock_file = os.fdopen(fd, 'r+b')
    except OSError as exc:
        raise VaultError(f'Cannot create folder operation lock in {lock_dir}: {exc}') from exc
    try:
        if os.name == 'nt':
            import msvcrt
            lock_file.seek(0)
            try:
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as exc:
                raise VaultError(f'Another FolderVault operation is active for {raw}.') from exc
        else:
            import fcntl
            try:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise VaultError(f'Another FolderVault operation is active for {raw}.') from exc
        held[key] = [lock_file, 1]
        try:
            yield
        finally:
            held.pop(key, None)
            try:
                if os.name == 'nt':
                    import msvcrt
                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
    finally:
        lock_file.close()


def _serialized_folder_operation(fn):
    signature = inspect.signature(fn)
    path_parameter = next(iter(signature.parameters))
    @wraps(fn)
    def wrapped(*args, **kwargs):
        bound = signature.bind_partial(*args, **kwargs)
        path = bound.arguments[path_parameter]
        with _folder_operation_lock(path):
            return fn(*args, **kwargs)
    return wrapped


def normalize_input_path(raw: str) -> Path:
    """Convert a raw filesystem path or local file:// URI into an absolute Path."""
    raw = raw.strip()
    if raw.startswith('file://'):
        parsed = urlparse(raw)
        if parsed.netloc not in ('', 'localhost'):
            raise VaultError(f'Unsupported non-local file URI: {raw}')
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
    cfg = path / CONFIG
    return path.is_dir() and not path.is_symlink() and cfg.is_file() and not cfg.is_symlink()


def read_marker(cipher: Path) -> dict | None:
    p = vault_marker(cipher)
    if not p.is_file() or p.is_symlink():
        return None
    try:
        data = json.loads(p.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def plain_for_hidden_cipher(hidden: Path) -> Path | None:
    if not is_hidden_cipher_name(hidden.name):
        return None
    name = hidden.name[1:-len(HIDDEN_SUFFIX)]
    marker = read_marker(hidden)
    marked_name = marker.get('name') if marker else None
    # Marker data is not trusted for path construction. A corrupted or
    # hand-edited value must not escape this sibling directory.
    if _is_safe_component_name(marked_name):
        name = marked_name
    return hidden.with_name(name)


def find_cipher_for_plain(plain: Path) -> Path | None:
    plain = plain.absolute()
    hidden = hidden_cipher_for(plain)
    if is_vault_cipher(hidden):
        return hidden
    if plain.name.endswith(LEGACY_SUFFIX):
        cipher = plain.with_name(plain.name[:-len(LEGACY_SUFFIX)])
        m = read_marker(cipher) if is_vault_cipher(cipher) else None
        mp = m.get('mountpoint') if m else None
        if _is_safe_component_name(mp) and mp == plain.name:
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
        mp = m.get('mountpoint') if m else None
        if _is_safe_component_name(mp) and mp == p.name:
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


_IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
_VOLUME_TARGET_RE = re.compile(r'^(?:\\\\\?\\|\\\?\?\\)Volume\{[0-9a-fA-F-]+\}\\?$')


def _path_lexists(path: Path) -> bool:
    """Return True even for broken/dangling Windows reparse points where exists() is False."""
    return os.path.lexists(path)


def _is_stale_volume_mountpoint(path: Path) -> bool:
    """Return True for a dangling Windows Volume{...} mount-point reparse point."""
    if not IS_WINDOWS or not _path_lexists(path) or path.is_symlink() or path.exists():
        return False
    try:
        st = os.lstat(path)
        if getattr(st, 'st_reparse_tag', 0) != _IO_REPARSE_TAG_MOUNT_POINT:
            return False
        target = os.readlink(path)
    except OSError:
        return False
    return bool(_VOLUME_TARGET_RE.match(target))


def _remove_mount_dir(path: Path) -> bool:
    """Remove an empty mount directory or unmounted dangling reparse point without following it."""
    if not _path_lexists(path):
        return True
    try:
        os.rmdir(path)
    except OSError:
        if path.exists() and not path.is_symlink():
            rmtree_force(path)
    return not _path_lexists(path)


def _wait_for_mount(plain: Path, *, attempts: int = 8, operation: str = 'Unlock') -> None:
    """Wait until a Windows Dokany directory mount is listed and readable."""
    if not IS_WINDOWS:
        return
    delays = (0.1, 0.2, 0.3, 0.5, 0.8, 1.0, 1.0)
    last_error: OSError | None = None
    for attempt in range(max(1, attempts)):
        if is_mountpoint(plain):
            try:
                # Use os.listdir() rather than Path.iterdir()/os.scandir():
                # empty Dokany 2.3.x directory mounts can raise WinError 2 from
                # FindFirstFileW/os.scandir() while os.listdir() succeeds.
                os.listdir(plain)
                return
            except OSError as exc:
                last_error = exc
        if attempt < attempts - 1:
            time.sleep(delays[min(attempt, len(delays) - 1)])
    detail = f' ({last_error})' if last_error is not None else ''
    raise VaultError(
        f'{operation} failed: mount did not become visible at {plain}{detail}. '
        'Ensure Dokany 2.3.x is installed, restart Windows if just installed, '
        'and confirm cppcryptfs can mount to this empty NTFS folder.'
    )


def _restore_cipher_in_place(plain: Path, hidden: Path) -> None:
    """Replace an empty unmounted directory at `plain` with `hidden` atomically."""
    if is_mountpoint(plain):
        raise VaultError('Cannot lock while folder is still mounted.')
    stale_mount = _is_stale_volume_mountpoint(plain)
    if _path_lexists(plain) and not stale_mount:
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
    if stale_mount:
        os.rmdir(plain)
        rename_with_retry(hidden, plain)
    elif plain.exists():
        temp_empty = plain.with_name(f'.{plain.name}.foldervault-empty-{os.getpid()}')
        if _path_lexists(temp_empty):
            if temp_empty.is_dir() and not temp_empty.is_symlink():
                try:
                    if not any(temp_empty.iterdir()):
                        temp_empty.rmdir()
                except OSError:
                    pass
            if _path_lexists(temp_empty):
                raise VaultError(f'Temporary path already exists and is not empty: {temp_empty}')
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


@_serialized_folder_operation
def recover_interrupted_restore(path: str | Path) -> bool:
    """Finish the second rename of a lock interrupted after moving empty mount dir.

    Recovery only moves a validated cipher into an absent destination. It never
    replaces or removes an existing destination. Empty temporary placeholders
    are cleaned only after the cipher is safely restored.
    """
    target = normalize_input_path(str(path))
    if is_hidden_cipher_name(target.name) and is_vault_cipher(target):
        hidden = target
        plain = plain_for_hidden_cipher(hidden)
        if plain is None:
            return False
    else:
        plain = target
        hidden = hidden_cipher_for(plain)
    if plain == plain.parent:
        return False
    if not is_vault_cipher(hidden):
        return False
    prefix = f'.{plain.name}.foldervault-empty-'
    placeholders = [item for item in plain.parent.iterdir() if item.name.startswith(prefix)]
    if not placeholders:
        return False
    if is_mountpoint(plain):
        return False
    if _path_lexists(plain):
        if plain.is_dir() and not plain.is_symlink():
            try:
                if not any(plain.iterdir()):
                    return False
            except OSError:
                pass
        raise VaultError(
            f'Cannot recover interrupted lock: destination already exists: {plain}. '
            'Move or inspect it manually; FolderVault did not change it.'
        )
    rename_with_retry(hidden, plain)
    for placeholder in placeholders:
        if placeholder.is_symlink() or not placeholder.is_dir():
            continue
        try:
            next(placeholder.iterdir())
        except StopIteration:
            placeholder.rmdir()
        except OSError:
            # Preserve anything that cannot be proven empty.
            pass
        else:
            # The encrypted vault is already restored; preserve unexpected data.
            continue
    return True


@_serialized_folder_operation
def encrypt_folder(source: str, password: str, *, keep_unlocked: bool = True) -> dict:
    """Encrypt `source` in-place using a hidden backing vault and SHA-256 verification."""
    src = normalize_input_path(source)
    if not src.is_dir() or src.is_symlink():
        raise VaultError('Select a real directory, not a symlink.')
    if src == src.parent:
        raise VaultError('Cannot encrypt a filesystem root or drive root directory.')
    pw_error = validate_new_password(password)
    if pw_error:
        raise VaultError(pw_error)
    find_engine()
    if is_mountpoint(src):
        raise VaultError('The selected folder is already a mount point.')
    if get_folder_state(src) != 'normal':
        raise VaultError('This folder is already managed by FolderVault.')

    hidden = hidden_cipher_for(src)
    if _path_lexists(hidden):
        raise VaultError(f'Hidden vault path already exists: {hidden}')
    staging = src.parent / f'.{src.name}.foldervault-source-{os.getpid()}'
    if _path_lexists(staging):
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
        _wait_for_mount(src, operation='Encrypt')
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
        if not (hidden / CONFIG).is_file() or (hidden / CONFIG).is_symlink():
            raise VaultError('Verification failed: gocryptfs config is missing.')
        rmtree_force(staging)
        if keep_unlocked:
            try:
                engine_mount(hidden, src, password)
                mounted = True
                _wait_for_mount(src, operation='Encrypt')
            except Exception as exc:
                still_mounted = False
                if mounted or is_mountpoint(src):
                    try:
                        engine_unmount(src, check=False, retries=3)
                    except Exception:
                        pass
                    mounted = False
                    still_mounted = is_mountpoint(src)
                if not still_mounted:
                    _remove_mount_dir(src)
                _write_marker(hidden, src.name, state='locked')
                if not still_mounted and not _path_lexists(src) and hidden.exists():
                    try:
                        rename_with_retry(hidden, src)
                    except Exception as rb_exc:
                        raise VaultError(
                            f'{exc}\n\nRollback could not restore {src} ({rb_exc}). '
                            f'Encrypted vault is safe at {hidden}.'
                        ) from exc
                elif still_mounted or _path_lexists(src):
                    raise VaultError(
                        f'{exc}\n\nCould not finish re-opening {src}. '
                        f'Encrypted vault is safe at {hidden}.'
                    ) from exc
                raise
        else:
            _restore_cipher_in_place(src, hidden)
        return {'cipher': str(hidden if mounted else src), 'plain': str(src), 'unlocked': mounted}
    except Exception as exc:
        if not (moved and _path_lexists(staging)):
            if hidden.exists() and not is_mountpoint(src):
                try:
                    _write_marker(hidden, src.name, state='locked')
                except Exception:
                    pass
            raise

        # Always unmount before removing the backing cipher directory, and use
        # lexists() because Path.exists() returns False on dead Dokany reparse points.
        still_mounted = False
        if mounted or (_path_lexists(src) and is_mountpoint(src)):
            try:
                engine_unmount(src, check=False, retries=3)
            except Exception:
                pass
            still_mounted = is_mountpoint(src)

        if not still_mounted and mount_created and _path_lexists(src):
            _remove_mount_dir(src)

        # Never delete the backing cipher directory if src is still mounted to it,
        # otherwise Windows leaves a dead "Location is not available" reparse point.
        if not still_mounted and hidden_created and hidden.exists():
            rmtree_force(hidden)

        if not still_mounted and not _path_lexists(src):
            try:
                rename_with_retry(staging, src)
                clear_hidden(src)
            except Exception as rb_exc:
                raise VaultError(
                    f'{exc}\n\nRollback could not restore {staging} -> {src} ({rb_exc}). '
                    f'Your original unencrypted files are safe in {staging}.'
                ) from exc
            raise

        raise VaultError(
            f'{exc}\n\nRollback could not restore {src} because it is still present or mounted. '
            f'Your original unencrypted files are safe in {staging}.'
        ) from exc


@_serialized_folder_operation
def unlock_folder(cipher_path: str, password: str) -> str:
    """Unlock a locked vault in-place, moving encrypted data to a hidden sibling directory."""
    path = normalize_input_path(cipher_path)
    recovered_plain = plain_for_hidden_cipher(path) if is_hidden_cipher_name(path.name) else None
    if recover_interrupted_restore(path) and recovered_plain is not None:
        path = recovered_plain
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
        if _is_stale_volume_mountpoint(plain):
            _remove_mount_dir(plain)
        if plain.exists():
            try:
                has_entries = any(plain.iterdir())
            except OSError as exc:
                raise VaultError(
                    f'Folder path is unavailable or attached to a stale mount point: {plain} ({exc}). '
                    'Unmount it in cppcryptfs and close programs using this folder before retrying.'
                ) from exc
            if has_entries:
                raise VaultError(f'Folder is not empty: {plain}')
        plain.mkdir(mode=0o700, exist_ok=True)
        _write_marker(hidden, plain.name, state='unlocked')
        try:
            engine_mount(hidden, plain, password)
            _wait_for_mount(plain)
        except Exception:
            if is_mountpoint(plain):
                try:
                    engine_unmount(plain, check=False)
                except Exception:
                    pass
            _write_marker(hidden, plain.name, state='locked')
            raise
        return str(plain)

    if state != 'locked_inplace':
        raise VaultError('This folder is not a gocryptfs encrypted directory.')

    plain = path
    marker = read_marker(plain)
    legacy_mp = marker.get('mountpoint') if marker and marker.get('format') == 1 else None
    if _is_safe_component_name(legacy_mp):
        legacy_plain = plain.with_name(legacy_mp)
        if legacy_plain != plain:
            if is_mountpoint(legacy_plain):
                raise VaultError('This vault is already unlocked.')
            if _path_lexists(legacy_plain):
                if not legacy_plain.is_dir() or legacy_plain.is_symlink():
                    raise VaultError(f'Legacy mount path is not a regular directory: {legacy_plain}')
                if not any(legacy_plain.iterdir()):
                    legacy_plain.rmdir()
                else:
                    raise VaultError(f'Legacy mount directory is not empty: {legacy_plain}')

    hidden = hidden_cipher_for(plain)
    if _path_lexists(hidden):
        raise VaultError(f'Hidden vault path already exists: {hidden}')

    rename_with_retry(plain, hidden)
    set_hidden(hidden)
    mount_created = False
    try:
        plain.mkdir(mode=0o700)
        mount_created = True
        _write_marker(hidden, plain.name, state='unlocked')
        engine_mount(hidden, plain, password)
        _wait_for_mount(plain)
    except Exception as exc:
        still_mounted = False
        if _path_lexists(plain) and is_mountpoint(plain):
            try:
                engine_unmount(plain, check=False, retries=3)
            except Exception:
                pass
            still_mounted = is_mountpoint(plain)
        if not still_mounted and mount_created and _path_lexists(plain):
            _remove_mount_dir(plain)
        _write_marker(hidden, plain.name, state='locked')
        if not still_mounted and not _path_lexists(plain) and hidden.exists():
            try:
                rename_with_retry(hidden, plain)
            except Exception as rb_exc:
                raise VaultError(
                    f'{exc}\n\nRollback could not restore {hidden} -> {plain} ({rb_exc}). '
                    f'Encrypted vault is safe at {hidden}.'
                ) from exc
        elif still_mounted or _path_lexists(plain):
            raise VaultError(
                f'{exc}\n\nRollback could not restore {plain} because it is still present or mounted. '
                f'Encrypted vault is safe at {hidden}.'
            ) from exc
        raise
    return str(plain)


@_serialized_folder_operation
def lock_folder(plain_path: str) -> str:
    """Unmount and lock an unlocked vault without asking for a password."""
    path = normalize_input_path(plain_path)
    recovered_plain = plain_for_hidden_cipher(path) if is_hidden_cipher_name(path.name) else None
    if recover_interrupted_restore(path):
        return str(recovered_plain or path)
    if is_hidden_cipher_name(path.name):
        plain = plain_for_hidden_cipher(path)
        if plain is not None:
            path = plain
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
        if path.is_dir() and not path.is_symlink() and not any(path.iterdir()):
            path.rmdir()
        return str(cipher)

    if state == 'locked_inplace':
        raise VaultError('This vault is already locked.')

    raise VaultError('This does not appear to be a FolderVault folder.')
