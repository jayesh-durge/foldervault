#!/usr/bin/env python3
import argparse
import shutil
import subprocess
import sys
from pathlib import Path
from .core import encrypt_folder, unlock_folder, lock_folder, get_folder_state

try:
    import gi
    gi.require_version('Gtk', '4.0')
    from gi.repository import Gtk, Gio, GLib
    HAS_GTK = True
except Exception:
    HAS_GTK = False

if HAS_GTK:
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


def _execute_action(action, path, prompt_fn, notify_fn):
    if action == 'lock':
        result = lock_folder(path)
        notify_fn('FolderVault', f'Locked {Path(result).name}.')
        return
    if action == 'unlock':
        pw = prompt_fn('Unlock folder', 'Enter your vault password.', False)
        if pw is None:
            return
        result = unlock_folder(path, pw)
        notify_fn('FolderVault', f'Unlocked: {result}')
        return
    # 'encrypt' and 'toggle' route cleanly based on current folder state.
    state = get_folder_state(path)
    if state in ('unlocked_inplace', 'unlocked_legacy', 'hidden_cipher_mounted'):
        result = lock_folder(path)
        notify_fn('FolderVault', f'Locked {Path(result).name}.')
    elif state in ('locked_inplace', 'detached_locked', 'hidden_cipher_unmounted'):
        pw = prompt_fn('Unlock folder', 'Enter your vault password.', False)
        if pw is None:
            return
        result = unlock_folder(path, pw)
        notify_fn('FolderVault', f'Unlocked: {result}')
    else:
        pw = prompt_fn('Encrypt folder', 'Create a password (8+ characters).', True)
        if pw is None:
            return
        result = encrypt_folder(path, pw)
        notify_fn('FolderVault', f'Encrypted and unlocked: {result["plain"]}')


def _run_gtk(args):
    app = Gtk.Application(
        application_id='io.github.foldervault.FolderVault',
        flags=Gio.ApplicationFlags.NON_UNIQUE,
    )

    def activate(_app):
        try:
            _execute_action(
                args.action,
                args.path,
                lambda title, prompt, confirm: ask_password(_app, title, prompt, confirm),
                notify,
            )
        except Exception as e:
            d = Gtk.AlertDialog(message=str(e))
            d.show(_app.get_active_window())

    app.connect('activate', activate)
    app.run([])


def _tk_notify(title, message, error=False):
    if not error and shutil.which('notify-send'):
        try:
            subprocess.Popen(
                ['notify-send', title, message],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except Exception:
            pass
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    if error:
        messagebox.showerror(title, message, parent=root)
    else:
        messagebox.showinfo(title, message, parent=root)
    root.destroy()


def _tk_ask_password(title, prompt, confirm=False):
    import tkinter as tk
    root = tk.Tk()
    root.title(title)
    root.resizable(False, False)
    result = {'password': None}

    frame = tk.Frame(root, padx=16, pady=14)
    frame.pack(fill='both', expand=True)

    tk.Label(frame, text=prompt, anchor='w', justify='left', wraplength=320).pack(fill='x', pady=(0, 8))

    entry = tk.Entry(frame, show='*', width=34)
    entry.pack(fill='x', pady=(0, 8))

    confirm_entry = None
    if confirm:
        confirm_entry = tk.Entry(frame, show='*', width=34)
        confirm_entry.pack(fill='x', pady=(0, 8))

    def submit(_event=None):
        password = entry.get()
        if not password:
            entry.focus_set()
            return
        if confirm_entry is not None:
            confirmation = confirm_entry.get()
            if password != confirmation or len(password) < 8:
                confirm_entry.delete(0, tk.END)
                confirm_entry.focus_set()
                return
        result['password'] = password
        root.destroy()

    def on_entry_return(_event=None):
        if confirm_entry is not None and not confirm_entry.get():
            confirm_entry.focus_set()
            return
        submit()

    entry.bind('<Return>', on_entry_return)
    if confirm_entry is not None:
        confirm_entry.bind('<Return>', submit)

    buttons = tk.Frame(frame)
    buttons.pack(fill='x', pady=(4, 0))
    tk.Button(buttons, text='Continue', command=submit).pack(side='right')
    tk.Button(buttons, text='Cancel', command=root.destroy).pack(side='right', padx=(0, 8))

    entry.focus_set()
    root.mainloop()
    return result['password']


def _run_tk(args):
    try:
        _execute_action(args.action, args.path, _tk_ask_password, _tk_notify)
    except Exception as e:
        _tk_notify('FolderVault', str(e), error=True)


def main():
    parser = argparse.ArgumentParser(prog='foldervault')
    sub = parser.add_subparsers(dest='action', required=True)
    for action in ('encrypt', 'unlock', 'lock', 'toggle'):
        p = sub.add_parser(action)
        p.add_argument('path')
    args = parser.parse_args()
    if HAS_GTK:
        _run_gtk(args)
    else:
        _run_tk(args)


if __name__ == '__main__':
    main()
