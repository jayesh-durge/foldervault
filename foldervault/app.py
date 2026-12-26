#!/usr/bin/env python3
"""CLI and GUI entry point for FolderVault."""
from __future__ import annotations

import argparse

from . import __version__
from .core import encrypt_folder, get_folder_state, lock_folder, unlock_folder
from .ui.theme import APP_NAME, PROMPT_ENCRYPT, PROMPT_UNLOCK


def execute_action(action: str, path: str, prompt_fn, notify_fn) -> None:
    """Route encrypt / unlock / lock / toggle actions cleanly by folder state."""
    if action == 'lock':
        result = lock_folder(path)
        notify_fn(APP_NAME, f'Locked: {result}')
        return
    if action == 'unlock':
        pw = prompt_fn(*PROMPT_UNLOCK, False)
        if pw is None:
            return
        result = unlock_folder(path, pw)
        notify_fn(APP_NAME, f'Unlocked: {result}')
        return
    # 'encrypt' and 'toggle' inspect current state so a single menu item works everywhere.
    state = get_folder_state(path)
    if state in ('unlocked_inplace', 'unlocked_legacy', 'hidden_cipher_mounted'):
        result = lock_folder(path)
        notify_fn(APP_NAME, f'Locked: {result}')
    elif state in ('locked_inplace', 'detached_locked', 'hidden_cipher_unmounted'):
        pw = prompt_fn(*PROMPT_UNLOCK, False)
        if pw is None:
            return
        result = unlock_folder(path, pw)
        notify_fn(APP_NAME, f'Unlocked: {result}')
    else:
        pw = prompt_fn(*PROMPT_ENCRYPT, True)
        if pw is None:
            return
        result = encrypt_folder(path, pw)
        notify_fn(APP_NAME, f'Encrypted and unlocked: {result["plain"]}')


def main() -> None:
    parser = argparse.ArgumentParser(prog='foldervault')
    parser.add_argument('--version', action='version', version=f'%(prog)s {__version__}')
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('encrypt', 'unlock', 'lock', 'toggle', 'status'):
        p = sub.add_parser(action)
        p.add_argument('path')
    args = parser.parse_args()

    if args.action == 'status':
        print(get_folder_state(args.path))
        return

    try:
        from .ui.gtk import run_gtk
    except (ImportError, ValueError, OSError):
        from .ui.tk import run_tk
        run_tk(args.action, args.path, execute_action)
    else:
        run_gtk(args.action, args.path, execute_action)


if __name__ == '__main__':
    main()
