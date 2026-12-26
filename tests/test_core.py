"""Unit tests for FolderVault core vault operations and OS backends."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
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
    def test_stale_placeholder_does_not_block_unlock_then_lock(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plain = root / 'Docs'
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('conf', encoding='utf-8')
            (hidden / '_data').mkdir()
            placeholder = root / f'.Docs.foldervault-empty-{os.getpid()}'
            placeholder.mkdir()
            hb = _MockBackend()
            hb.passwords[str(hidden)] = 'correcthorse'
            with (
                mock.patch.object(core, 'engine_mount', side_effect=hb.mount),
                mock.patch.object(core, 'engine_unmount', side_effect=hb.unmount),
                mock.patch.object(core, 'is_mountpoint', side_effect=hb.is_mountpoint),
                mock.patch.object(core, 'rename_with_retry', side_effect=hb.rename),
                mock.patch.object(core, 'set_hidden'), mock.patch.object(core, 'engine_sync'),
            ):
                core.unlock_folder(str(hidden), 'correcthorse')
                core.lock_folder(str(plain))
            self.assertTrue((plain / core.CONFIG).is_file())

    def test_hidden_path_recovery_unlock_and_lock_return_plain_path(self) -> None:
        for operation in ('unlock', 'lock'):
            with self.subTest(operation=operation), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                plain = root / 'Docs'
                hidden = root / '.Docs.foldervault'
                hidden.mkdir()
                (hidden / core.CONFIG).write_text('conf', encoding='utf-8')
                (hidden / '_data').mkdir()
                (root / f'.Docs.foldervault-empty-{os.getpid()}').mkdir()
                hb = _MockBackend()
                hb.passwords[str(hidden)] = 'correcthorse'
                if operation == 'lock':
                    # A mounted view exists at a different path; recovery should
                    # still resolve and return the intended plain path.
                    plain.mkdir()
                    hb.mounted[str(plain)] = str(hidden)
                with (
                    mock.patch.object(core, 'engine_mount', side_effect=hb.mount),
                    mock.patch.object(core, 'engine_unmount', side_effect=hb.unmount),
                    mock.patch.object(core, 'is_mountpoint', side_effect=hb.is_mountpoint),
                    mock.patch.object(core, 'rename_with_retry', side_effect=hb.rename),
                    mock.patch.object(core, 'set_hidden'), mock.patch.object(core, 'engine_sync'),
                ):
                    result = core.unlock_folder(str(hidden), 'correcthorse') if operation == 'unlock' else core.lock_folder(str(hidden))
                self.assertEqual(result, str(plain))

    def test_lock_from_hidden_path_after_interrupted_restore_returns_plain(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plain = root / 'Docs'
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('conf', encoding='utf-8')
            (hidden / 'cipher-data').write_bytes(b'cipher')
            (root / '.Docs.foldervault-empty-1').mkdir()
            result = core.lock_folder(str(hidden))
            self.assertEqual(result, str(plain))
            self.assertTrue((plain / core.CONFIG).is_file())
            self.assertFalse(hidden.exists())

    def test_folder_operation_decorator_preserves_keyword_path_names(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / 'Docs'
            folder.mkdir()
            with mock.patch.object(core, 'find_engine', return_value='gocryptfs'), \
                    mock.patch.object(core, '_walk_manifest', return_value=[]), \
                    mock.patch.object(core, 'engine_init', side_effect=backends.VaultError('stop')):
                with self.assertRaisesRegex(backends.VaultError, 'stop'):
                    core.encrypt_folder(source=str(folder), password='longpassword')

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
                original_engine_config = (hidden / core.CONFIG).read_bytes()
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
                self.assertEqual((docs / core.CONFIG).read_bytes(), original_engine_config)
                self.assertFalse(hidden.exists())
                self.assertEqual(core.get_folder_state(docs), 'locked_inplace')

                # Wrong password rolls back cleanly.
                with self.assertRaises(backends.VaultError):
                    core.unlock_folder(str(docs), 'wrongpass')
                self.assertTrue((docs / core.CONFIG).is_file())
                self.assertEqual((docs / core.CONFIG).read_bytes(), original_engine_config)
                self.assertFalse(hidden.exists())
                self.assertEqual(json.loads((docs / core.MARKER).read_text())['state'], 'locked')

                # Toggle on locked folder -> unlock with single password prompt.
                fv_app.execute_action('toggle', str(docs), prompt_fn, lambda _t, _m: None)
                self.assertEqual(prompts, [('Unlock folder', False)])
                self.assertEqual((docs / 'secret.txt').read_text(encoding='utf-8'), f'payload-{mode}')
                self.assertEqual((docs / 'sub' / 'nested.txt').read_text(encoding='utf-8'), 'nested')

                # Re-lock after a successful unlock uses the existing engine config.
                prompts.clear()
                fv_app.execute_action('toggle', str(docs), prompt_fn, lambda _t, _m: None)
                self.assertEqual(prompts, [])
                self.assertEqual((docs / core.CONFIG).read_bytes(), original_engine_config)
                self.assertEqual(core.get_folder_state(docs), 'locked_inplace')
                fv_app.execute_action('toggle', str(docs), prompt_fn, lambda _t, _m: None)
                self.assertEqual(prompts, [('Unlock folder', False)])
                self.assertEqual((docs / 'secret.txt').read_text(encoding='utf-8'), f'payload-{mode}')
                self.assertEqual((root / '.Docs.foldervault' / core.CONFIG).read_bytes(), original_engine_config)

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

    def test_encrypt_mount_failure_restores_original_tree(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = root / 'Docs'
            docs.mkdir()
            (docs / 'nested').mkdir()
            (docs / 'nested' / 'important.txt').write_bytes(b'original bytes\x00')

            with (
                mock.patch.object(core, 'find_engine', return_value='gocryptfs'),
                mock.patch.object(core, 'is_mountpoint', return_value=False),
                mock.patch.object(core, 'engine_init', side_effect=lambda cipher, _pw: (cipher / core.CONFIG).write_text('conf')),
                mock.patch.object(core, 'engine_mount', side_effect=backends.VaultError('mount failed')),
                mock.patch.object(core, 'set_hidden'),
            ):
                with self.assertRaisesRegex(backends.VaultError, 'mount failed'):
                    core.encrypt_folder(str(docs), 'strongpassword')

            self.assertEqual((docs / 'nested' / 'important.txt').read_bytes(), b'original bytes\x00')
            self.assertFalse((root / '.Docs.foldervault').exists())
            self.assertFalse((root / f'.Docs.foldervault-source-{os.getpid()}').exists())

    def test_unlock_failed_mount_restores_locked_cipher_in_place(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cipher = root / 'Locked'
            cipher.mkdir()
            (cipher / core.CONFIG).write_text('conf', encoding='utf-8')
            (cipher / 'ciphertext').write_bytes(b'keep ciphertext')
            with (
                mock.patch.object(core, 'is_mountpoint', return_value=False),
                mock.patch.object(core, 'engine_mount', side_effect=backends.VaultError('bad password')),
            ):
                with self.assertRaisesRegex(backends.VaultError, 'bad password'):
                    core.unlock_folder(str(cipher), 'wrongpassword')

            self.assertTrue((cipher / core.CONFIG).is_file())
            self.assertEqual((cipher / 'ciphertext').read_bytes(), b'keep ciphertext')
            self.assertFalse((root / '.Locked.foldervault').exists())

    def test_windows_unlock_waits_until_mount_is_visible(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            plain = Path(td) / 'Docs'
            plain.mkdir()
            (plain / core.CONFIG).write_text('conf', encoding='utf-8')
            checks = iter((False, False, True))
            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, 'engine_mount'),
                mock.patch.object(core, 'is_mountpoint', side_effect=lambda _path: next(checks)) as mount_check,
                mock.patch.object(core.time, 'sleep'),
            ):
                result = core.unlock_folder(str(plain), 'correcthorse')
            self.assertEqual(mount_check.call_count, 3)
            self.assertEqual(result, str(plain))
            self.assertTrue((plain.parent / '.Docs.foldervault' / core.CONFIG).is_file())

    def test_windows_unlock_reports_mount_that_never_becomes_visible(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            plain = Path(td) / 'Docs'
            plain.mkdir()
            (plain / core.CONFIG).write_text('conf', encoding='utf-8')
            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, 'engine_mount'),
                mock.patch.object(core, 'is_mountpoint', return_value=False),
                mock.patch.object(core.time, 'sleep'),
            ):
                with self.assertRaisesRegex(backends.VaultError, 'mount did not become visible'):
                    core.unlock_folder(str(plain), 'correcthorse')
            self.assertTrue((plain / core.CONFIG).is_file())
            self.assertFalse((plain.parent / '.Docs.foldervault').exists())

    def test_windows_unlock_rolls_back_when_mount_stays_unreadable(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            plain = Path(td) / 'Docs'
            plain.mkdir()
            (plain / core.CONFIG).write_text('conf', encoding='utf-8')
            mounted = {'value': False}

            def fake_mount(_cipher, _plain, _pw):
                mounted['value'] = True

            def fake_unmount(_plain, **_kwargs):
                mounted['value'] = False

            orig_listdir = os.listdir

            def fake_listdir(target):
                if Path(target) == plain and mounted['value']:
                    raise OSError('Location is not available')
                return orig_listdir(target)

            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, 'engine_mount', side_effect=fake_mount),
                mock.patch.object(core, 'engine_unmount', side_effect=fake_unmount),
                mock.patch.object(core, 'is_mountpoint', side_effect=lambda _path: mounted['value']),
                mock.patch.object(core.os, 'listdir', side_effect=fake_listdir),
                mock.patch.object(core.time, 'sleep'),
            ):
                with self.assertRaisesRegex(backends.VaultError, 'Location is not available'):
                    core.unlock_folder(str(plain), 'correcthorse')
            self.assertFalse(mounted['value'])
            self.assertTrue((plain / core.CONFIG).is_file())
            self.assertFalse((plain.parent / '.Docs.foldervault').exists())

    def test_encrypt_keep_unlocked_remount_failure_restores_locked_vault(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = root / 'Docs'
            docs.mkdir()
            (docs / 'secret.txt').write_text('data', encoding='utf-8')
            hb = _MockBackend(mode='windows')
            mount_calls = {'count': 0}

            def fail_second_mount(cipher, plain, pw):
                mount_calls['count'] += 1
                if mount_calls['count'] == 2:
                    raise backends.VaultError('mount failed on reopen')
                hb.mount(cipher, plain, pw)

            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, 'find_engine', return_value='cppcryptfsctl.exe'),
                mock.patch.object(core, 'set_hidden', side_effect=hb.set_hidden),
                mock.patch.object(core, 'engine_init', side_effect=hb.init),
                mock.patch.object(core, 'engine_mount', side_effect=fail_second_mount),
                mock.patch.object(core, 'engine_unmount', side_effect=hb.unmount),
                mock.patch.object(core, 'engine_sync'),
                mock.patch.object(core, 'is_mountpoint', side_effect=hb.is_mountpoint),
                mock.patch.object(core, 'rename_with_retry', side_effect=hb.rename),
            ):
                with self.assertRaisesRegex(backends.VaultError, 'mount failed on reopen'):
                    core.encrypt_folder(str(docs), 'correcthorse', keep_unlocked=True)
            self.assertTrue((docs / core.CONFIG).is_file())
            self.assertFalse((root / '.Docs.foldervault').exists())

    def test_encrypt_rollback_unmounts_before_deleting_cipher_and_preserves_error(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = root / 'tester'
            docs.mkdir()
            (docs / 'important.txt').write_text('keep me', encoding='utf-8')
            hidden = root / '.tester.foldervault'
            events: list[str] = []

            def fake_init(cipher, _pw):
                (cipher / core.CONFIG).write_text('conf', encoding='utf-8')

            def fake_mount(_cipher, _plain, _pw):
                events.append('mount')

            def fake_unmount(_plain, **_kwargs):
                events.append('unmount')

            def fake_rmtree(path):
                events.append(f'rmtree:{Path(path).name}')

            orig_exists = Path.exists

            def fake_exists(self):
                # Simulate Windows Path.exists() returning False on a dead Dokany reparse point
                # while os.path.lexists() still reports True.
                if self == docs and 'mount' in events:
                    return False
                return orig_exists(self)

            def fake_copy(_src, _dst):
                raise backends.VaultError('copy failed while mounted')

            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, 'find_engine', return_value='cppcryptfsctl.exe'),
                mock.patch.object(core, 'set_hidden'),
                mock.patch.object(core, 'engine_init', side_effect=fake_init),
                mock.patch.object(core, 'engine_mount', side_effect=fake_mount),
                mock.patch.object(core, 'engine_unmount', side_effect=fake_unmount),
                mock.patch.object(core, '_copy_contents', side_effect=fake_copy),
                mock.patch.object(core, 'is_mountpoint', side_effect=lambda p: p == docs and 'mount' in events),
                mock.patch.object(core, 'rmtree_force', side_effect=fake_rmtree),
                mock.patch.object(Path, 'exists', new=fake_exists),
                mock.patch.object(core.time, 'sleep'),
            ):
                with self.assertRaises(backends.VaultError) as ctx:
                    core.encrypt_folder(str(docs), 'correcthorse')

            msg = str(ctx.exception)
            self.assertIn('copy failed while mounted', msg)
            self.assertIn('.tester.foldervault-source-', msg)
            self.assertNotIn('WinError 183', msg)
            self.assertEqual(events, ['mount', 'unmount'])
            # Backing cipher directory must NOT be deleted while src is still mounted.
            self.assertTrue(hidden.is_dir())
            staging_dirs = list(root.glob('.tester.foldervault-source-*'))
            self.assertEqual(len(staging_dirs), 1)
            self.assertEqual((staging_dirs[0] / 'important.txt').read_text(encoding='utf-8'), 'keep me')

    def test_encrypt_rollback_cleans_dead_unmounted_mount_dir_and_restores_source(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            docs = root / 'tester'
            docs.mkdir()
            (docs / 'important.txt').write_text('keep me', encoding='utf-8')
            mounted = {'value': False}
            orig_exists = Path.exists

            def fake_init(cipher, _pw):
                (cipher / core.CONFIG).write_text('conf', encoding='utf-8')

            def fake_mount(_cipher, _plain, _pw):
                mounted['value'] = True
                raise backends.VaultError('boom after mount')

            def fake_unmount(_plain, **_kwargs):
                mounted['value'] = False

            def fake_exists(self):
                if self == docs and mounted['value']:
                    return False
                return orig_exists(self)

            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, 'find_engine', return_value='cppcryptfsctl.exe'),
                mock.patch.object(core, 'set_hidden'),
                mock.patch.object(core, 'clear_hidden') as clear_hidden_mock,
                mock.patch.object(core, 'engine_init', side_effect=fake_init),
                mock.patch.object(core, 'engine_mount', side_effect=fake_mount),
                mock.patch.object(core, 'engine_unmount', side_effect=fake_unmount),
                mock.patch.object(core, 'is_mountpoint', side_effect=lambda p: p == docs and mounted['value']),
                mock.patch.object(Path, 'exists', new=fake_exists),
                mock.patch.object(core.time, 'sleep'),
            ):
                with self.assertRaisesRegex(backends.VaultError, 'boom after mount'):
                    core.encrypt_folder(str(docs), 'correcthorse')

            self.assertFalse(mounted['value'])
            self.assertTrue((docs / 'important.txt').is_file())
            self.assertEqual((docs / 'important.txt').read_text(encoding='utf-8'), 'keep me')
            clear_hidden_mock.assert_called_once_with(docs)
            self.assertFalse((root / '.tester.foldervault').exists())
            self.assertEqual(list(root.glob('.tester.foldervault-source-*')), [])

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

    def test_corrupt_marker_cannot_crash_or_redirect_state_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('conf', encoding='utf-8')
            marker_path = hidden / core.MARKER

            marker_path.write_text('[]', encoding='utf-8')
            self.assertEqual(core.get_folder_state(hidden), 'hidden_cipher_unmounted')
            self.assertEqual(core.plain_for_hidden_cipher(hidden), root / 'Docs')
            marker_path.write_text(json.dumps({'name': '../outside'}), encoding='utf-8')
            self.assertEqual(core.plain_for_hidden_cipher(hidden), root / 'Docs')
            marker_path.write_text(json.dumps({'name': 'nested\\outside'}), encoding='utf-8')
            self.assertEqual(core.plain_for_hidden_cipher(hidden), root / 'Docs')
            marker_path.write_text(json.dumps({'mountpoint': 12345}), encoding='utf-8')
            self.assertIsNone(core.find_cipher_for_plain(root / 'Docs-decrypted'))
            self.assertEqual(core.get_folder_state(root / 'Docs-decrypted'), 'normal')

    def test_legacy_format1_marker_rejects_path_traversal(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            vault_parent = root / 'vaults'
            vault_parent.mkdir()
            outside_empty = root / 'outside_empty'
            outside_empty.mkdir()
            cipher = vault_parent / 'Legacy'
            cipher.mkdir()
            (cipher / core.CONFIG).write_text('conf\n', encoding='utf-8')
            (cipher / core.MARKER).write_text(
                json.dumps({'format': 1, 'mountpoint': '../outside_empty'}),
                encoding='utf-8',
            )
            with (
                mock.patch.object(core, 'is_mountpoint', return_value=False),
                mock.patch.object(core, 'engine_mount'),
                mock.patch.object(core, '_wait_for_mount'),
                mock.patch.object(core, 'set_hidden'),
            ):
                core.unlock_folder(str(cipher), 'correcthorse')
            self.assertTrue(outside_empty.is_dir(), 'legacy marker traversal must not remove outside dir')

    def test_rejects_non_local_file_uri_and_unsafe_passwords(self) -> None:
        with self.assertRaisesRegex(backends.VaultError, 'non-local file URI'):
            core.normalize_input_path('file://attacker.example/tmp/vault')
        if os.name == 'nt':
            self.assertEqual(core.normalize_input_path('file://localhost/C:/tmp/vault'), Path(r'C:\tmp\vault'))
        else:
            self.assertEqual(core.normalize_input_path('file://localhost/tmp/vault'), Path('/tmp/vault'))
        for bad_pw in ('', 'short', 'line1\nline2', 'line1\rline2', 'nul\0byte123'):
            self.assertIsNotNone(core.validate_new_password(bad_pw))
        self.assertIsNone(core.validate_new_password('validpass'))
        with tempfile.TemporaryDirectory() as td:
            docs = Path(td) / 'Docs'
            docs.mkdir()
            with self.assertRaisesRegex(backends.VaultError, 'newline or NUL'):
                core.encrypt_folder(str(docs), 'validpass\ninjected')

    def test_broken_symlink_at_plain_blocks_restore_and_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plain = root / 'Docs'
            plain.symlink_to(root / 'nonexistent-target')
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('conf', encoding='utf-8')
            (root / '.Docs.foldervault-empty-1').mkdir()
            with mock.patch.object(core, 'is_mountpoint', return_value=False):
                with self.assertRaisesRegex(backends.VaultError, 'not a regular directory'):
                    core._restore_cipher_in_place(plain, hidden)
                with self.assertRaisesRegex(backends.VaultError, 'destination already exists'):
                    core.recover_interrupted_restore(plain)

    def test_interrupted_lock_rename_recovers_and_is_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plain = root / 'Docs'
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('encrypted-config', encoding='utf-8')
            (hidden / 'cipher-data').write_bytes(b'only encrypted copy')
            placeholder = root / f'.Docs.foldervault-empty-{os.getpid()}'
            placeholder.mkdir()

            # This is the exact disk layout after the first rename and before
            # the second rename in _restore_cipher_in_place.
            self.assertFalse(plain.exists())
            self.assertTrue(hidden.is_dir())
            self.assertEqual(core.get_folder_state(plain), 'detached_locked')

            self.assertTrue(core.recover_interrupted_restore(plain))
            self.assertEqual(core.get_folder_state(plain), 'locked_inplace')
            self.assertEqual((plain / 'cipher-data').read_bytes(), b'only encrypted copy')
            self.assertFalse(placeholder.exists())
            self.assertFalse(core.recover_interrupted_restore(plain))

    def test_hard_kill_between_renames_leaves_recoverable_cipher(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plain = root / 'Docs'
            plain.mkdir()
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('conf', encoding='utf-8')
            (hidden / 'cipher-data').write_bytes(b'preserved')
            child = (
                'import os,sys; from pathlib import Path; from foldervault import core; '
                'plain,hidden=Path(sys.argv[1]),Path(sys.argv[2]); calls=[0]; '
                'defx=None; '
                'exec("def rename(src,dst):\\n    calls[0]+=1\\n    os.rename(src,dst)\\n'
                '    if calls[0]==1: os._exit(71)"); '
                'core.rename_with_retry=rename; core.is_mountpoint=lambda p:False; '
                'exec("def run():\\n    with core._folder_operation_lock(plain):\\n '
                '        core._restore_cipher_in_place(plain,hidden)\\nrun()")'
            )
            env = dict(os.environ)
            env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1])
            result = subprocess.run(
                [sys.executable, '-B', '-c', child, str(plain), str(hidden)],
                env=env, capture_output=True, text=True,
            )
            self.assertEqual(result.returncode, 71, result.stderr)
            self.assertFalse(plain.exists())
            self.assertTrue(hidden.is_dir())
            self.assertEqual(core.get_folder_state(plain), 'detached_locked')
            self.assertTrue(core.recover_interrupted_restore(plain))
            self.assertEqual((plain / 'cipher-data').read_bytes(), b'preserved')
            self.assertEqual(core.get_folder_state(plain), 'locked_inplace')

    def test_second_process_is_refused_during_folder_operation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            folder = Path(td) / 'Docs'
            folder.mkdir()
            lock_root = Path(td) / 'locks-home'
            lock_root.mkdir()
            child = (
                'import sys,time; from foldervault.core import _folder_operation_lock; '
                'from pathlib import Path; '
                'with_lock=None; '
                'exec("with _folder_operation_lock(Path(sys.argv[1])):\\n '
                ' print(\\"LOCKED\\",flush=True); time.sleep(30)")'
            )
            env_overrides = {
                'LOCALAPPDATA': str(lock_root),
                'XDG_RUNTIME_DIR': str(lock_root),
                'XDG_CACHE_HOME': str(lock_root),
            }
            env = dict(os.environ)
            env.update(env_overrides)
            env['PYTHONPATH'] = str(Path(__file__).resolve().parents[1])
            with mock.patch.dict(os.environ, env_overrides):
                first = subprocess.Popen(
                    [sys.executable, '-B', '-c', child, str(folder)], env=env,
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                )
                try:
                    self.assertEqual(first.stdout.readline().strip(), 'LOCKED')
                    with self.assertRaisesRegex(backends.VaultError, 'operation is active'):
                        with core._folder_operation_lock(folder):
                            pass
                finally:
                    first.kill()
                    first.wait(timeout=5)
                    first.stdout.close()
                    first.stderr.close()
                with core._folder_operation_lock(folder):
                    self.assertEqual(list(Path(td).glob('.foldervault-operation-*.lock')), [])
                lock_files = list(lock_root.rglob('.foldervault-operation-*.lock'))
                self.assertEqual(len(lock_files), 1)

    def test_interrupted_lock_recovery_preserves_non_empty_destination(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plain = root / 'Docs'
            plain.mkdir()
            (plain / 'user-file').write_text('preserve', encoding='utf-8')
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('encrypted-config', encoding='utf-8')
            placeholder = root / f'.Docs.foldervault-empty-{os.getpid()}'
            placeholder.mkdir()

            with self.assertRaisesRegex(backends.VaultError, 'destination already exists'):
                core.recover_interrupted_restore(plain)
            self.assertEqual((plain / 'user-file').read_text(encoding='utf-8'), 'preserve')
            self.assertTrue((hidden / core.CONFIG).is_file())
            self.assertTrue(placeholder.is_dir())

    def test_interrupted_lock_can_be_unlocked_after_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plain = root / 'Docs'
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('conf', encoding='utf-8')
            (hidden / '_data').mkdir()
            placeholder = root / f'.Docs.foldervault-empty-{os.getpid()}'
            placeholder.mkdir()
            hb = _MockBackend()
            hb.passwords[str(hidden)] = 'correcthorse'
            with (
                mock.patch.object(core, 'engine_mount', side_effect=hb.mount),
                mock.patch.object(core, 'is_mountpoint', side_effect=hb.is_mountpoint),
                mock.patch.object(core, 'rename_with_retry', side_effect=hb.rename),
                mock.patch.object(core, 'set_hidden'),
            ):
                result = core.unlock_folder(str(plain), 'correcthorse')
            self.assertEqual(result, str(plain))
            self.assertTrue(plain.is_dir())
            self.assertFalse(placeholder.exists())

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
    def test_linux_engine_commands_and_password_never_in_argv(self) -> None:
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            if kwargs.get('pass_fds'):
                fd = kwargs['pass_fds'][0]
                chunks = []
                while True:
                    chunk = os.read(fd, 256)
                    if not chunk:
                        break
                    chunks.append(chunk)
                self.assertTrue(
                    b''.join(chunks) == b'correct horse\n',
                    'backend did not receive the expected password over the inherited pipe',
                )
            return subprocess.CompletedProcess(cmd, 0, '', '')

        cipher = Path('/tmp/cipher path')
        plain = Path('/tmp/plain path')
        with (
            mock.patch.object(backends, 'IS_WINDOWS', False),
            mock.patch.object(backends, 'find_engine', return_value='/usr/bin/gocryptfs'),
            mock.patch.object(backends.subprocess, 'run', side_effect=fake_run),
        ):
            backends.engine_init(cipher, 'correct horse')
            backends.engine_mount(cipher, plain, 'correct horse')

        self.assertEqual(len(calls), 2)
        init_cmd, init_kwargs = calls[0]
        mount_cmd, mount_kwargs = calls[1]
        self.assertEqual(init_cmd[:2], ['/usr/bin/gocryptfs', '-passfile'])
        self.assertEqual(init_cmd[2], '/proc/self/fd/' + init_cmd[2].rsplit('/', 1)[1])
        self.assertEqual(init_cmd[3:], ['-init', str(cipher)])
        self.assertEqual(mount_cmd[1], '-passfile')
        self.assertEqual(mount_cmd[2], '/proc/self/fd/' + mount_cmd[2].rsplit('/', 1)[1])
        self.assertEqual(mount_cmd[3:], [str(cipher), str(plain)])
        for cmd, kwargs in calls:
            self.assertNotIn('correct horse', ' '.join(cmd), 'password was exposed in process arguments')
            self.assertEqual(kwargs['stdin'], subprocess.DEVNULL)
            self.assertTrue(kwargs['pass_fds'])

    def test_linux_engine_surfaces_command_failure(self) -> None:
        with (
            mock.patch.object(backends, 'IS_WINDOWS', False),
            mock.patch.object(backends, 'find_engine', return_value='gocryptfs'),
            mock.patch.object(backends.subprocess, 'run', return_value=subprocess.CompletedProcess(
                ['gocryptfs'], 1, '', 'bad password')),
        ):
            with self.assertRaisesRegex(backends.VaultError, 'bad password'):
                backends.engine_mount(Path('/cipher'), Path('/plain'), 'password1')

    def test_backend_rejects_newline_password_and_handles_timeout(self) -> None:
        with mock.patch.object(backends, 'IS_WINDOWS', False):
            with self.assertRaisesRegex(backends.VaultError, 'newline or NUL'):
                backends.run_with_pass(['gocryptfs', '-init', '/tmp/x'], 'abc\ndefgh')
            with mock.patch.object(
                backends.subprocess,
                'run',
                side_effect=subprocess.TimeoutExpired(['gocryptfs'], 120),
            ):
                with self.assertRaisesRegex(backends.VaultError, 'timed out'):
                    backends.run_with_pass(['gocryptfs', '-init', '/tmp/x'], 'correcthorse')
        with mock.patch.object(backends, 'IS_WINDOWS', True), \
                mock.patch.object(backends, 'find_engine', return_value='cppcryptfsctl.exe'):
            with self.assertRaisesRegex(backends.VaultError, 'newline or NUL'):
                backends._run_cppcryptfsctl(['--init=C:\\x'], password='abc\ndefgh')
            with mock.patch.object(
                backends.subprocess,
                'run',
                side_effect=subprocess.TimeoutExpired(['cppcryptfsctl.exe'], 120),
            ):
                with self.assertRaisesRegex(backends.VaultError, 'timed out'):
                    backends._run_cppcryptfsctl(['--list'])

    def test_windows_engine_command_contracts(self) -> None:
        calls = []

        def fake_run(cmd, **kwargs):
            calls.append((cmd, kwargs))
            return subprocess.CompletedProcess(cmd, 0, b'', b'')

        cipher = Path(r'C:\Vault data')
        plain = Path(r'C:\Vault mount')
        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends, 'find_engine', return_value=r'C:\cppcryptfs\cppcryptfsctl.exe'),
            mock.patch.object(backends.subprocess, 'run', side_effect=fake_run),
        ):
            backends.engine_init(cipher, 'secret pass')
            backends.engine_mount(cipher, plain, 'secret pass')
            backends.engine_unmount(plain)

        self.assertEqual([c[0][1:] for c in calls], [
            [f'--init={cipher}'],
            [f'--mount={cipher}', f'--drive={plain}'],
            [f'--unmount={plain}'],
            ['--list'],
        ])
        for cmd, kwargs in calls:
            self.assertEqual(cmd[0], r'C:\cppcryptfs\cppcryptfsctl.exe')
            self.assertEqual(kwargs.get('creationflags'), getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        self.assertEqual(calls[0][1]['input'], b'secret pass\n')
        self.assertEqual(calls[1][1]['input'], b'secret pass\n')
        self.assertNotIn('secret pass', ' '.join(calls[0][0]), 'password was exposed in process arguments')
        self.assertNotIn('secret pass', ' '.join(calls[1][0]), 'password was exposed in process arguments')

    def test_windows_unmount_reports_failure_when_mount_remains(self) -> None:
        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends, '_run_cppcryptfsctl', return_value=subprocess.CompletedProcess(
                ['ctl'], 1, '', 'mount busy')) as run_mock,
            mock.patch.object(backends, 'is_mountpoint', return_value=True),
            mock.patch.object(backends.time, 'sleep'),
        ):
            with self.assertRaisesRegex(backends.VaultError, 'mount busy'):
                backends.engine_unmount(Path(r'C:\Vault'), retries=2)
        self.assertEqual(run_mock.call_count, 2)

    def test_windows_unmount_retries_success_until_mount_is_gone(self) -> None:
        mount_states = iter((True, False))
        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends, '_run_cppcryptfsctl', return_value=subprocess.CompletedProcess(
                ['ctl'], 0, '', '')) as run_mock,
            mock.patch.object(backends, 'is_mountpoint', side_effect=lambda _path: next(mount_states)),
            mock.patch.object(backends.time, 'sleep'),
        ):
            result = backends.engine_unmount(Path(r'C:\Vault'), retries=2)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(run_mock.call_count, 2)

    def test_windows_list_contains_exact_path_matching(self) -> None:
        stdout = '\n'.join([
            'A:',
            'X:',
            r'C:\Users\jayes\Downloads\test',
            r'C:\Users\jayes\Downloads\tester',
            r'C:\Users\alice\Downloads\test2   C:\Users\alice\Downloads\.test2.foldervault',
            r'C:\Users\alice\Downloads\test\sub   C:\Users\alice\Downloads\.sub.foldervault',
            r'C:\Users\alice\Downloads\.test.foldervault',
            r'Z:\   C:\Vaults\Work',
        ])
        # Unmounted available slots must NOT be treated as mounted.
        self.assertFalse(backends._windows_list_contains(stdout, 'A:'))
        self.assertFalse(backends._windows_list_contains(stdout, 'X:'))
        self.assertFalse(backends._windows_list_contains(stdout, r'C:\Users\jayes\Downloads\test'))
        self.assertFalse(backends._windows_list_contains(stdout, r'C:\Users\jayes\Downloads\tester'))
        # Prefix/child/hidden collisions must NOT match.
        self.assertFalse(backends._windows_list_contains(stdout, r'C:\Users\alice\Downloads\test'))
        # Actively mounted lines (with backing cipher path) MUST match.
        self.assertTrue(backends._windows_list_contains(stdout, r'C:\Users\alice\Downloads\test2'))
        self.assertTrue(backends._windows_list_contains(stdout, r'Z:\\'))

        stdout_with_spaces = r'C:\Users\My User\Downloads\test\   C:\Users\My User\Downloads\.test.foldervault'
        self.assertTrue(backends._windows_list_contains(stdout_with_spaces, r'C:\Users\My User\Downloads\test'))
        self.assertFalse(backends._windows_list_contains(stdout_with_spaces, r'C:\Users\My User\Downloads\tes'))

        mounted_folder = r'C:\Users\jayes\Downloads\tester' + '\t' + r'C:\Users\jayes\Downloads\.tester.foldervault'
        self.assertTrue(backends._windows_list_contains(mounted_folder, r'C:\Users\jayes\Downloads\tester'))

    def test_windows_is_mountpoint_prefers_list_over_stale_reparse_point(self) -> None:
        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends.os.path, 'ismount', return_value=True),
            mock.patch.object(
                backends,
                '_run_cppcryptfsctl',
                return_value=subprocess.CompletedProcess(
                    ['ctl'], 0, 'X:\nC:\\Users\\jayes\\Downloads\\tester\n', ''
                ),
            ),
        ):
            self.assertFalse(backends.is_mountpoint(Path(r'C:\Users\jayes\Downloads\tester')))

    def test_windows_is_mountpoint_does_not_autostart_daemon(self) -> None:
        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends.os.path, 'ismount', return_value=False),
            mock.patch.object(
                backends,
                '_run_cppcryptfsctl',
                return_value=subprocess.CompletedProcess(['ctl'], 2, '', ''),
            ) as run_mock,
        ):
            self.assertFalse(backends.is_mountpoint(Path(r'C:\Vault')))
        run_mock.assert_called_once_with(['--list'], check=False, auto_start=False)

    def test_windows_unmount_success_but_mount_persists_is_error(self) -> None:
        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends, '_run_cppcryptfsctl', return_value=subprocess.CompletedProcess(
                ['ctl'], 0, '', '')) as run_mock,
            mock.patch.object(backends, 'is_mountpoint', return_value=True),
            mock.patch.object(backends.time, 'sleep'),
        ):
            with self.assertRaisesRegex(backends.VaultError, 'still mounted'):
                backends.engine_unmount(Path(r'C:\Vault'), retries=2)
        self.assertEqual(run_mock.call_count, 2)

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
                    mock.patch.object(backends, 'is_mountpoint', side_effect=lambda _p: len(calls) < 2),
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
                return subprocess.CompletedProcess(cmd, 2, b'', 'cppcryptfs is not running'.encode('utf-16-le'))
            return subprocess.CompletedProcess(cmd, 0, 'X: C:\\Vault'.encode('utf-16-le'), b'')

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

    def test_windows_start_daemon_flags_and_exit_code_2_message(self) -> None:
        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends, '_find_cppcryptfs_gui', return_value=r'C:\cppcryptfs\cppcryptfs.exe'),
            mock.patch.object(backends.subprocess, 'Popen') as popen_mock,
        ):
            self.assertTrue(backends._start_cppcryptfs_daemon())
        flags = popen_mock.call_args.kwargs.get('creationflags', 0)
        detached = getattr(subprocess, 'DETACHED_PROCESS', 0)
        no_window = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        if detached and no_window:
            self.assertFalse((flags & detached) and (flags & no_window))

        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends, 'find_engine', return_value=r'C:\cppcryptfs\cppcryptfsctl.exe'),
            mock.patch.object(backends, '_start_cppcryptfs_daemon', return_value=False),
            mock.patch.object(
                backends.subprocess,
                'run',
                return_value=subprocess.CompletedProcess(['ctl'], 2, b'', b''),
            ),
        ):
            with self.assertRaisesRegex(backends.VaultError, 'Could not connect to cppcryptfs.exe'):
                backends._run_cppcryptfsctl(['--mount=a', '--drive=b'], check=True)

    def test_windows_decodes_utf16le_cppcryptfsctl_output(self) -> None:
        from pathlib import PureWindowsPath

        class _FakeWinPath(PureWindowsPath):
            def absolute(self):
                return self

        raw_list = (
            'A:\r\n'
            'C:\\Users\\jayes\\Downloads\\tester\r\n'
            'C:\\Users\\café\\Docs C:\\Users\\café\\.Docs.foldervault\r\n'
        ).encode('utf-16-le')
        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends, 'find_engine', return_value=r'C:\cppcryptfs\cppcryptfsctl.exe'),
            mock.patch.object(
                backends.subprocess,
                'run',
                return_value=subprocess.CompletedProcess(['ctl'], 0, raw_list, b''),
            ),
        ):
            self.assertFalse(backends.is_mountpoint(_FakeWinPath(r'C:\Users\jayes\Downloads\tester')))
            self.assertTrue(backends.is_mountpoint(_FakeWinPath(r'C:\Users\café\Docs')))

        raw_err = 'Password incorrect.'.encode('utf-16-le')
        with (
            mock.patch.object(backends, 'IS_WINDOWS', True),
            mock.patch.object(backends, 'find_engine', return_value=r'C:\cppcryptfs\cppcryptfsctl.exe'),
            mock.patch.object(
                backends.subprocess,
                'run',
                return_value=subprocess.CompletedProcess(['ctl'], 1, b'', raw_err),
            ),
        ):
            with self.assertRaisesRegex(backends.VaultError, '^Password incorrect\\.$'):
                backends._run_cppcryptfsctl(['--mount=a', '--drive=b'], password='wrongpass')

    def test_windows_encrypt_wait_for_mount_reports_encrypt_and_handles_scandir_winerror2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            plain = Path(td) / 'Docs'
            plain.mkdir()
            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, 'is_mountpoint', return_value=True),
                mock.patch.object(core.os, 'listdir', return_value=[]),
                mock.patch.object(Path, 'iterdir', side_effect=FileNotFoundError(2, 'The system cannot find the file specified')),
            ):
                core._wait_for_mount(plain, operation='Encrypt')

            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, 'is_mountpoint', return_value=False),
                mock.patch.object(core.time, 'sleep'),
            ):
                with self.assertRaisesRegex(backends.VaultError, '^Encrypt failed: mount did not become visible'):
                    core._wait_for_mount(plain, operation='Encrypt')

    def test_windows_restore_removes_stale_dokany_volume_mountpoint_only(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plain = root / 'Docs'
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / core.CONFIG).write_text('conf', encoding='utf-8')
            fake_stat = type('FakeStat', (), {'st_reparse_tag': core._IO_REPARSE_TAG_MOUNT_POINT})()

            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, 'is_mountpoint', return_value=False),
                mock.patch.object(core, '_path_lexists', return_value=True),
                mock.patch.object(Path, 'is_symlink', return_value=False),
                mock.patch.object(Path, 'exists', return_value=False),
                mock.patch.object(core.os, 'lstat', return_value=fake_stat),
                mock.patch.object(core.os, 'readlink', return_value='\\\\?\\Volume{d6cc17c5-173c-4085-bce7-964f1e9f5de9}\\'),
                mock.patch.object(core.os, 'rmdir') as rmdir_mock,
                mock.patch.object(core, 'rename_with_retry') as rename_mock,
            ):
                core._restore_cipher_in_place(plain, hidden)
            rmdir_mock.assert_called_once_with(plain)
            rename_mock.assert_called_once_with(hidden, plain)

            # A junction pointing to a regular folder must NOT be removed.
            with (
                mock.patch.object(core, 'IS_WINDOWS', True),
                mock.patch.object(core, '_path_lexists', return_value=True),
                mock.patch.object(Path, 'is_symlink', return_value=False),
                mock.patch.object(Path, 'exists', return_value=False),
                mock.patch.object(core.os, 'lstat', return_value=fake_stat),
                mock.patch.object(core.os, 'readlink', return_value=r'C:\Users\alice\Other'),
            ):
                self.assertFalse(core._is_stale_volume_mountpoint(plain))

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
