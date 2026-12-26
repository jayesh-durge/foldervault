"""Register FolderVault as a Thunar (XFCE) custom action in uca.xml."""
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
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
            icon = action.find('icon')
            if icon is None:
                icon = ET.SubElement(action, 'icon')
            icon.text = 'foldervault'
            name = action.find('name')
            if name is None:
                name = ET.SubElement(action, 'name')
            name.text = 'FolderVault (Lock / Unlock)'
            desc = action.find('description')
            if desc is not None:
                desc.text = 'Lock or unlock this folder in-place'
            cmd = action.find('command')
            if cmd is not None:
                cmd.text = f'"{bin_path}" toggle %f'
            break
    else:
        action = ET.SubElement(root, 'action')
        ET.SubElement(action, 'icon').text = 'foldervault'
        ET.SubElement(action, 'name').text = 'FolderVault (Lock / Unlock)'
        ET.SubElement(action, 'submenu').text = ''
        ET.SubElement(action, 'unique-id').text = 'foldervault-toggle'
        ET.SubElement(action, 'command').text = f'"{bin_path}" toggle %f'
        ET.SubElement(action, 'description').text = 'Lock or unlock this folder in-place'
        ET.SubElement(action, 'range').text = '*'
        ET.SubElement(action, 'patterns').text = '*'
        ET.SubElement(action, 'directories')

    if hasattr(ET, 'indent'):
        ET.indent(tree, space='  ')
    fd, tmp_name = tempfile.mkstemp(prefix='.uca-', suffix='.xml', dir=uca_path.parent)
    try:
        with os.fdopen(fd, 'wb') as tmp_file:
            tree.write(tmp_file, encoding='utf-8', xml_declaration=True)
            tmp_file.flush()
            os.fsync(tmp_file.fileno())
        os.replace(tmp_name, uca_path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: install_action.py <foldervault-bin-path>')
    install_thunar_action(sys.argv[1])
