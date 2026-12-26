"""Shared UI constants, color palette, and asset lookup for GTK4 and Tkinter frontends."""
from __future__ import annotations

import os
from pathlib import Path

APP_NAME = 'FolderVault'
DIALOG_TITLE_PREFIX = 'FolderVault \u2014 '

PROMPT_ENCRYPT = ('Encrypt folder', 'Create a password (8+ characters).')
PROMPT_UNLOCK = ('Unlock folder', 'Enter your vault password.')

LABEL_PASSWORD = 'Password'
LABEL_CONFIRM_PASSWORD = 'Confirm password'
BTN_CONTINUE = 'Continue'
BTN_CANCEL = 'Cancel'
BTN_OK = 'OK'

ERR_ENTER_PASSWORD = 'Enter a password.'
ERR_PASSWORD_MISMATCH = 'Passwords do not match.'
ERROR_HEADING = 'Action could not complete'

MASK_CHAR = '\u2022'  # •

# Shared visual palette (aligned across GTK4 and Tkinter dialogs).
BG = '#FFFFFF'
FOOTER_BG = '#F9FAFB'
DIVIDER = '#E5E7EB'
BORDER = '#D1D5DB'
BORDER_FOCUS = '#2563EB'
TEXT = '#111827'
SUBTEXT = '#4B5563'
LABEL = '#374151'
MUTED_ICON = '#6B7280'
ICON_HOVER_BG = '#F3F4F6'
BTN_HOVER_BG = '#F3F4F6'
BTN_ACTIVE_BG = '#E5E7EB'
BTN_SECONDARY_TEXT = '#1F2937'
PRIMARY = '#2563EB'
PRIMARY_HOVER = '#1D4ED8'
PRIMARY_ACTIVE = '#1E40AF'
ERROR = '#B91C1C'
ERROR_BG = '#FEF2F2'
ERROR_BORDER = '#FECACA'


def find_asset(filename: str) -> Path | None:
    """Locate a bundled asset in source checkout, Windows install, or XDG layout."""
    root = Path(__file__).resolve().parents[2]
    candidates = [root / 'assets' / filename]
    if os.name != 'nt':
        data_home = Path(os.environ.get('XDG_DATA_HOME', str(Path.home() / '.local' / 'share')))
        candidates.append(data_home / 'foldervault' / 'assets' / filename)
        if filename == 'foldervault.svg':
            candidates.append(data_home / 'icons' / 'hicolor' / 'scalable' / 'apps' / 'foldervault.svg')
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None
