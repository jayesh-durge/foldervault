"""Register FolderVault as a Thunar (XFCE) custom action in uca.xml."""
import sys
import xml.etree.ElementTree as ET
import os
from pathlib import Path


def install_thunar_action(bin_path: str):
    config_home = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config')))
    uca_path = config_home / 'thunar' / 'uca.xml'
    uca_path.parent.mkdir(parents=True, exist_ok=True)
    if uca_path.is_file():
        tree = ET.parse(uca_path)
        root = tree.getroot()
    else:
        root = ET.Element('actions')
        tree = ET.ElementTree(root)

    for action in root.findall('action'):
        uid = action.find('unique-id')
        if uid is not None and uid.text == 'foldervault-toggle':
            cmd = action.find('command')
            if cmd is not None:
                cmd.text = f'"{bin_path}" toggle %f'
            break
    else:
        action = ET.SubElement(root, 'action')
        ET.SubElement(action, 'icon').text = 'security-high'
        ET.SubElement(action, 'name').text = 'FolderVault (Encrypt / Lock / Unlock)'
        ET.SubElement(action, 'submenu').text = ''
        ET.SubElement(action, 'unique-id').text = 'foldervault-toggle'
        ET.SubElement(action, 'command').text = f'"{bin_path}" toggle %f'
        ET.SubElement(action, 'description').text = 'Encrypt, unlock, or lock this folder in-place'
        ET.SubElement(action, 'range').text = '*'
        ET.SubElement(action, 'patterns').text = '*'
        ET.SubElement(action, 'directories')

    if hasattr(ET, 'indent'):
        ET.indent(tree, space='  ')
    tree.write(uca_path, encoding='utf-8', xml_declaration=True)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: install_action.py <foldervault-bin-path>')
    install_thunar_action(sys.argv[1])
