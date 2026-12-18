#!/usr/bin/env python3
import argparse, getpass, sys
import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk, Gio, GLib
from .core import encrypt_folder, unlock_folder, lock_folder, VaultError, is_mountpoint
from pathlib import Path

class PasswordWindow(Gtk.ApplicationWindow):
    def __init__(self, app, title, prompt, confirm=False):
        super().__init__(application=app, title=title)
        self.password = None
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(20); box.set_margin_bottom(20); box.set_margin_start(20); box.set_margin_end(20)
        label = Gtk.Label(label=prompt); label.set_wrap(True); label.set_xalign(0)
        box.append(label)
        password_label = Gtk.Label(label='Password'); password_label.set_xalign(0)
        self.entry = Gtk.PasswordEntry(); self.entry.set_show_peek_icon(True)
        box.append(password_label); box.append(self.entry)
        self.confirm = None
        if confirm:
            confirm_label = Gtk.Label(label='Confirm password'); confirm_label.set_xalign(0)
            self.confirm = Gtk.PasswordEntry(); self.confirm.set_show_peek_icon(True)
            box.append(confirm_label); box.append(self.confirm)
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cancel = Gtk.Button(label='Cancel'); cancel.connect('clicked', lambda *_: self.close())
        ok = Gtk.Button(label='Continue'); ok.add_css_class('suggested-action'); ok.connect('clicked', self.submit)
        buttons.append(cancel); buttons.append(ok); box.append(buttons)
        self.set_child(box); self.set_default_size(390, 220 if confirm else 190); self.set_modal(True)
        self.entry.grab_focus()
    def submit(self, *_):
        p = self.entry.get_text()
        if len(p) < 8: show_error(self, 'Password must be at least 8 characters.'); return
        if self.confirm is not None and p != self.confirm.get_text(): show_error(self, 'Passwords do not match.'); return
        self.password = p; self.close()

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
                result = lock_folder(args.path); notify('FolderVault', f'Locked {Path(args.path).name}.')
            else:
                is_encrypt = args.action == 'encrypt'
                pw = ask_password(_app, 'Encrypt folder' if is_encrypt else 'Unlock folder',
                    'Choose a strong password. The original will be replaced only after verification.' if is_encrypt else 'Enter the vault password.', is_encrypt)
                if pw is None: return
                result = encrypt_folder(args.path, pw) if is_encrypt else unlock_folder(args.path, pw)
                notify('FolderVault', f'{"Encrypted and unlocked" if is_encrypt else "Unlocked"}: {result if isinstance(result,str) else result["plain"]}')
        except Exception as e:
            d = Gtk.AlertDialog(message=str(e)); d.show(_app.get_active_window())
    app.connect('activate', activate); app.run([])
if __name__ == '__main__': main()
