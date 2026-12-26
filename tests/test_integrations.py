"""Extensive tests for all file-manager integrations, menu detection, and installers."""
from __future__ import annotations

import ast
import configparser
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

from foldervault import menu

REPO_ROOT = Path(__file__).resolve().parent.parent


class _FakeItem:
    def __init__(self, path: Path | str | None, *, is_dir: bool = True):
        self._path = str(path) if path is not None else None
        self._is_dir = is_dir

    def is_directory(self) -> bool:
        return self._is_dir

    def get_location(self):
        path = self._path

        class _Loc:
            def get_path(self):
                return path

        return _Loc()


def _load_fm_extension(rel_path: str, module_name: str, fake_ismount, launch_spy=None):
    fake_gi = types.ModuleType('gi')
    fake_repo = types.ModuleType('gi.repository')
    fake_fm = types.ModuleType(module_name)
    fake_gobject = types.ModuleType('GObject')

    class MenuProvider:
        pass

    class GObjectBase:
        pass

    class MenuItem:
        def __init__(self, name: str, label: str, tip: str):
            self.name = name
            self.label = label
            self.tip = tip
            self.callbacks: dict[str, list] = {}

        def connect(self, sig, cb, *args):
            self.callbacks.setdefault(sig, []).append((cb, args))

        def emit_activate(self):
            for cb, args in self.callbacks.get('activate', []):
                cb(self, *args)

    fake_fm.MenuProvider = MenuProvider
    fake_fm.MenuItem = MenuItem
    fake_gobject.GObject = GObjectBase
    setattr(fake_repo, module_name, fake_fm)
    fake_repo.GObject = fake_gobject
    fake_gi.repository = fake_repo

    spec = importlib.util.spec_from_file_location(f'test_{module_name}', REPO_ROOT / rel_path)
    mod = importlib.util.module_from_spec(spec)
    patches = [
        mock.patch.dict(sys.modules, {'gi': fake_gi, 'gi.repository': fake_repo}),
        mock.patch.object(menu, '_is_mountpoint', side_effect=fake_ismount),
    ]
    if launch_spy is not None:
        patches.append(mock.patch.object(menu, 'launch_action', side_effect=launch_spy))
    with patches[0], patches[1]:
        if len(patches) == 3:
            with patches[2]:
                spec.loader.exec_module(mod)
        else:
            spec.loader.exec_module(mod)
    return mod.FolderVaultExtension()


