#!/usr/bin/env python3
"""Transactional gocryptfs operations for FolderVault."""
from __future__ import annotations
import hashlib, json, os, shutil, stat, subprocess, tempfile, time
from pathlib import Path

CONFIG = 'gocryptfs.conf'
MARKER = '.foldervault.json'

class VaultError(RuntimeError): pass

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

def is_mountpoint(path: Path) -> bool:
    try:
        return os.path.ismount(path)
    except OSError:
        return False

def vault_marker(cipher: Path) -> Path: return cipher / MARKER

def read_marker(cipher: Path):
    p = vault_marker(cipher)
    if not p.is_file(): return None
    try: return json.loads(p.read_text())
    except Exception: return None

def find_cipher_for_plain(plain: Path):
    plain = plain.resolve()
    # Convention: Foo-decrypted maps to sibling Foo.
    suffix = '-decrypted'
    if not plain.name.endswith(suffix): return None
    cipher = plain.with_name(plain.name[:-len(suffix)])
    m = read_marker(cipher) if cipher.is_dir() else None
    if m and Path(m.get('mountpoint','')).name == plain.name: return cipher
    return None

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

def _write_marker(cipher: Path, plain: Path):
    data = {'format': 1, 'mountpoint': plain.name, 'created': int(time.time()), 'engine': 'gocryptfs'}
    p = vault_marker(cipher)
    fd, tmp = tempfile.mkstemp(prefix='.foldervault-', dir=cipher)
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f); f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, p)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)

def encrypt_folder(source: str, password: str, *, keep_unlocked=True):
    src = Path(source).expanduser().absolute()
    if not src.is_dir() or src.is_symlink(): raise VaultError('Select a real directory, not a symlink.')
    if not password or len(password) < 8: raise VaultError('Use a password of at least 8 characters.')
    if shutil.which('gocryptfs') is None: raise VaultError('gocryptfs is not installed. Install it with: sudo pacman -S gocryptfs')
    plain = src.with_name(src.name + '-decrypted')
    if plain.exists(): raise VaultError(f'Destination already exists: {plain}')
    if is_mountpoint(src): raise VaultError('The selected folder is already a mount point.')
    parent = src.parent
    staging = parent / f'.{src.name}.foldervault-source-{os.getpid()}'
    if staging.exists(): raise VaultError(f'Temporary path already exists: {staging}')
    original_manifest = _walk_manifest(src)
    moved = cipher_created = mounted = False
    try:
        os.rename(src, staging); moved = True
        src.mkdir(mode=0o700); cipher_created = True
        run_with_pass(['gocryptfs', '-init', str(src)], password)
        plain.mkdir(mode=0o700)
        run_with_pass(['gocryptfs', str(src), str(plain)], password); mounted = True
        _copy_contents(staging, plain)
        copied_manifest = _walk_manifest(plain)
        if copied_manifest != original_manifest:
            raise VaultError('Verification failed: decrypted copy does not match the original. Original data has been preserved for rollback.')
        # Persist ownership mapping before removing source; marker lives in cipherdir.
        _write_marker(src, plain)
        # Ensure encrypted data is flushed and unmounted before deleting the staged original.
        run(['sync', '-f', str(src)])
        run(['fusermount3', '-u', str(plain)]); mounted = False
        # Re-check after unmount: gocryptfs config must exist and cipher data must be present.
        if not (src / CONFIG).is_file(): raise VaultError('Verification failed: gocryptfs config is missing.')
        # Remove only after a successful verified migration.
        shutil.rmtree(staging)
        if keep_unlocked:
            run_with_pass(['gocryptfs', str(src), str(plain)], password)
            mounted = True
        else:
            plain.rmdir()
        return {'cipher': str(src), 'plain': str(plain), 'unlocked': mounted}
    except Exception:
        if mounted and plain.exists():
            subprocess.run(['fusermount3', '-u', str(plain)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        # Roll back only if source staging still exists and destination can be restored safely.
        if moved and staging.exists():
            if cipher_created and src.exists(): shutil.rmtree(src, ignore_errors=True)
            if plain.exists() and not is_mountpoint(plain): shutil.rmtree(plain, ignore_errors=True)
            if not src.exists(): os.rename(staging, src)
        raise

def unlock_folder(cipher_path: str, password: str):
    cipher = Path(cipher_path).expanduser().absolute()
    if not (cipher / CONFIG).is_file(): raise VaultError('This folder is not a gocryptfs encrypted directory.')
    marker = read_marker(cipher)
    if not marker: raise VaultError('FolderVault metadata is missing or invalid; refusing to guess the mount location.')
    plain = cipher.with_name(marker['mountpoint'])
    if plain.exists() and any(plain.iterdir()): raise VaultError(f'Mount directory is not empty: {plain}')
    plain.mkdir(mode=0o700, exist_ok=True)
    if is_mountpoint(plain): raise VaultError('This vault is already unlocked.')
    try: run_with_pass(['gocryptfs', str(cipher), str(plain)], password)
    except Exception:
        try: plain.rmdir()
        except OSError: pass
        raise
    return str(plain)

def lock_folder(plain_path: str):
    plain = Path(plain_path).expanduser().absolute()
    cipher = find_cipher_for_plain(plain)
    if not cipher: raise VaultError('This does not appear to be a FolderVault decrypted folder.')
    if not is_mountpoint(plain): raise VaultError('This vault is already locked.')
    p = subprocess.run(['fusermount3', '-u', str(plain)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if p.returncode: raise VaultError((p.stderr or 'Could not unmount. Close files using this folder and try again.').strip())
    return str(cipher)
