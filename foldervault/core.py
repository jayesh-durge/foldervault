#!/usr/bin/env python3
"""Transactional gocryptfs operations for FolderVault."""
from __future__ import annotations
import hashlib, json, os, shutil, stat, subprocess, tempfile, time
from pathlib import Path

CONFIG = 'gocryptfs.conf'
MARKER = '.foldervault.json'
HIDDEN_SUFFIX = '.foldervault'
LEGACY_SUFFIX = '-decrypted'
IS_WINDOWS = os.name == 'nt'
_FILE_ATTRIBUTE_HIDDEN = 0x02

class VaultError(RuntimeError): pass

def _set_hidden(path: Path):
    """Ensure hidden files/folders are also hidden in Windows File Explorer."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        GetFileAttributesW = ctypes.windll.kernel32.GetFileAttributesW
        SetFileAttributesW = ctypes.windll.kernel32.SetFileAttributesW
        attrs = GetFileAttributesW(str(path))
        if attrs != -1 and not (attrs & _FILE_ATTRIBUTE_HIDDEN):
            SetFileAttributesW(str(path), attrs | _FILE_ATTRIBUTE_HIDDEN)
    except Exception:
        pass

def _find_engine() -> str:
    if IS_WINDOWS:
        for candidate in ('cppcryptfsctl.exe', 'cppcryptfsctl'):
            found = shutil.which(candidate)
            if found:
                return found
        for base in (os.environ.get('ProgramFiles'), os.environ.get('ProgramFiles(x86)'),
                     os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs')):
            if base:
                p = Path(base) / 'cppcryptfs' / 'cppcryptfsctl.exe'
                if p.is_file():
                    return str(p)
        raise VaultError(
            'cppcryptfsctl is not installed or not in PATH. '
            'Run platforms\\windows\\install_deps.ps1 to install cppcryptfs and Dokany.'
        )
    found = shutil.which('gocryptfs')
    if found:
        return found
    raise VaultError('gocryptfs is not installed. Run platforms/linux/install_deps.sh to install dependencies.')

def _run_cppcryptfsctl(args, *, password=None, check=True):
    cmd = [_find_engine(), *args]
    stdin_data = None
    if password is not None:
        stdin_data = password + '\n'
    kwargs = {'text': True, 'stdout': subprocess.PIPE, 'stderr': subprocess.PIPE}
    if IS_WINDOWS:
        kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    if stdin_data is not None:
        p = subprocess.run(cmd, input=stdin_data, **kwargs)
    else:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, **kwargs)
    if check and p.returncode:
        raise VaultError((p.stderr or p.stdout or 'cppcryptfsctl failed').strip())
    return p

def _engine_init(cipher: Path, password: str):
    if IS_WINDOWS:
        _run_cppcryptfsctl(['--init=' + str(cipher)], password=password)
    else:
        run_with_pass(['gocryptfs', '-init', str(cipher)], password)

def _engine_mount(cipher: Path, plain: Path, password: str):
    if IS_WINDOWS:
        _run_cppcryptfsctl(['--mount=' + str(cipher), '--drive=' + str(plain)], password=password)
    else:
        run_with_pass(['gocryptfs', str(cipher), str(plain)], password)

def _engine_unmount(plain: Path, *, check=True):
    if IS_WINDOWS:
        return _run_cppcryptfsctl(['--unmount=' + str(plain)], check=check)
    p = subprocess.run(['fusermount3', '-u', str(plain)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if check and p.returncode:
        raise VaultError((p.stderr or 'Could not unmount. Close files using this folder and try again.').strip())
    return p

def _engine_sync(cipher: Path):
    if not IS_WINDOWS:
        run(['sync', '-f', str(cipher)])

def run(args, *, password=None, check=True):
    env = os.environ.copy()
    if password is not None:
        # gocryptfs supports passfiles; use an anonymous pipe-backed fd instead of argv/env.
        r, w = os.pipe()
        try:
            os.write(w, password.encode() + b'\n')
            os.close(w); w = -1
            env['GCRYPTFS_PASSFD'] = str(r)
            p = subprocess.run(args, env=env, pass_fds=(r,), text=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        finally:
            if w >= 0: os.close(w)
            os.close(r)
    else:
        p = subprocess.run(args, env=env, text=True, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and p.returncode:
        raise VaultError((p.stderr or p.stdout or 'Command failed').strip())
    return p

def _gocryptfs_passfd_args(args):
    # gocryptfs uses -passfile /proc/self/fd/N; this helper is used by run_with_pass.
    return args

def run_with_pass(args, password):
    r, w = os.pipe()
    try:
        os.write(w, password.encode('utf-8') + b'\n'); os.close(w); w = -1
        cmd = [args[0], '-passfile', f'/proc/self/fd/{r}', *args[1:]]
        p = subprocess.run(cmd, pass_fds=(r,),
                           stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    finally:
        if w >= 0: os.close(w)
        os.close(r)
    if p.returncode:
        raise VaultError((p.stderr or p.stdout or 'gocryptfs failed').strip())
    return p

def _windows_norm(p: str) -> str:
    return os.path.normcase(os.path.normpath(p)).rstrip('\\/')

def is_mountpoint(path: Path) -> bool:
    try:
        if os.path.ismount(path):
            return True
    except OSError:
        return False
    if IS_WINDOWS:
        try:
            target = _windows_norm(str(path.absolute()))
            p = _run_cppcryptfsctl(['--list'], check=False)
            if p.returncode == 0:
                for line in (p.stdout or '').splitlines():
                    if target and target in _windows_norm(line):
                        return True
        except Exception:
            pass
    return False

def vault_marker(cipher: Path) -> Path: return cipher / MARKER

def hidden_cipher_for(folder: Path) -> Path:
    return folder.with_name(f'.{folder.name}{HIDDEN_SUFFIX}')

def is_hidden_cipher_name(name: str) -> bool:
    return name.startswith('.') and name.endswith(HIDDEN_SUFFIX) and len(name) > 1 + len(HIDDEN_SUFFIX)

def is_vault_cipher(path: Path) -> bool:
    return path.is_dir() and not path.is_symlink() and (path / CONFIG).is_file()

def plain_for_hidden_cipher(hidden: Path) -> Path | None:
    if not is_hidden_cipher_name(hidden.name):
        return None
    name = hidden.name[1:-len(HIDDEN_SUFFIX)]
    marker = read_marker(hidden)
    if marker and marker.get('name'):
        name = marker['name']
    return hidden.with_name(name)

def read_marker(cipher: Path):
    p = vault_marker(cipher)
    if not p.is_file(): return None
    try: return json.loads(p.read_text())
    except Exception: return None

def find_cipher_for_plain(plain: Path):
    plain = plain.absolute()
    # In-place vault: visible Foo with hidden sibling .Foo.foldervault.
    hidden = hidden_cipher_for(plain)
    if is_vault_cipher(hidden):
        return hidden
    # Legacy convention: Foo-decrypted maps to sibling Foo.
    if plain.name.endswith(LEGACY_SUFFIX):
        cipher = plain.with_name(plain.name[:-len(LEGACY_SUFFIX)])
        m = read_marker(cipher) if is_vault_cipher(cipher) else None
        if m and Path(m.get('mountpoint', '')).name == plain.name:
            return cipher
    return None

def get_folder_state(path: str | Path) -> str:
    p = Path(path).expanduser().absolute()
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
    """Stable manifest of regular files, directories and symlinks (symlinks are rejected)."""
    result = []
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs.sort(); files.sort()
        bp = Path(base)
        for name in list(dirs):
            p = bp / name
            if p.is_symlink(): raise VaultError(f'Symlinks are not supported in migration: {p}')
            result.append(('d', p.relative_to(root).as_posix(), 0, 0))
        for name in files:
            p = bp / name
            if p.is_symlink(): raise VaultError(f'Symlinks are not supported in migration: {p}')
            if not p.is_file(): raise VaultError(f'Unsupported special file: {p}')
            h = hashlib.sha256()
            with p.open('rb') as f:
                for chunk in iter(lambda: f.read(1024*1024), b''): h.update(chunk)
            st = p.stat()
            result.append(('f', p.relative_to(root).as_posix(), st.st_size, h.hexdigest()))
    return sorted(result)

def _copy_contents(src: Path, dst: Path):
    for item in src.iterdir():
        target = dst / item.name
        if item.is_symlink(): raise VaultError(f'Symlinks are not supported: {item}')
        if item.is_dir(): shutil.copytree(item, target, symlinks=False, copy_function=shutil.copy2)
        elif item.is_file(): shutil.copy2(item, target)
        else: raise VaultError(f'Unsupported special file: {item}')

def _write_marker(cipher: Path, name: str, *, state: str = 'locked'):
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
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f); f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, p)
        _set_hidden(p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def _restore_cipher_in_place(plain: Path, hidden: Path):
    """Replace an empty unmounted directory at `plain` with `hidden` atomically."""
    if is_mountpoint(plain):
        raise VaultError('Cannot lock while folder is still mounted.')
    if plain.exists():
        if not plain.is_dir() or plain.is_symlink():
            raise VaultError(f'Mount path is not a regular directory: {plain}')
        if any(plain.iterdir()):
            raise VaultError(
                f'Folder is not empty while unmounted: {plain}. Move those files out before locking.'
            )
    _write_marker(hidden, plain.name, state='locked')
    if plain.exists():
        temp_empty = plain.with_name(f'.{plain.name}.foldervault-empty-{os.getpid()}')
        if temp_empty.exists():
            raise VaultError(f'Temporary path already exists: {temp_empty}')
        os.rename(plain, temp_empty)
        _set_hidden(temp_empty)
        try:
            os.rename(hidden, plain)
        except Exception:
            if not plain.exists() and temp_empty.exists():
                os.rename(temp_empty, plain)
            raise
        temp_empty.rmdir()
    else:
        os.rename(hidden, plain)

def encrypt_folder(source: str, password: str, *, keep_unlocked=True):
    src = Path(source).expanduser().absolute()
    if not src.is_dir() or src.is_symlink(): raise VaultError('Select a real directory, not a symlink.')
    if not password or len(password) < 8: raise VaultError('Use a password of at least 8 characters.')
    _find_engine()
    if is_mountpoint(src): raise VaultError('The selected folder is already a mount point.')
    state = get_folder_state(src)
    if state != 'normal':
        raise VaultError('This folder is already managed by FolderVault.')
    hidden = hidden_cipher_for(src)
    if hidden.exists(): raise VaultError(f'Hidden vault path already exists: {hidden}')
    parent = src.parent
    staging = parent / f'.{src.name}.foldervault-source-{os.getpid()}'
    if staging.exists(): raise VaultError(f'Temporary path already exists: {staging}')
    original_manifest = _walk_manifest(src)
    moved = hidden_created = mount_created = mounted = False
    try:
        os.rename(src, staging); moved = True
        _set_hidden(staging)
        hidden.mkdir(mode=0o700); hidden_created = True
        _set_hidden(hidden)
        _engine_init(hidden, password)
        src.mkdir(mode=0o700); mount_created = True
        _engine_mount(hidden, src, password); mounted = True
        _copy_contents(staging, src)
        copied_manifest = _walk_manifest(src)
        if copied_manifest != original_manifest:
            raise VaultError('Verification failed: decrypted copy does not match the original. Original data has been preserved for rollback.')
        # Persist vault metadata before removing the staged original.
        _write_marker(hidden, src.name, state='unlocked' if keep_unlocked else 'locked')
        # Ensure encrypted data is flushed and unmounted before deleting the staged original.
        _engine_sync(hidden)
        _engine_unmount(src); mounted = False
        # Re-check after unmount: gocryptfs config must exist and cipher data must be present.
        if not (hidden / CONFIG).is_file(): raise VaultError('Verification failed: gocryptfs config is missing.')
        # Remove only after a successful verified migration.
        shutil.rmtree(staging)
        if keep_unlocked:
            _engine_mount(hidden, src, password)
            mounted = True
        else:
            _restore_cipher_in_place(src, hidden)
        return {'cipher': str(hidden if mounted else src), 'plain': str(src), 'unlocked': mounted}
    except Exception:
        if mounted and src.exists():
            try: _engine_unmount(src, check=False)
            except Exception: pass
        # Roll back only if source staging still exists and destination can be restored safely.
        if moved and staging.exists():
            if hidden_created and hidden.exists(): shutil.rmtree(hidden, ignore_errors=True)
            if mount_created and src.exists() and not is_mountpoint(src): shutil.rmtree(src, ignore_errors=True)
            if not src.exists(): os.rename(staging, src)
        elif hidden.exists() and not is_mountpoint(src):
            try: _write_marker(hidden, src.name, state='locked')
            except Exception: pass
        raise

def unlock_folder(cipher_path: str, password: str):
    path = Path(cipher_path).expanduser().absolute()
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
            _engine_mount(hidden, plain, password)
        except Exception:
            _write_marker(hidden, plain.name, state='locked')
            raise
        return str(plain)

    if state != 'locked_inplace':
        raise VaultError('This folder is not a gocryptfs encrypted directory.')

    # Locked in-place vault (or legacy format-1 vault): replace encrypted folder with decrypted mount.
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

    os.rename(plain, hidden)
    _set_hidden(hidden)
    mount_created = False
    try:
        plain.mkdir(mode=0o700)
        mount_created = True
        _write_marker(hidden, plain.name, state='unlocked')
        _engine_mount(hidden, plain, password)
    except Exception:
        if is_mountpoint(plain):
            try: _engine_unmount(plain, check=False)
            except Exception: pass
        if mount_created and plain.exists() and not is_mountpoint(plain):
            try: plain.rmdir()
            except OSError: pass
        _write_marker(hidden, plain.name, state='locked')
        if not plain.exists() and hidden.exists():
            os.rename(hidden, plain)
        raise
    return str(plain)

def lock_folder(plain_path: str):
    path = Path(plain_path).expanduser().absolute()
    state = get_folder_state(path)

    if state in ('hidden_cipher_mounted', 'hidden_cipher_unmounted'):
        plain = plain_for_hidden_cipher(path)
        if not plain:
            raise VaultError('Cannot determine folder path for this hidden vault.')
        return lock_folder(str(plain))

    if state == 'unlocked_inplace':
        hidden = hidden_cipher_for(path)
        _engine_unmount(path)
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
            _engine_unmount(path)
        if path.exists() and not any(path.iterdir()):
            path.rmdir()
        return str(cipher)

    if state == 'locked_inplace':
        raise VaultError('This vault is already locked.')

    raise VaultError('This does not appear to be a FolderVault folder.')