class TestPythonFileManagerExtensions(unittest.TestCase):
    EXTENSIONS = (
        ('integrations/nautilus/foldervault.py', 'Nautilus', False),
        ('integrations/nautilus/foldervault.py', 'Nautilus', True),   # Nautilus 3 (window, files)
        ('integrations/nemo/foldervault.py', 'Nemo', True),
        ('integrations/caja/foldervault.py', 'Caja', True),
    )

    def test_all_python_files_parse_cleanly(self) -> None:
        files = list(REPO_ROOT.rglob('*.py')) + list(REPO_ROOT.rglob('*.pyw'))
        self.assertGreaterEqual(len(files), 10)
        for p in files:
            ast.parse(p.read_text(encoding='utf-8'), filename=str(p.relative_to(REPO_ROOT)))

    def test_all_states_and_callbacks_for_nautilus_nemo_caja(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            # Include spaces, Unicode, $, and parentheses in folder names.
            folder_name = 'My $100 Docs (café)'
            normal = root / 'Plain Folder'
            normal.mkdir()

            locked = root / 'Locked Vault'
            locked.mkdir()
            (locked / menu.CONFIG).write_text('conf\n', encoding='utf-8')

            unlocked = root / folder_name
            unlocked.mkdir()
            hidden_unlocked = root / f'.{folder_name}.foldervault'
            hidden_unlocked.mkdir()
            (hidden_unlocked / menu.CONFIG).write_text('conf\n', encoding='utf-8')
            (hidden_unlocked / menu.MARKER).write_text(json.dumps({'name': folder_name}), encoding='utf-8')

            detached = root / 'Detached'
            detached.mkdir()
            hidden_detached = root / '.Detached.foldervault'
            hidden_detached.mkdir()
            (hidden_detached / menu.CONFIG).write_text('conf\n', encoding='utf-8')
            (hidden_detached / menu.MARKER).write_text(json.dumps({'name': 'Detached'}), encoding='utf-8')

            legacy_cipher = root / 'Legacy'
            legacy_cipher.mkdir()
            (legacy_cipher / menu.CONFIG).write_text('conf\n', encoding='utf-8')
            legacy_plain = root / 'Legacy-decrypted'
            legacy_plain.mkdir()

            mounted = {os.path.normpath(str(unlocked))}
            is_mounted = lambda p: os.path.normpath(p) in mounted

            cases = [
                (normal, ['encrypt']),
                (locked, ['unlock']),
                (unlocked, ['lock']),
                (hidden_unlocked, ['lock']),
                (detached, ['unlock', 'lock']),
                (hidden_detached, ['unlock']),
                (legacy_plain, ['lock']),
            ]

            for rel, mod_name, pass_window in self.EXTENSIONS:
                launched: list[tuple[str, str]] = []
                ext = _load_fm_extension(rel, mod_name, is_mounted, launch_spy=lambda a, p: launched.append((a, p)))
                with (
                    mock.patch.object(menu, '_is_mountpoint', side_effect=is_mounted),
                    mock.patch.object(menu, 'launch_action', side_effect=lambda a, p: launched.append((a, p))),
                ):
                    def call(items):
                        return ext.get_file_items(object(), items) if pass_window else ext.get_file_items(items)

                    # Guard rails: empty, None, file, multi-select, remote URI
                    self.assertEqual(call([]), [])
                    self.assertEqual(call(None), [])
                    self.assertEqual(call([_FakeItem(normal, is_dir=False)]), [])
                    self.assertEqual(call([_FakeItem(normal), _FakeItem(locked)]), [])
                    self.assertEqual(call([_FakeItem(None)]), [])
                    self.assertEqual(ext.get_file_items(), [])

                    for target, expected_actions in cases:
                        launched.clear()
                        items = call([_FakeItem(target)])
                        self.assertEqual(
                            [i.label for i in items],
                            [
                                'Lock Folder' if a in ('encrypt', 'lock') else 'Unlock Folder'
                                for a in expected_actions
                            ],
                            f'{mod_name} label mismatch on {target.name}',
                        )
                        self.assertEqual(
                            [i.name for i in items],
                            [f'FolderVault::{a.title()}' for a in expected_actions],
                            f'{mod_name} mismatch on {target.name}',
                        )
                        for item in items:
                            item.emit_activate()
                        self.assertEqual(
                            launched,
                            [(a, str(target)) for a in expected_actions],
                            f'{mod_name} callback mismatch on {target.name}',
                        )

    def test_launch_action_runs_detached_with_parent_cwd(self) -> None:
        with tempfile.TemporaryDirectory() as fake_home:
            home = Path(fake_home)
            bin_dir = home / '.local' / 'bin'
            bin_dir.mkdir(parents=True)
            exe = bin_dir / 'foldervault'
            exe.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
            exe.chmod(0o755)
            target = home / 'Parent Dir' / 'My Secret $Vault'
            target.mkdir(parents=True)

            with (
                mock.patch.object(Path, 'home', return_value=home),
                mock.patch.object(menu.subprocess, 'Popen') as popen_mock,
            ):
                menu.launch_action('toggle', target.as_uri())
                popen_mock.assert_called_once()
                args, kwargs = popen_mock.call_args
                self.assertEqual(args[0], [str(exe), 'toggle', str(target)])
                self.assertEqual(kwargs['cwd'], str(target.parent))
                self.assertTrue(kwargs['start_new_session'])
                self.assertTrue(kwargs['close_fds'])
                log_text = (home / '.cache' / 'foldervault' / 'launcher.log').read_text(encoding='utf-8')
                self.assertIn('toggle', log_text)
                if os.name != 'nt':
                    import stat
                    cache_mode = stat.S_IMODE((home / '.cache' / 'foldervault').stat().st_mode)
                    log_mode = stat.S_IMODE((home / '.cache' / 'foldervault' / 'launcher.log').stat().st_mode)
                    self.assertEqual(cache_mode & 0o077, 0)
                    self.assertEqual(log_mode & 0o077, 0)

    def test_menu_rejects_corrupt_or_traversal_marker_and_remote_uri(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            hidden = root / '.Docs.foldervault'
            hidden.mkdir()
            (hidden / menu.CONFIG).write_text('conf\n', encoding='utf-8')
            marker = hidden / menu.MARKER

            marker.write_text('[]', encoding='utf-8')
            self.assertEqual(menu.plain_for_hidden_cipher(str(hidden)), str(root / 'Docs'))
            self.assertEqual(menu.get_menu_actions(str(hidden))[0][0], 'unlock')

            for bad_name in ('../outside', 'nested\\outside', '..', '.', '', 123):
                marker.write_text(json.dumps({'name': bad_name}), encoding='utf-8')
                self.assertEqual(menu.plain_for_hidden_cipher(str(hidden)), str(root / 'Docs'))

            self.assertEqual(menu.get_menu_actions('file://remote.example/tmp/dir'), [])

    def test_cross_os_prompts_messages_and_ui_consistency(self) -> None:
        from foldervault import app as fv_app
        from foldervault.ui import theme

        # Static toggle labels must match across Dolphin, Thunar, and Windows Explorer.
        dolphin_raw = (REPO_ROOT / 'integrations/dolphin/foldervault.desktop').read_text(encoding='utf-8')
        thunar_raw = (REPO_ROOT / 'integrations/thunar/install_action.py').read_text(encoding='utf-8')
        win_raw = (REPO_ROOT / 'scripts/windows/install.ps1').read_text(encoding='utf-8')
        for text in (dolphin_raw, thunar_raw, win_raw):
            self.assertIn('FolderVault (Lock / Unlock)', text)

        # Shared UI constants must be used by both GTK and Tk frontends.
        gtk_src = (REPO_ROOT / 'foldervault/ui/gtk.py').read_text(encoding='utf-8')
        tk_src = (REPO_ROOT / 'foldervault/ui/tk.py').read_text(encoding='utf-8')
        for symbol in (
            'DIALOG_TITLE_PREFIX',
            'LABEL_PASSWORD',
            'LABEL_CONFIRM_PASSWORD',
            'BTN_CONTINUE',
            'BTN_CANCEL',
            'BTN_OK',
            'ERR_ENTER_PASSWORD',
            'ERR_PASSWORD_MISMATCH',
            'ERROR_HEADING',
            'find_asset',
        ):
            self.assertIn(symbol, gtk_src, f'gtk.py missing {symbol}')
            self.assertIn(symbol, tk_src, f'tk.py missing {symbol}')
        self.assertNotIn('notify-send', gtk_src)
        self.assertNotIn('notify-send', tk_src)

        # execute_action() must emit uniform prompt tuples and Action: path notifications.
        prompts: list[tuple[str, str, bool]] = []
        notes: list[tuple[str, str]] = []

        def fake_prompt(title: str, prompt: str, confirm: bool):
            prompts.append((title, prompt, confirm))
            return 'correcthorse'

        with (
            mock.patch.object(fv_app, 'get_folder_state', return_value='normal'),
            mock.patch.object(fv_app, 'encrypt_folder', return_value={'plain': '/tmp/Docs'}),
        ):
            fv_app.execute_action('toggle', '/tmp/Docs', fake_prompt, lambda t, m: notes.append((t, m)))
        with (
            mock.patch.object(fv_app, 'get_folder_state', return_value='locked_inplace'),
            mock.patch.object(fv_app, 'unlock_folder', return_value='/tmp/Docs'),
        ):
            fv_app.execute_action('toggle', '/tmp/Docs', fake_prompt, lambda t, m: notes.append((t, m)))
        with (
            mock.patch.object(fv_app, 'get_folder_state', return_value='unlocked_inplace'),
            mock.patch.object(fv_app, 'lock_folder', return_value='/tmp/Docs'),
        ):
            fv_app.execute_action('toggle', '/tmp/Docs', fake_prompt, lambda t, m: notes.append((t, m)))

        self.assertEqual(prompts, [(*theme.PROMPT_ENCRYPT, True), (*theme.PROMPT_UNLOCK, False)])
        self.assertEqual(notes, [
            (theme.APP_NAME, 'Encrypted and unlocked: /tmp/Docs'),
            (theme.APP_NAME, 'Unlocked: /tmp/Docs'),
            (theme.APP_NAME, 'Locked: /tmp/Docs'),
        ])

        # Verify GTK4 SVG eye builder produces valid eye and eye-off SVGs.
        from foldervault.ui import gtk as gtk_mod
        svg_hidden = gtk_mod._build_eye_svg(False).decode('utf-8')
        svg_shown = gtk_mod._build_eye_svg(True).decode('utf-8')
        ET.fromstring(svg_hidden)
        ET.fromstring(svg_shown)
        self.assertNotIn('<line', svg_hidden)
        self.assertIn('<line', svg_shown)

    def test_menu_tooltips_are_uniform_across_states(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            normal = root / 'Normal'
            normal.mkdir()
            locked = root / 'Locked'
            locked.mkdir()
            (locked / menu.CONFIG).write_text('conf\n', encoding='utf-8')
            unlocked = root / 'Unlocked'
            unlocked.mkdir()
            hidden = root / '.Unlocked.foldervault'
            hidden.mkdir()
            (hidden / menu.CONFIG).write_text('conf\n', encoding='utf-8')
            legacy = root / 'Legacy'
            legacy.mkdir()
            (legacy / menu.CONFIG).write_text('conf\n', encoding='utf-8')
            legacy_plain = root / 'Legacy-decrypted'
            legacy_plain.mkdir()

            with mock.patch.object(menu, '_is_mountpoint', side_effect=lambda p: os.path.normpath(p) == os.path.normpath(str(unlocked))):
                lock_tips = {
                    menu.get_menu_actions(str(unlocked))[0][2],
                    menu.get_menu_actions(str(hidden))[0][2],
                    menu.get_menu_actions(str(legacy_plain))[0][2],
                }
                unlock_tips = {
                    menu.get_menu_actions(str(locked))[0][2],
                }
                self.assertEqual(lock_tips, {'Lock this folder without asking for your password'})
                self.assertEqual(unlock_tips, {'Unlock this folder with your password'})
                self.assertEqual(menu.get_menu_actions(str(normal))[0][2], 'Set a password and protect this folder')


class TestDolphinAndThunarAndWindows(unittest.TestCase):
    def test_dolphin_desktop_structure_and_substitution(self) -> None:
        raw = (REPO_ROOT / 'integrations/dolphin/foldervault.desktop').read_text(encoding='utf-8')
        cp = configparser.ConfigParser(interpolation=None)
        cp.read_string(raw)
        entry = cp['Desktop Entry']
        self.assertEqual(entry['Type'], 'Service')
        self.assertEqual(entry['MimeType'], 'inode/directory;')
        self.assertEqual(entry['X-KDE-Priority'], 'TopLevel')
        self.assertEqual(entry['Actions'], 'toggle;')
        self.assertEqual(entry['Icon'], 'foldervault')
        self.assertNotIn('X-KDE-Submenu', entry)
        action = cp['Desktop Action toggle']
        self.assertEqual(action['Exec'], '"__BIN__" toggle %f')
        self.assertEqual(action['Name'], 'FolderVault (Lock / Unlock)')
        self.assertEqual(action['Icon'], 'foldervault')

    def test_thunar_preserves_existing_actions_and_is_valid_xml(self) -> None:
        with tempfile.TemporaryDirectory() as fake_home:
            uca = Path(fake_home) / '.config' / 'thunar' / 'uca.xml'
            uca.parent.mkdir(parents=True)
            uca.write_text(
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<actions>\n'
                '  <action>\n'
                '    <icon>utilities-terminal</icon>\n'
                '    <name>Open Terminal Here</name>\n'
                '    <unique-id>existing-term</unique-id>\n'
                '    <command>exo-open --working-directory %f</command>\n'
                '  </action>\n'
                '</actions>\n',
                encoding='utf-8',
            )
            env = os.environ.copy()
            env['HOME'] = fake_home
            env['USERPROFILE'] = fake_home
            env['XDG_CONFIG_HOME'] = str(Path(fake_home) / '.config')
            bin_with_spaces = '/home/test user/.local/bin/foldervault'
            for _ in range(3):
                subprocess.run(
                    [sys.executable, '-B', str(REPO_ROOT / 'integrations/thunar/install_action.py'), bin_with_spaces],
                    env=env,
                    check=True,
                )
            root = ET.parse(uca).getroot()
            ids = [a.findtext('unique-id') for a in root.findall('action')]
            self.assertEqual(ids, ['existing-term', 'foldervault-toggle'])
            fv = [a for a in root.findall('action') if a.findtext('unique-id') == 'foldervault-toggle'][0]
            self.assertEqual(fv.findtext('name'), 'FolderVault (Lock / Unlock)')
            self.assertEqual(fv.findtext('icon'), 'foldervault')
            self.assertEqual(fv.findtext('command'), f'"{bin_with_spaces}" toggle %f')
            if shutil.which('xmllint'):
                subprocess.run(['xmllint', '--noout', str(uca)], check=True)

    def test_windows_launcher_handles_none_stdio_and_logs_errors(self) -> None:
        launcher = REPO_ROOT / 'integrations/windows-explorer/foldervault_launch.pyw'
        with tempfile.TemporaryDirectory() as td:
            copied = Path(td) / 'foldervault_launch.pyw'
            shutil.copy2(launcher, copied)
            fake_pkg = Path(td) / 'foldervault'
            fake_pkg.mkdir()
            (fake_pkg / '__init__.py').write_text('', encoding='utf-8')
            (fake_pkg / 'app.py').write_text(
                'import sys\n'
                'def main():\n'
                '    print("hello-from-pythonw")\n'
                '    sys.stderr.write("err-from-pythonw\\n")\n',
                encoding='utf-8',
            )
            code = (
                'import sys, runpy\n'
                'sys.stdout = None; sys.stderr = None\n'
                f'runpy.run_path({str(copied)!r}, run_name="__main__")\n'
            )
            res = subprocess.run([sys.executable, '-B', '-c', code], text=True, capture_output=True)
            self.assertEqual(res.returncode, 0, res.stderr)
            log_text = (Path(td) / 'launcher.log').read_text(encoding='utf-8')
            self.assertIn('hello-from-pythonw', log_text)
            self.assertIn('err-from-pythonw', log_text)

    def test_windows_scripts_checks(self) -> None:
        install_ps1 = (REPO_ROOT / 'scripts/windows/install.ps1').read_text(encoding='utf-8')
        deps_ps1 = (REPO_ROOT / 'scripts/windows/install_deps.ps1').read_text(encoding='utf-8')
        self.assertIn('`"%1`"', install_ps1)
        self.assertIn('[switch]$Verify', install_ps1)
        self.assertIn('function Invoke-Verify', install_ps1)
        self.assertIn("Version='2.3.1.1000'", deps_ps1)
        for forbidden in ('Invoke-WebRequest', 'Invoke-RestMethod', 'winget', 'choco', 'scoop', 'Start-Process'):
            self.assertNotIn(forbidden, deps_ps1)
        self.assertNotIn('releases/latest', deps_ps1)
        self.assertNotIn('WinFsp', deps_ps1)
        self.assertNotIn('WinFsp', install_ps1)
        # Ensure no accidental $var: PowerShell drive-qualifier interpolation (except $env:).
        import re
        for name, content in (('install.ps1', install_ps1), ('install_deps.ps1', deps_ps1)):
            bad = [m.group(0) for m in re.finditer(r'\$(?!env:)[A-Za-z_][A-Za-z0-9_]*:', content)]
            self.assertEqual(bad, [], f'Unsafe interpolation in {name}: {bad}')


class TestInstallers(unittest.TestCase):
    @unittest.skipIf(os.name == 'nt', 'Linux bash installer tests run on Linux')
    def test_linux_installer_all_file_managers_and_desktop_validate(self) -> None:
        subprocess.run(
            [
                'bash', '-n',
                str(REPO_ROOT / 'install.sh'),
                str(REPO_ROOT / 'uninstall.sh'),
                str(REPO_ROOT / 'scripts/linux/install.sh'),
                str(REPO_ROOT / 'scripts/linux/install_deps.sh'),
                str(REPO_ROOT / 'scripts/linux/uninstall.sh'),
            ],
            check=True,
        )
        with tempfile.TemporaryDirectory() as td:
            # Create a HOME containing special chars (& and spaces) to verify safe substitution.
            fake_home = Path(td) / 'home user & co'
            fake_home.mkdir()
            (fake_home / '.profile').write_text('# existing\n', encoding='utf-8')
            fake_bin = Path(td) / 'fakebin'
            fake_bin.mkdir()
            for tool in ('gocryptfs', 'fusermount3', 'nautilus', 'dolphin', 'nemo', 'caja', 'thunar'):
                stub = fake_bin / tool
                stub.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
                stub.chmod(0o755)

            env = os.environ.copy()
            env['HOME'] = str(fake_home)
            env['XDG_CONFIG_HOME'] = str(fake_home / '.config')
            env['PATH'] = f'{fake_bin}:/usr/bin:/bin'
            res = subprocess.run(
                ['bash', str(REPO_ROOT / 'scripts/linux/install.sh'), '--skip-deps'],
                env=env,
                text=True,
                capture_output=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            for fm in ('Nautilus', 'Dolphin', 'Nemo', 'Caja', 'Thunar'):
                self.assertIn(fm, res.stdout)

            expected = (
                '.local/bin/foldervault',
                '.local/lib/foldervault/__main__.py',
                '.local/lib/foldervault/backends.py',
                '.local/lib/foldervault/core.py',
                '.local/lib/foldervault/menu.py',
                '.local/lib/foldervault/ui/__init__.py',
                '.local/lib/foldervault/ui/theme.py',
                '.local/lib/foldervault/ui/gtk.py',
                '.local/lib/foldervault/ui/tk.py',
                '.local/share/applications/io.github.foldervault.FolderVault.desktop',
                '.local/share/icons/hicolor/scalable/apps/foldervault.svg',
                '.local/share/foldervault/assets/foldervault.svg',
                '.local/share/foldervault/assets/eye.svg',
                '.local/share/nautilus-python/extensions/foldervault.py',
                '.local/share/nemo-python/extensions/foldervault.py',
                '.local/share/caja-python/extensions/foldervault.py',
                '.local/share/kio/servicemenus/foldervault.desktop',
                '.local/share/kservices5/ServiceMenus/foldervault.desktop',
                '.config/thunar/uca.xml',
            )
            for rel in expected:
                self.assertTrue((fake_home / rel).is_file(), f'missing {rel}')

            # Ensure special chars in HOME (& and spaces) were substituted literally in Dolphin service menu.
            dolphin_desktop = (fake_home / '.local/share/kio/servicemenus/foldervault.desktop').read_text(encoding='utf-8')
            self.assertIn(str(fake_home / '.local/bin/foldervault'), dolphin_desktop)

            # Validate XDG desktop entry with desktop-file-validate if installed.
            if shutil.which('desktop-file-validate'):
                app_desktop = fake_home / '.local/share/applications/io.github.foldervault.FolderVault.desktop'
                subprocess.run(['desktop-file-validate', str(app_desktop)], check=True)

            # Verify PATH entry is idempotent.
            subprocess.run(
                ['bash', str(REPO_ROOT / 'scripts/linux/install.sh'), '--skip-deps'],
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
            )
            self.assertEqual((fake_home / '.profile').read_text(encoding='utf-8').count('FolderVault installer'), 1)

            # Standalone --verify passes on a complete install.
            verify_ok = subprocess.run(
                ['bash', str(REPO_ROOT / 'scripts/linux/install.sh'), '--verify'],
                env=env,
                text=True,
                capture_output=True,
            )
            self.assertEqual(verify_ok.returncode, 0, verify_ok.stdout + verify_ok.stderr)
            self.assertIn('[PASS]', verify_ok.stdout)
            self.assertIn('0 failed', verify_ok.stdout)

            # Standalone --verify fails when a required installed file is missing.
            (fake_home / '.local/share/nautilus-python/extensions/foldervault.py').unlink()
            verify_fail = subprocess.run(
                ['bash', str(REPO_ROOT / 'scripts/linux/install.sh'), '--verify'],
                env=env,
                text=True,
                capture_output=True,
            )
            self.assertNotEqual(verify_fail.returncode, 0)
            self.assertIn('[FAIL] Nautilus extension missing', verify_fail.stdout)

            # Uninstall removes app and integrations while preserving unrelated Thunar actions and vaults.
            vault_dir = fake_home / 'MyVault'
            vault_dir.mkdir()
            (vault_dir / 'gocryptfs.conf').write_text('keep', encoding='utf-8')
            uninst = subprocess.run(
                ['bash', str(REPO_ROOT / 'scripts/linux/uninstall.sh')],
                env=env,
                text=True,
                capture_output=True,
                check=True,
            )
            self.assertIn('removed', uninst.stdout.lower())
            self.assertFalse((fake_home / '.local/bin/foldervault').exists())
            self.assertFalse((fake_home / '.local/lib/foldervault').exists())
            self.assertFalse((fake_home / '.local/share/icons/hicolor/scalable/apps/foldervault.svg').exists())
            self.assertFalse((fake_home / '.local/share/foldervault/assets').exists())
            self.assertTrue((vault_dir / 'gocryptfs.conf').is_file())
            uca_root = ET.parse(fake_home / '.config/thunar/uca.xml').getroot()
            self.assertEqual(
                [a.findtext('unique-id') for a in uca_root.findall('action')],
                [],
            )

    @unittest.skipIf(os.name == 'nt', 'Linux bash installer tests run on Linux')
    def test_linux_install_deps_all_package_managers(self) -> None:
        pm_expected = {
            'pacman': ('gocryptfs', 'fuse3', 'python', 'python-gobject', 'gtk4', 'nautilus-python'),
            'apt-get': ('gocryptfs', 'fuse3', 'python3', 'python3-gi', 'gir1.2-gtk-4.0', 'python3-nautilus'),
            'dnf': ('gocryptfs', 'fuse3', 'python3', 'python3-gobject', 'gtk4', 'nautilus-python'),
            'zypper': ('gocryptfs', 'fuse3', 'python3', 'python3-gobject', 'typelib-1_0-Gtk-4_0', 'python3-nautilus'),
            'xbps-install': ('gocryptfs', 'fuse3', 'python3', 'python3-gobject', 'gtk4', 'nautilus-python'),
            'apk': ('gocryptfs', 'fuse3', 'python3', 'py3-gobject3', 'gtk4.0'),
        }
        bash_bin = shutil.which('bash') or '/bin/bash'
        for pm, pkgs in pm_expected.items():
            with tempfile.TemporaryDirectory() as td:
                fakebin = Path(td)
                for tool in (pm, 'nautilus'):
                    p = fakebin / tool
                    p.write_text('#!/bin/sh\nexit 0\n', encoding='utf-8')
                    p.chmod(0o755)
                for tool in ('bash', 'id', 'grep'):
                    for d in ('/usr/bin', '/bin'):
                        src = Path(d) / tool
                        if src.exists():
                            (fakebin / tool).symlink_to(src)
                            break
                res = subprocess.run(
                    [bash_bin, str(REPO_ROOT / 'scripts/linux/install_deps.sh'), '--dry-run'],
                    env={'PATH': str(fakebin), 'HOME': td},
                    text=True,
                    capture_output=True,
                    check=True,
                )
                self.assertIn(f'Detected package manager: {pm}', res.stdout)
                for pkg in pkgs:
                    self.assertIn(pkg, res.stdout, f'{pm} missing {pkg}')


if __name__ == '__main__':
    unittest.main()
