"""OS-specific encryption engine backends for FolderVault.

Supported engines:
  - Linux / POSIX: gocryptfs + fusermount3 (or fusermount fallback)
  - Windows:       cppcryptfsctl.exe (with automatic cppcryptfs.exe --tray startup)
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

IS_WINDOWS = os.name == 'nt'
_FILE_ATTRIBUTE_HIDDEN = 0x02
_ENGINE_TIMEOUT_SECONDS = 120
_SYNC_TIMEOUT_SECONDS = 30


class VaultError(RuntimeError):
    """Raised when a vault operation cannot complete safely."""


def set_hidden(path: Path) -> None:
    """Mark a file or folder hidden on Windows File Explorer (no-op on POSIX)."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        attrs = kernel32.GetFileAttributesW(str(path))
        if attrs != -1 and not (attrs & _FILE_ATTRIBUTE_HIDDEN):
            kernel32.SetFileAttributesW(str(path), attrs | _FILE_ATTRIBUTE_HIDDEN)
    except Exception:
        pass


def clear_hidden(path: Path) -> None:
    """Clear the hidden attribute on Windows File Explorer (no-op on POSIX)."""
    if not IS_WINDOWS:
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        attrs = kernel32.GetFileAttributesW(str(path))
        if attrs != -1 and (attrs & _FILE_ATTRIBUTE_HIDDEN):
            kernel32.SetFileAttributesW(str(path), attrs & ~_FILE_ATTRIBUTE_HIDDEN)
    except Exception:
        pass


def windows_norm(path_str: str) -> str:
    return os.path.normcase(os.path.normpath(path_str.strip())).replace('/', '\\').lower().rstrip('\\')


def _cppcryptfs_candidates() -> list[Path]:
    paths: list[Path] = []
    for base in (
        os.environ.get('ProgramFiles'),
        os.environ.get('ProgramFiles(x86)'),
        os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs'),
    ):
        if base:
            paths.append(Path(base) / 'cppcryptfs' / 'cppcryptfsctl.exe')
    return paths


def find_engine() -> str:
    """Locate the platform encryption CLI binary."""
    if IS_WINDOWS:
        for candidate in ('cppcryptfsctl.exe', 'cppcryptfsctl'):
            found = shutil.which(candidate)
            if found:
                return found
        for p in _cppcryptfs_candidates():
            if p.is_file():
                return str(p)
        raise VaultError(
            'cppcryptfsctl.exe is not installed or not in PATH. '
            'Run scripts\\windows\\install_deps.ps1 to check required dependencies (cppcryptfs and Dokany).'
        )
    found = shutil.which('gocryptfs')
    if found:
        return found
    raise VaultError(
        'gocryptfs is not installed. Run scripts/linux/install_deps.sh to install dependencies.'
    )


def _find_cppcryptfs_gui() -> str | None:
    ctl = find_engine()
    sibling = Path(ctl).with_name('cppcryptfs.exe')
    if sibling.is_file():
        return str(sibling)
    found = shutil.which('cppcryptfs.exe') or shutil.which('cppcryptfs')
    return found


def _start_cppcryptfs_daemon() -> bool:
    """Start cppcryptfs.exe in the system tray if it is not already running."""
    gui = _find_cppcryptfs_gui()
    if not gui:
        return False
    kwargs: dict = {
        'stdin': subprocess.DEVNULL,
        'stdout': subprocess.DEVNULL,
        'stderr': subprocess.DEVNULL,
    }
    if IS_WINDOWS:
        # DETACHED_PROCESS and CREATE_NO_WINDOW conflict in Win32 CreateProcessW.
        kwargs['creationflags'] = (
            getattr(subprocess, 'DETACHED_PROCESS', 0)
            | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
        )
    try:
        subprocess.Popen([gui, '--tray'], **kwargs)
    except OSError:
        return False
    return True


def _windows_list_contains(stdout: str, target: str) -> bool:
    """Return True only when `cppcryptfsctl --list` shows `target` as mounted.

    `cppcryptfsctl --list` prints available (unmounted) drive letters and folder
    slots as a bare path (e.g. `X:` or `C:\\Users\\alice\\Downloads\\tester`),
    and actively mounted vaults with the backing cipher path after whitespace
    (e.g. `C:\\Users\\alice\\Downloads\\tester C:\\...\\.tester.foldervault`).
    """
    norm_target = windows_norm(target)
    if not norm_target:
        return False
    pattern = re.compile(r'^' + re.escape(norm_target) + r'\\?\s+\S')
    for line in (stdout or '').splitlines():
        norm_line = line.strip().lower().replace('/', '\\')
        if norm_line and pattern.search(norm_line):
            return True
    return False


