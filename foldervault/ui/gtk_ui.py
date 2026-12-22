"""GTK4 user interface for FolderVault."""
from __future__ import annotations

import shutil
import subprocess
import sys

import gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gio, GLib, Gtk

from ..core import validate_new_password


class PasswordWindow(Gtk.ApplicationWindow):
    """Compact, non-resizable password prompt with inline validation and Enter submit."""

    def __init__(self, app, title: str, prompt: str, confirm: bool = False):
        super().__init__(application=app, title=title)
        self.password: str | None = None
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
        if hasattr(self.entry, 'set_placeholder_text'):
            self.entry.set_placeholder_text('Enter password')
        self.entry.connect('activate', self._on_entry_activate)
        box.append(self.entry)

        self.confirm = None
        if confirm:
            self.confirm = Gtk.PasswordEntry()
            self.confirm.set_show_peek_icon(True)
            if hasattr(self.confirm, 'set_placeholder_text'):
                self.confirm.set_placeholder_text('Confirm password')
            self.confirm.connect('activate', self.submit)
            box.append(self.confirm)

        self.error_label = Gtk.Label(label='')
        self.error_label.set_wrap(True)
        self.error_label.set_xalign(0)
        self.error_label.add_css_class('error')
        self.error_label.set_visible(False)
        box.append(self.error_label)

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

    def _set_error(self, message: str) -> None:
        self.error_label.set_text(message)
        self.error_label.set_visible(bool(message))

    def _on_entry_activate(self, *_args) -> None:
        if self.confirm is not None and not self.confirm.get_text():
            self.confirm.grab_focus()
            return
        self.submit()

    def submit(self, *_args) -> None:
        password = self.entry.get_text()
        if not password:
            self._set_error('Enter a password.')
            self.entry.grab_focus()
            return
        if self.confirm is not None:
            pw_error = validate_new_password(password)
            if pw_error:
                self._set_error(pw_error)
                self.entry.grab_focus()
                return
            confirmation = self.confirm.get_text()
            if password != confirmation:
                self._set_error('Passwords do not match.')
                self.confirm.set_text('')
                self.confirm.grab_focus()
                return
        self.password = password
        self.close()


def ask_password(app, title: str, prompt: str, confirm: bool = False) -> str | None:
    win = PasswordWindow(app, title, prompt, confirm)
    loop = GLib.MainLoop()
    win.connect('close-request', lambda *_: loop.quit())
    win.present()
    loop.run()
    return win.password


def show_error(app, message: str) -> None:
    """Display an error dialog and wait until dismissed so headless actions never swallow errors."""
    parent = app.get_active_window() if app else None
    dialog = Gtk.AlertDialog(message='FolderVault', detail=message)
    loop = GLib.MainLoop()

    def _done(dlg, result):
        try:
            dlg.choose_finish(result)
        except Exception:
            pass
        loop.quit()

    if app:
        app.hold()
    try:
        dialog.choose(parent, None, _done)
        loop.run()
    finally:
        if app:
            app.release()


def notify(title: str, message: str, error: bool = False) -> None:
    if not error and shutil.which('notify-send'):
        try:
            subprocess.Popen(
                ['notify-send', '--app-name=FolderVault', '--icon=security-high', '--', title, message],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except OSError:
            pass
    app = Gio.Application.get_default()
    if app:
        n = Gio.Notification.new(title)
        n.set_body(message)
        app.send_notification(None, n)
    else:
        print(f'{title}: {message}', file=sys.stderr if error else sys.stdout)


def run_gtk(action: str, path: str, executor) -> None:
    app = Gtk.Application(
        application_id='io.github.foldervault.FolderVault',
        flags=Gio.ApplicationFlags.NON_UNIQUE,
    )

    def activate(_app):
        _app.hold()
        try:
            executor(
                action,
                path,
                lambda title, prompt, confirm: ask_password(_app, title, prompt, confirm),
                notify,
            )
        except Exception as exc:
            show_error(_app, str(exc))
        finally:
            _app.release()

    app.connect('activate', activate)
    app.run([])
