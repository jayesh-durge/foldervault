#!/usr/bin/env bash
set -euo pipefail

HOME_DIR="${HOME:?HOME must be set}"
DATA_HOME="${XDG_DATA_HOME:-$HOME_DIR/.local/share}"
CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME_DIR/.config}"

rm -f -- "$HOME_DIR/.local/bin/foldervault" \
    "$HOME_DIR/.local/share/applications/foldervault.desktop" \
    "$DATA_HOME/applications/io.github.foldervault.FolderVault.desktop" \
    "$DATA_HOME/nautilus-python/extensions/foldervault.py" \
    "$DATA_HOME/nemo-python/extensions/foldervault.py" \
    "$DATA_HOME/caja-python/extensions/foldervault.py" \
    "$DATA_HOME/kio/servicemenus/foldervault.desktop" \
    "$DATA_HOME/kservices5/ServiceMenus/foldervault.desktop"

if [ -f "$CONFIG_HOME/thunar/uca.xml" ]; then
    python3 - "$CONFIG_HOME/thunar/uca.xml" <<'PY'
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

path = Path(sys.argv[1])
tree = ET.parse(path)
root = tree.getroot()
for action in list(root.findall('action')):
    if action.findtext('unique-id') == 'foldervault-toggle':
        root.remove(action)
if hasattr(ET, 'indent'):
    ET.indent(tree, space='  ')
tree.write(path, encoding='utf-8', xml_declaration=True)
PY
fi

rm -rf -- "$HOME_DIR/.local/lib/foldervault"
printf '%s\n' 'FolderVault application and integrations removed.' \
    'User configuration, logs, and encrypted folders were preserved.'