def _write_all(fd: int, data: bytes) -> None:
    view = memoryview(data)
    written = 0
    while written < len(view):
        n = os.write(fd, view[written:])
        if n <= 0:
            raise OSError('Short write while sending password to pipe.')
        written += n


def _check_transportable_password(password: str) -> None:
    if any(ch in password for ch in ('\n', '\r', '\0')):
        raise VaultError('Passwords cannot contain newline or NUL characters.')


def _decode_windows_output(data: bytes | str | None) -> str:
    """Decode stdout/stderr from cppcryptfsctl.exe (which emits UTF-16LE without a BOM)."""
    if not data:
        return ''
    if isinstance(data, str):
        return data.replace('\x00', '') if '\x00' in data else data
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16', errors='replace')
    if b'\x00' in data:
        return data.decode('utf-16-le', errors='replace')
    return data.decode('utf-8', errors='replace')


def _run_cppcryptfsctl(
    args,
    *,
    password: str | None = None,
    check: bool = True,
    auto_start: bool = True,
    _retried: bool = False,
):
    if password is not None:
        _check_transportable_password(password)
    cmd = [find_engine(), *args]
    kwargs: dict = {
        'stdout': subprocess.PIPE,
        'stderr': subprocess.PIPE,
        'timeout': _ENGINE_TIMEOUT_SECONDS,
    }
    if IS_WINDOWS:
        kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)

    stdin_data = f'{password}\n'.encode('utf-8') if password is not None else None
    try:
        if stdin_data is not None:
            p = subprocess.run(cmd, input=stdin_data, **kwargs)
        else:
            p = subprocess.run(cmd, stdin=subprocess.DEVNULL, **kwargs)
    except subprocess.TimeoutExpired as exc:
        raise VaultError(f'cppcryptfsctl timed out after {_ENGINE_TIMEOUT_SECONDS}s.') from exc
    except OSError as exc:
        raise VaultError(f'Failed to run cppcryptfsctl: {exc}') from exc

    p = subprocess.CompletedProcess(
        p.args,
        p.returncode,
        _decode_windows_output(p.stdout),
        _decode_windows_output(p.stderr),
    )

    # Exit code 2 means cppcryptfsctl could not reach the running cppcryptfs.exe named pipe.
    if p.returncode == 2 and auto_start and not _retried and IS_WINDOWS:
        if _start_cppcryptfs_daemon():
            for delay in (0.3, 0.5, 0.8, 1.2):
                time.sleep(delay)
                probe = _run_cppcryptfsctl(
                    args,
                    password=password,
                    check=False,
                    auto_start=False,
                    _retried=True,
                )
                if probe.returncode != 2:
                    if check and probe.returncode:
                        raise VaultError((probe.stderr or probe.stdout or 'cppcryptfsctl failed').strip())
                    return probe

    if check and p.returncode:
        msg = (p.stderr or p.stdout or '').strip()
        if not msg and p.returncode == 2:
            msg = 'Could not connect to cppcryptfs.exe (exit code 2). Start cppcryptfs.exe and try again.'
        raise VaultError(msg or 'cppcryptfsctl failed')
    return p


def _find_fusermount() -> str:
    for candidate in ('fusermount3', 'fusermount'):
        found = shutil.which(candidate)
        if found:
            return found
    return 'fusermount3'


