"""Opt-in-to-capability integration checks against the installed gocryptfs binary.

Initialization runs on any Linux host with gocryptfs. Mount lifecycle checks
run only when the host exposes FUSE, so regular unit-test runs stay safe in
containers and CI workers without /dev/fuse.
"""
from __future__ import annotations

import os
import json
import shutil
import stat
import tempfile
import unittest
from pathlib import Path

from foldervault import backends, core


HAS_GOCRYPTFS = os.name == 'posix' and shutil.which('gocryptfs') is not None
HAS_FUSE = HAS_GOCRYPTFS and Path('/dev/fuse').exists()


@unittest.skipUnless(HAS_GOCRYPTFS, 'requires Linux/POSIX gocryptfs binary')
class TestRealGocryptfs(unittest.TestCase):
    def test_real_engine_initialization_keeps_password_out_of_config(self) -> None:
        with tempfile.TemporaryDirectory(prefix='foldervault-init-') as td:
            cipher = Path(td) / 'cipher space café'
            cipher.mkdir(mode=0o700)
            password = 'foldervault integration password'

            backends.engine_init(cipher, password)

            config = cipher / core.CONFIG
            self.assertTrue(config.is_file(), 'gocryptfs did not create its engine config')
            config_bytes = config.read_bytes()
            self.assertFalse(password.encode() in config_bytes, 'plaintext password leaked into config')
            self.assertIsInstance(json.loads(config_bytes), dict, 'gocryptfs config is not valid JSON')
            if os.name != 'nt':
                mode = stat.S_IMODE(config.stat().st_mode)
                self.assertEqual(mode & 0o077, 0, 'gocryptfs config is accessible by group/other')
                self.assertTrue(mode & stat.S_IRUSR, 'owner cannot read gocryptfs config')

    @unittest.skipUnless(HAS_FUSE, 'requires /dev/fuse for real mount lifecycle')
    def test_real_encrypt_unlock_relock_cycle_preserves_engine_config(self) -> None:
        with tempfile.TemporaryDirectory(prefix='foldervault-cycle-') as td:
            root = Path(td)
            folder = root / 'My $Vault (café)'
            folder.mkdir()
            (folder / 'empty').mkdir()
            (folder / 'binary.dat').write_bytes(bytes(range(256)) * 257)
            (folder / 'nested').mkdir()
            (folder / 'nested' / 'unicode.txt').write_text('Löck 🔐', encoding='utf-8')
            password = 'foldervault real integration password'

            result = core.encrypt_folder(str(folder), password, keep_unlocked=True)
            self.assertTrue(result['unlocked'])
            hidden = root / f'.{folder.name}{core.HIDDEN_SUFFIX}'
            original_config = (hidden / core.CONFIG).read_bytes()

            core.lock_folder(str(folder))
            self.assertEqual((folder / core.CONFIG).read_bytes(), original_config)
            self.assertEqual(core.get_folder_state(folder), 'locked_inplace')

            with self.assertRaises(backends.VaultError):
                core.unlock_folder(str(folder), 'incorrect password')
            self.assertEqual((folder / core.CONFIG).read_bytes(), original_config)
            self.assertEqual(core.get_folder_state(folder), 'locked_inplace')

            core.unlock_folder(str(folder), password)
            self.assertEqual((folder / 'binary.dat').read_bytes(), bytes(range(256)) * 257)
            self.assertEqual((folder / 'nested' / 'unicode.txt').read_text(encoding='utf-8'), 'Löck 🔐')
            core.lock_folder(str(folder))
            self.assertEqual((folder / core.CONFIG).read_bytes(), original_config)

            core.unlock_folder(str(folder), password)
            self.assertEqual((folder / 'binary.dat').read_bytes(), bytes(range(256)) * 257)
            core.lock_folder(str(folder))
            self.assertEqual((folder / core.CONFIG).read_bytes(), original_config)


if __name__ == '__main__':
    unittest.main()
