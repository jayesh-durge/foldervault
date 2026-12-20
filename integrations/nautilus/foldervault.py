"""Nautilus (GNOME Files) right-click integration for FolderVault."""
import sys
from pathlib import Path
from gi.repository import Nautilus, GObject

_LIB = str(Path.home() / '.local' / 'lib')
if _LIB not in sys.path:
    sys.path.insert(0, _LIB)

from foldervault.menu import get_menu_actions, launch_action


class FolderVaultExtension(GObject.GObject, Nautilus.MenuProvider):
    def get_file_items(self, *args):
        # Nautilus 4 passes (files,); Nautilus 3 passes (window, files).
        if not args:
            return []
        files = args[-1]
        if not files or len(files) != 1 or not files[0].is_directory():
            return []
        location = files[0].get_location()
        path = location.get_path() if location else None
        if not path:
            return []

        items = []
        for action, label, tip in get_menu_actions(path):
            item = Nautilus.MenuItem(
                name='FolderVault::' + action.title(), label=label, tip=tip
            )
            item.connect('activate', lambda _item, a=action, p=path: launch_action(a, p))
            items.append(item)
        return items