def run_with_pass(args: list[str], password: str):
    """Run gocryptfs supplying the password over an inherited pipe fd (never argv/env)."""
    _check_transportable_password(password)
    r, w = os.pipe()
    try:
        _write_all(w, password.encode('utf-8') + b'\n')
        os.close(w)
        w = -1
        cmd = [args[0], '-passfile', f'/proc/self/fd/{r}', *args[1:]]
        p = subprocess.run(
            cmd,
            pass_fds=(r,),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=_ENGINE_TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        raise VaultError(f'gocryptfs timed out after {_ENGINE_TIMEOUT_SECONDS}s.') from exc
    except OSError as exc:
        raise VaultError(f'Failed to run gocryptfs: {exc}') from exc
    finally:
        if w >= 0:
            os.close(w)
        os.close(r)
    if p.returncode:
        raise VaultError((p.stderr or p.stdout or 'gocryptfs failed').strip())
    return p


def engine_init(cipher: Path, password: str) -> None:
    if IS_WINDOWS:
        _run_cppcryptfsctl(['--init=' + str(cipher)], password=password)
    else:
        run_with_pass([find_engine(), '-init', str(cipher)], password)


def engine_mount(cipher: Path, plain: Path, password: str) -> None:
    if IS_WINDOWS:
        _run_cppcryptfsctl(['--mount=' + str(cipher), '--drive=' + str(plain)], password=password)
    else:
        run_with_pass([find_engine(), str(cipher), str(plain)], password)


def engine_unmount(plain: Path, *, check: bool = True, retries: int = 5):
    """Unmount a vault, flushing and retrying briefly for transient file-manager handles."""
    if not IS_WINDOWS:
        # Never hold our own working directory inside the mountpoint while unmounting.
        try:
            cwd = Path.cwd().resolve()
            target_resolved = plain.resolve()
            if cwd == target_resolved or target_resolved in cwd.parents:
                os.chdir(str(plain.parent))
        except OSError:
            try:
                os.chdir(str(plain.parent))
            except OSError:
                pass

    attempts = max(1, retries)
    delays = (0.15, 0.25, 0.4, 0.6, 0.8)
    last = None
    for attempt in range(attempts):
        if IS_WINDOWS:
            p = _run_cppcryptfsctl(['--unmount=' + str(plain)], check=False)
        else:
            fm = _find_fusermount()
            try:
                p = subprocess.run(
                    [fm, '-u', str(plain)],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    timeout=_ENGINE_TIMEOUT_SECONDS,
                )
            except subprocess.TimeoutExpired as exc:
                p = subprocess.CompletedProcess([fm, '-u', str(plain)], 1, '', f'Unmount timed out: {exc}')
            except OSError as exc:
                p = subprocess.CompletedProcess([fm, '-u', str(plain)], 1, '', str(exc))
        last = p
        if not is_mountpoint(plain):
            return p
        if attempt < attempts - 1:
            time.sleep(delays[min(attempt, len(delays) - 1)])

    if check and last is not None:
        msg = (last.stderr or last.stdout or '').strip() if last.returncode else ''
        if not msg:
            msg = f'Unmount did not complete: {plain} is still mounted. Close files using this folder and try again.'
        raise VaultError(msg)
    return last


def engine_sync(path: Path) -> None:
    if IS_WINDOWS:
        return
    sync_bin = shutil.which('sync')
    if not sync_bin:
        return
    try:
        subprocess.run(
            [sync_bin, '-f', str(path)],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=_SYNC_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


def _decode_mountinfo_path(raw: str) -> str:
    return (
        raw.replace('\\040', ' ')
        .replace('\\011', '\t')
        .replace('\\012', '\n')
        .replace('\\134', '\\')
    )


def _linux_mountinfo_contains(path: Path) -> bool:
    mountinfo = Path('/proc/self/mountinfo')
    if not mountinfo.is_file():
        return False
    targets = {os.path.normpath(str(path.absolute()))}
    try:
        targets.add(os.path.normpath(os.path.realpath(path)))
    except OSError:
        pass
    try:
        for line in mountinfo.read_text(encoding='utf-8', errors='replace').splitlines():
            parts = line.split(' ')
            if len(parts) > 4:
                mp = _decode_mountinfo_path(parts[4])
                if mp in targets:
                    return True
    except OSError:
        return False
    return False


def is_mountpoint(path: Path) -> bool:
    """Return True if `path` is currently mounted (including stale FUSE mounts)."""
    if IS_WINDOWS:
        # Drive roots (e.g. C:\) are checked directly; for folder mount points,
        # prefer `cppcryptfsctl --list` because a stale Dokany reparse point can
        # still look like a mount point to os.path.ismount() after unmounting.
        if path == path.parent:
            try:
                return os.path.ismount(path)
            except OSError:
                return False
        try:
            p = _run_cppcryptfsctl(['--list'], check=False, auto_start=False)
            if p.returncode == 0:
                return _windows_list_contains(p.stdout or '', str(path.absolute()))
        except Exception:
            pass
        try:
            return os.path.ismount(path)
        except OSError:
            return False
    try:
        if os.path.ismount(path):
            return True
    except OSError:
        pass
    return _linux_mountinfo_contains(path)


def rename_with_retry(src: Path, dst: Path, retries: int = 4) -> None:
    """Rename a path, retrying briefly on transient Windows/file-manager locks."""
    for attempt in range(retries):
        try:
            os.rename(src, dst)
            return
        except PermissionError:
            if not IS_WINDOWS or attempt == retries - 1:
                raise
            time.sleep(0.2 * (attempt + 1))


def rmtree_force(path: Path) -> None:
    """Remove a directory tree, clearing read-only bits on Windows if needed."""
    def _on_error(func, target, _exc):
        try:
            os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
            func(target)
        except OSError:
            pass

    if path.exists():
        if sys.version_info >= (3, 12):
            shutil.rmtree(path, onexc=_on_error)
        else:
            shutil.rmtree(path, onerror=_on_error)
