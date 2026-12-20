"""Unit tests for FolderVault core vault operations and OS backends."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from foldervault import app as fv_app
from foldervault import backends, core


class _MockBackend:
    """In-memory mock for gocryptfs / fusermount3 / cppcryptfsctl."""

    def __init__(self, *, mode: str = 'linux', fail_unmount_times: int = 0, daemon_cold: bool = False):
        self.mode = mode
        self.mounted: dict[str, str] = {}
        self.passwords: dict[str, str] = {}
        self.hidden_calls: list[str] = []
        self.fail_unmount_times = fail_unmount_times
        self.unmount_attempts = 0
        self.daemon_cold = daemon_cold
        self.daemon_started = False
        self._orig_rename = os.rename

    def copy_into(self, cipher: Path, plain: Path) -> None:
        data_dir = cipher / '_data'
        if data_dir.exists():
            for item in data_dir.iterdir():
                dst = plain / item.name
                if item.is_dir():
                    shutil.copytree(item, dst, dirs_exist_ok=True)
                else:
                    shutil.copy2(item, dst)

    def copy_out(self, plain: Path, cipher: Path) -> None:
        data_dir = cipher / '_data'
        if data_dir.exists():
            shutil.rmtree(data_dir)
        data_dir.mkdir(exist_ok=True)
        for item in plain.iterdir():
            dst = data_dir / item.name
            if item.is_dir():
                shutil.copytree(item, dst)
                shutil.rmtree(item)
            else:
                shutil.move(str(item), str(dst))

    def init(self, cipher: Path, password: str) -> None:
        (cipher / core.CONFIG).write_text('conf\n', encoding='utf-8')
        (cipher / '_data').mkdir(exist_ok=True)
        self.passwords[str(cipher)] = password

    def mount(self, cipher: Path, plain: Path, password: str) -> None:
        if self.passwords.get(str(cipher)) != password:
            raise backends.VaultError('Password incorrect.')
        self.copy_into(cipher, plain)
        self.mounted[str(plain)] = str(cipher)

    def unmount(self, plain: Path, *, check: bool = True, retries: int = 5):
        self.unmount_attempts += 1
        if self.unmount_attempts <= self.fail_unmount_times:
            if self.unmount_attempts < retries:
                # Simulate transient busy handle clearing on a later retry.
                self.unmount_attempts += 1
                if self.unmount_attempts <= self.fail_unmount_times:
                    raise backends.VaultError('Device or resource busy')
            else:
                raise backends.VaultError('Device or resource busy')
        cipher_str = self.mounted.pop(str(plain), None)
        if cipher_str is None:
            if check:
                raise backends.VaultError('not mounted')
            return subprocess.CompletedProcess(['unmount'], 1, '', 'not mounted')
        self.copy_out(plain, Path(cipher_str))
        return subprocess.CompletedProcess(['unmount'], 0, '', '')

    def is_mountpoint(self, path: Path) -> bool:
        return str(path.absolute()) in self.mounted

    def rename(self, src: Path, dst: Path, retries: int = 4) -> None:
        self._orig_rename(src, dst)
        if str(src) in self.passwords:
            self.passwords[str(dst)] = self.passwords.pop(str(src))

    def set_hidden(self, path: Path) -> None:
        self.hidden_calls.append(str(path))


class TestVaultLifecycle(unittest.TestCase):
    def _run_lifecycle(self, mode: str) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = root / 'Docs'
            docs.mkdir()
            (docs / 'secret.txt').write_text(f'payload-{mode}', encoding='utf-8')
            (docs / 'sub').mkdir()
            (docs / 'sub' / 'nested.txt').write_text('nested', encoding='utf-8')

            hb = _MockBackend(mode=mode)
            prompts: list[tuple[str, bool]] = []

            def prompt_fn(title: str, _prompt: str, confirm: bool):
                prompts.append((title, confirm))
                return 'correcthorse'

            with (
                mock.patch.object(backends, 'IS_WINDOWS', mode == 'windows'),
                mock.patch.object(core, 'IS_WINDOWS', mode == 'windows'),
                mock.patch.object(core, 'find_engine', return_value='cppcryptfsctl.exe' if mode == 'windows' else 'gocryptfs'),
                mock.patch.object(core, 'set_hidden', side_effect=hb.set_hidden),
                mock.patch.object(core, 'engine_init', side_effect=hb.init),
                mock.patch.object(core, 'engine_mount', side_effect=hb.mount),
                mock.patch.object(core, 'engine_unmount', side_effect=hb.unmount),
                mock.patch.object(core, 'engine_sync'),
                mock.patch.object(core, 'is_mountpoint', side_effect=hb.is_mountpoint),
                mock.patch.object(core, 'rename_with_retry', side_effect=hb.rename),
            ):
                # Toggle on normal folder -> encrypt with confirmation.
                fv_app.execute_action('toggle', str(docs), prompt_fn, lambda _t, _m: None)
                self.assertEqual(prompts, [('Encrypt folder', True)])
                hidden = root / '.Docs.foldervault'
                self.assertTrue(hidden.is_dir())
                self.assertIn(str(hidden), hb.hidden_calls)
                self.assertIn(str(hidden / core.MARKER), hb.hidden_calls)
                self.assertEqual((docs / 'secret.txt').read_text(encoding='utf-8'), f'payload-{mode}')
                self.assertEqual(core.get_folder_state(docs), 'unlocked_inplace')
                self.assertEqual(core.get_folder_state(hidden), 'hidden_cipher_mounted')
                self.assertFalse((root / 'Docs-decrypted').exists())

                # Toggle on unlocked folder -> lock with NO password prompt.
                prompts.clear()
                fv_app.execute_action('toggle', str(docs), prompt_fn, lambda _t, _m: None)
                self.assertEqual(prompts, [])
                self.assertTrue((docs / core.CONFIG).is_file())
                self.assertFalse(hidden.exists())
                self.assertEqual(core.get_folder_state(docs), 'locked_inplace')

                # Wrong password rolls back cleanly.
                with self.assertRaises(backends.VaultError):
                    core.unlock_folder(str(docs), 'wrongpass')
                self.assertTrue((docs / core.CONFIG).is_file())
                self.assertFalse(hidden.exists())
                self.assertEqual(json.loads((docs / core.MARKER).read_text())['state'], 'locked')

                # Toggle on locked folder -> unlock with single password prompt.
                fv_app.execute_action('toggle', str(docs), prompt_fn, lambda _t, _m: None)
                self.assertEqual(prompts, [('Unlock folder', False)])
                self.assertEqual((docs / 'secret.txt').read_text(encoding='utf-8'), f'payload-{mode}')
                self.assertEqual((docs / 'sub' / 'nested.txt').read_text(encoding='utf-8'), 'nested')

                # Post-reboot detached state can be re-locked without password.
                hb.mounted.pop(str(docs))
                for item in list(docs.iterdir()):
                    if item.is_dir():
                        shutil.rmtree(item)
                    else:
                        item.unlink()
                self.assertEqual(core.get_folder_state(docs), 'detached_locked')
                core.lock_folder(str(docs))
                self.assertTrue((docs / core.CONFIG).is_file())
                self.assertFalse(hidden.exists())

    def test_linux_lifecycle(self) -> None:
        self._run_lifecycle('linux')

    def test_windows_lifecycle(self) -> None:
        self._run_lifecycle('windows')

    def test_file_uri_normalization(self) -> None:
        if os.name == 'nt':
            p = core.normalize_input_path('file:///C:/Users/My%20Folder')
            self.assertEqual(str(p), 'C:\\Users\\My Folder')
            p_uni = core.normalize_input_path('file:///C:/Users/caf%C3%A9%20%24vault')
            self.assertEqual(str(p_uni), 'C:\\Users\\café $vault')
        else:
            p = core.normalize_input_path('file:///tmp/My%20Folder')
            self.assertEqual(str(p), '/tmp/My Folder')
            p_uni = core.normalize_input_path('file:///tmp/caf%C3%A9%20%24vault')
            self.assertEqual(str(p_uni), '/tmp/café $vault')

    def test_windows_drive_root_trailing_quote_and_root_guard(self) -> None:
        from pathlib import PureWindowsPath
        captured: list[str] = []

        class _FakeWinPath(PureWindowsPath):
            def expanduser(self):
                return self
            def absolute(self):
                captured.append(str(self))
                return self

        with (
            mock.patch.object(core, 'IS_WINDOWS', True),
            mock.patch.object(core, 'Path', _FakeWinPath),
        ):
            p = core.normalize_input_path('D:\\"')
            self.assertEqual(str(p), 'D:\\')
            self.assertEqual(captured, ['D:\\'])
        with self.assertRaises(backends.VaultError):
            core.encrypt_folder('/', 'strongpassword')

    def test_symlink_in_source_aborts_and_restores(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = root / 'Docs'
            docs.mkdir()
            (docs / 'real.txt').write_text('keep me', encoding='utf-8')
            (docs / 'link').symlink_to(docs / 'real.txt')
            with (
                mock.patch.object(core, 'find_engine', return_value='gocryptfs'),
                mock.patch.object(core, 'is_mountpoint', return_value=False),
            ):
                with self.assertRaises(backends.VaultError):
                    core.encrypt_folder(str(docs), 'strongpassword')
            self.assertTrue((docs / 'real.txt').is_file())
            self.assertEqual((docs / 'real.txt').read_text(encoding='utf-8'), 'keep me')

    def test_non_empty_unmounted_folder_refuses_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = root / 'Docs'
            docs.mkdir()
            (docs / 'stray.txt').write_text('do not overwrite', encoding='utf-8')
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('conf\n', encoding='utf-8')
            with mock.patch.object(core, 'is_mountpoint', return_value=False):
                with self.assertRaises(backends.VaultError):
                    core.lock_folder(str(docs))
            self.assertEqual((docs / 'stray.txt').read_text(encoding='utf-8'), 'do not overwrite')
            self.assertTrue(hidden.is_dir())

    def test_password_min_length_and_double_encrypt_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            docs = Path(td) / 'Docs'
            docs.mkdir()
            with self.assertRaises(backends.VaultError):
                core.encrypt_folder(str(docs), 'short')
            (docs / core.CONFIG).write_text('conf\n', encoding='utf-8')
            with mock.patch.object(core, 'find_engine', return_value='gocryptfs'):
                with self.assertRaises(backends.VaultError):
                    core.encrypt_folder(str(docs), 'strongpassword')

    def test_legacy_format1_migration_and_relock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            leg = root / 'Legacy'
            leg.mkdir()
            (leg / core.CONFIG).write_text('conf\n', encoding='utf-8')
            (leg / '_data').mkdir()
            (leg / '_data' / 'note.txt').write_text('legacy ok', encoding='utf-8')
            (leg / core.MARKER).write_text(
                json.dumps({'format': 1, 'mountpoint': 'Legacy-decrypted', 'created': 1, 'engine': 'gocryptfs'}),
                encoding='utf-8',
            )
            leg_plain = root / 'Legacy-decrypted'
            leg_plain.mkdir()
            hb = _MockBackend(mode='linux')
            hb.passwords[str(leg)] = 'legacypass'
            with (
                mock.patch.object(core, 'engine_mount', side_effect=hb.mount),
                mock.patch.object(core, 'engine_unmount', side_effect=hb.unmount),
                mock.patch.object(core, 'engine_sync'),
                mock.patch.object(core, 'is_mountpoint', side_effect=hb.is_mountpoint),
                mock.patch.object(core, 'rename_with_retry', side_effect=hb.rename),
            ):
                self.assertEqual(core.get_folder_state(leg_plain), 'unlocked_legacy')
                core.unlock_folder(str(leg), 'legacypass')
                self.assertFalse(leg_plain.exists())
                self.assertEqual((leg / 'note.txt').read_text(encoding='utf-8'), 'legacy ok')
                self.assertEqual(json.loads((root / '.Legacy.foldervault' / core.MARKER).read_text())['format'], 2)
                core.lock_folder(str(leg))
                self.assertTrue((leg / core.CONFIG).is_file())
                self.assertFalse((root / '.Legacy.foldervault').exists())

    def test_windows_rename_retry_and_rmtree_readonly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            src = Path(td) / 'a'
            dst = Path(td) / 'b'
            src.mkdir()
            ro = src / 'readonly.txt'
            ro.write_text('x', encoding='utf-8')
            os.chmod(ro, 0o444)

            orig = os.rename
            calls = []
            def flaky_rename(s, d):
                calls.append((s, d))
                if len(calls) == 1:
                    raise PermissionError('transient Explorer lock')
                orig(s, d)

            with (
                mock.patch.object(backends, 'IS_WINDOWS', True),
                mock.patch.object(backends.os, 'rename', side_effect=flaky_rename),
                mock.patch.object(backends.time, 'sleep'),
            ):
                backends.rename_with_retry(src, dst)
            self.assertEqual(len(calls), 2)
            self.assertTrue(dst.is_dir())
            backends.rmtree_force(dst)
            self.assertFalse(dst.exists())


class TestUnmountAndWindowsBackend(unittest.TestCase):
    def test_engine_unmount_retries_and_changes_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mount_dir = Path(td) / 'Vault'
            mount_dir.mkdir()
            orig_cwd = os.getcwd()
            calls = []

            def fake_subproc(cmd, **kwargs):
                calls.append(cmd)
                if len(calls) == 1:
                    return subprocess.CompletedProcess(cmd, 1, '', 'Device or resource busy')
                return subprocess.CompletedProcess(cmd, 0, '', '')

            try:
                os.chdir(str(mount_dir))
                with (
                    mock.patch.object(backends, 'IS_WINDOWS', False),
                    mock.patch.object(backends, '_find_fusermount', return_value='fusermount3'),
                    mock.patch.object(backends.subprocess, 'run', side_effect=fake_subproc),
                    mock.patch.object(backends, 'is_mountpoint', return_value=True),
                    mock.patch.object(backends.time, 'sleep'),
                ):
                    backends.engine_unmount(mount_dir, check=True, retries=3)
                # Process cwd must have been moved off the mountpoint.
                self.assertEqual(Path(os.getcwd()).resolve(), Path(td).resolve())
                self.assertEqual(len(calls), 2)
            finally:
                os.chdir(orig_cwd)

    def test_windows_find_engine_fallback_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            exe = Path(td) / 'cppcryptfs' / 'cppcryptfsctl.exe'
            exe.parent.mkdir(parents=True)
            exe.write_text('stub', encoding='utf-8')
            with (
                mock.patch.object(backends, 'IS_WINDOWS', True),
                mock.patch.object(backends.shutil, 'which', return_value=None),
                mock.patch.dict(os.environ, {'ProgramFiles': td, 'ProgramFiles(x86)': '', 'LOCALAPPDATA': ''}),
            ):
                self.assertEqual(backends.find_engine(), str(exe))

    def test_windows_auto_starts_cppcryptfs_daemon_on_exit_code_2(self) -> None:
        calls = []

        def fake_subproc(cmd, **kwargs):
            calls.append(cmd)
            if len(calls) == 1:
                return subprocess.CompletedProcess(cmd, 2, '', 'cppcryptfs is not running')
            return subprocess.CompletedProcess(cmd, 0, 'X: C:\\Vault', '')

        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends, 'find_engine', return_value='C:\\cppcryptfs\\cppcryptfsctl.exe'),
            mock.patch.object(backends, '_start_cppcryptfs_daemon', return_value=True) as start_mock,
            mock.patch.object(backends.subprocess, 'run', side_effect=fake_subproc),
            mock.patch.object(backends.time, 'sleep'),
        ):
            res = backends._run_cppcryptfsctl(['--list'], check=True)
            self.assertEqual(res.returncode, 0)
            start_mock.assert_called_once()
            self.assertEqual(len(calls), 2)

    @unittest.skipIf(os.name == 'nt', 'Linux /proc/self/mountinfo only')
    def test_linux_mountinfo_decoding(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            target = Path(td) / 'My Folder'
            target.mkdir()
            encoded = str(target).replace(' ', '\\040')
            content = f'100 50 0:42 / {encoded} rw - fuse.gocryptfs /src rw\n'
            orig_read_text = Path.read_text

            def fake_read_text(self, *args, **kwargs):
                if str(self) == '/proc/self/mountinfo':
                    return content
                return orig_read_text(self, *args, **kwargs)

            with mock.patch.object(Path, 'read_text', fake_read_text):
                self.assertTrue(backends._linux_mountinfo_contains(target))


if __name__ == '__main__':
    unittest.main()
