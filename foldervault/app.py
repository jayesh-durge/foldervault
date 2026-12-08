#!/usr/bin/env python3
import argparse, getpass, sys
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gio, GLib
from .core import encrypt_folder, unlock_folder, lock_folder, get_folder_state, VaultError, is_mountpoint
from pathlib import Path

class PasswordWindow(Gtk.ApplicationWindow):
    """Compact, non-resizable password prompt for the desktop session."""
    def __init__(self, app, title, prompt, confirm=False):
        super().__init__(application=app, title=title)
        self.password = None
        self.set_default_size(340, 1)
        self.set_resizable(False)
        self.set_modal(True)
        self.set_deletable(True)

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(14)
        box.set_margin_bottom(14)
        box.set_margin_start(16)
        box.set_margin_end(16)

        label = Gtk.Label(label=prompt)
        label.set_wrap(True)
        label.set_xalign(0)
        box.append(label)

        self.entry = Gtk.PasswordEntry()
        self.entry.set_show_peek_icon(True)
        self.entry.set_hexpand(True)
        self.entry.set_placeholder_text('Enter password') if hasattr(self.entry, 'set_placeholder_text') else None
        self.entry.connect('activate', self._on_entry_activate)
        box.append(self.entry)

        self.confirm = None
        if confirm:
            self.confirm = Gtk.PasswordEntry()
            self.confirm.set_show_peek_icon(True)
            self.confirm.set_placeholder_text('Confirm password') if hasattr(self.confirm, 'set_placeholder_text') else None
            self.confirm.connect('activate', self.submit)
            box.append(self.confirm)

        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        buttons.set_halign(Gtk.Align.END)
        cancel = Gtk.Button(label='Cancel')
        cancel.connect('clicked', lambda *_: self.close())
        ok = Gtk.Button(label='Continue')
        ok.add_css_class('suggested-action')
        ok.connect('clicked', self.submit)
        buttons.append(cancel)
        buttons.append(ok)
        box.append(buttons)
        self.set_child(box)
        self.set_default_widget(ok)
        self.entry.grab_focus()

    def _on_entry_activate(self, *_args):
        if self.confirm is not None and not self.confirm.get_text():
            self.confirm.grab_focus()
            return
        self.submit()

    def submit(self, *_args):
        password = self.entry.get_text()
        if not password:
            self.entry.grab_focus()
            return
        if self.confirm is not None:
            confirmation = self.confirm.get_text()
            if password != confirmation:
                self.confirm.set_text('')
                self.confirm.grab_focus()
                return
            if len(password) < 8:
                self.confirm.set_text('')
                self.confirm.grab_focus()
                return
        self.password = password
        self.close()

def show_error(parent, message):
    d = Gtk.AlertDialog(message=message); d.show(parent)

def ask_password(app, title, prompt, confirm=False):
    win = PasswordWindow(app, title, prompt, confirm)
    loop = GLib.MainLoop()
    win.connect('close-request', lambda *_: loop.quit())
    win.present(); loop.run()
    return win.password

def notify(title, message, error=False):
    app = Gio.Application.get_default()
    if app:
        n = Gio.Notification.new(title); n.set_body(message); app.send_notification(None, n)
    else:
        print(f'{title}: {message}', file=sys.stderr if error else sys.stdout)

def main():
    parser = argparse.ArgumentParser(prog='foldervault')
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('encrypt','unlock','lock'):
        p = sub.add_parser(action); p.add_argument('path')
    args = parser.parse_args()
    app = Gtk.Application(application_id='io.github.foldervault.FolderVault', flags=Gio.ApplicationFlags.NON_UNIQUE)
    def activate(_app):
        try:
            if args.action == 'lock':
                result = lock_folder(args.path)
                notify('FolderVault', f'Locked {Path(result).name}.')
            elif args.action == 'unlock':
                pw = ask_password(_app, 'Unlock folder', 'Enter your vault password.', False)
                if pw is None: return
                result = unlock_folder(args.path, pw)
                notify('FolderVault', f'Unlocked: {result}')
            else:
                state = get_folder_state(args.path)
                if state in ('unlocked_inplace', 'unlocked_legacy', 'hidden_cipher_mounted'):
                    result = lock_folder(args.path)
                    notify('FolderVault', f'Locked {Path(result).name}.')
                elif state in ('locked_inplace', 'detached_locked', 'hidden_cipher_unmounted'):
                    pw = ask_password(_app, 'Unlock folder', 'Enter your vault password.', False)
                    if pw is None: return
                    result = unlock_folder(args.path, pw)
                    notify('FolderVault', f'Unlocked: {result}')
                else:
                    pw = ask_password(_app, 'Encrypt folder', 'Create a password (8+ characters).', True)
                    if pw is None: return
                    result = encrypt_folder(args.path, pw)
                    notify('FolderVault', f'Encrypted and unlocked: {result["plain"]}')
        except Exception as e:
            d = Gtk.AlertDialog(message=str(e)); d.show(_app.get_active_window())
    app.connect('activate', activate); app.run([])
if __name__ == '__main__': main()
