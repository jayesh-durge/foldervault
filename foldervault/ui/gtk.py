"""GTK4 user interface for FolderVault (matched with the Windows Tkinter dialogs)."""
from __future__ import annotations

import sys

import gi
gi.require_version('Gdk', '4.0')
gi.require_version('Gtk', '4.0')
from gi.repository import Gdk, Gio, GLib, Gtk

from ..core import validate_new_password
from .theme import (
    APP_NAME,
    BG,
    BORDER,
    BORDER_FOCUS,
    BTN_ACTIVE_BG,
    BTN_CANCEL,
    BTN_CONTINUE,
    BTN_HOVER_BG,
    BTN_OK,
    BTN_SECONDARY_TEXT,
    DIALOG_TITLE_PREFIX,
    DIVIDER,
    ERROR,
    ERROR_BG,
    ERROR_BORDER,
    ERROR_HEADING,
    ERR_ENTER_PASSWORD,
    ERR_PASSWORD_MISMATCH,
    FOOTER_BG,
    ICON_HOVER_BG,
    LABEL,
    LABEL_CONFIRM_PASSWORD,
    LABEL_PASSWORD,
    MUTED_ICON,
    PRIMARY,
    PRIMARY_ACTIVE,
    PRIMARY_HOVER,
    SUBTEXT,
    TEXT,
    find_asset,
)

_CSS_INSTALLED = False

_CSS = f"""
window.fv-window,
window.fv-window.background,
window.fv-window:backdrop,
window.fv-window.background:backdrop {{
    background-color: {BG};
    background-image: none;
    color: {TEXT};
}}
window.fv-window .fv-body,
window.fv-window .fv-body:backdrop {{
    background-color: {BG};
    background-image: none;
    padding: 20px 22px;
}}
window.fv-window .fv-msg-body,
window.fv-window .fv-msg-body:backdrop {{
    background-color: {BG};
    background-image: none;
    padding: 22px;
}}
window.fv-window label.fv-title,
window.fv-window label.fv-title:backdrop {{
    color: {TEXT};
    font-size: 16px;
    font-weight: 700;
}}
window.fv-window label.fv-title-error,
window.fv-window label.fv-title-error:backdrop {{
    color: {ERROR};
    font-size: 16px;
    font-weight: 700;
}}
window.fv-window label.fv-subtitle,
window.fv-window label.fv-subtitle:backdrop {{
    color: {SUBTEXT};
    font-size: 12px;
}}
window.fv-window label.fv-field-label,
window.fv-window label.fv-field-label:backdrop {{
    color: {LABEL};
    font-size: 12px;
    font-weight: 700;
}}
window.fv-window .fv-entry-box,
window.fv-window .fv-entry-box:backdrop {{
    background-color: {BG};
    background-image: none;
    border: 1px solid {BORDER};
    border-radius: 4px;
    min-height: 36px;
    padding: 0 4px 0 8px;
}}
window.fv-window .fv-entry-box:focus-within {{
    border-color: {BORDER_FOCUS};
}}
window.fv-window entry.fv-entry,
window.fv-window entry.fv-entry:backdrop,
window.fv-window entry.fv-entry text {{
    background-color: transparent;
    background-image: none;
    border: none;
    border-radius: 0;
    box-shadow: none;
    color: {TEXT};
    caret-color: {TEXT};
    font-size: 13px;
    min-height: 32px;
    padding: 2px 4px;
}}
window.fv-window entry.fv-entry:focus,
window.fv-window entry.fv-entry:focus-within {{
    box-shadow: none;
    outline: none;
}}
window.fv-window button.fv-eye-btn,
window.fv-window button.fv-eye-btn:backdrop {{
    background-color: transparent;
    background-image: none;
    border: none;
    border-radius: 4px;
    box-shadow: none;
    min-height: 28px;
    min-width: 28px;
    padding: 2px;
}}
window.fv-window button.fv-eye-btn:hover {{
    background-color: {ICON_HOVER_BG};
}}
window.fv-window label.fv-error,
window.fv-window label.fv-error:backdrop {{
    color: {ERROR};
    font-size: 12px;
}}
window.fv-window .fv-divider,
window.fv-window .fv-divider:backdrop {{
    background-color: {DIVIDER};
    background-image: none;
    min-height: 1px;
}}
window.fv-window .fv-footer,
window.fv-window .fv-footer:backdrop {{
    background-color: {FOOTER_BG};
    background-image: none;
    padding: 12px 22px;
}}
window.fv-window button.fv-btn-primary,
window.fv-window button.fv-btn-primary:backdrop {{
    background-color: {PRIMARY};
    background-image: none;
    border: 1px solid {PRIMARY};
    border-radius: 4px;
    box-shadow: none;
    color: #FFFFFF;
    font-size: 12px;
    font-weight: 700;
    min-height: 0;
    min-width: 0;
    padding: 7px 18px;
}}
window.fv-window button.fv-btn-primary:hover {{
    background-color: {PRIMARY_HOVER};
    border-color: {PRIMARY_HOVER};
}}
window.fv-window button.fv-btn-primary:active {{
    background-color: {PRIMARY_ACTIVE};
    border-color: {PRIMARY_ACTIVE};
}}
window.fv-window button.fv-btn-secondary,
window.fv-window button.fv-btn-secondary:backdrop {{
    background-color: {BG};
    background-image: none;
    border: 1px solid {BORDER};
    border-radius: 4px;
    box-shadow: none;
    color: {BTN_SECONDARY_TEXT};
    font-size: 12px;
    font-weight: 400;
    min-height: 0;
    min-width: 0;
    padding: 7px 18px;
}}
window.fv-window button.fv-btn-secondary:hover {{
    background-color: {BTN_HOVER_BG};
}}
window.fv-window button.fv-btn-secondary:active {{
    background-color: {BTN_ACTIVE_BG};
}}
"""

_ERROR_BADGE_SVG = f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="40" height="40">
  <circle cx="20" cy="20" r="18" fill="{ERROR_BG}" stroke="{ERROR_BORDER}" stroke-width="1.5"/>
  <line x1="20" y1="11" x2="20" y2="23" stroke="{ERROR}" stroke-width="2.6" stroke-linecap="round"/>
  <circle cx="20" cy="27.5" r="1.8" fill="{ERROR}"/>
</svg>"""


def _ensure_css() -> None:
    global _CSS_INSTALLED
    if _CSS_INSTALLED:
        return
    display = Gdk.Display.get_default()
    if display is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_string(_CSS) if hasattr(provider, 'load_from_string') else provider.load_from_data(_CSS.encode('utf-8'))
    Gtk.StyleContext.add_provider_for_display(
        display,
        provider,
        Gtk.STYLE_PROVIDER_PRIORITY_USER + 1,
    )
    _CSS_INSTALLED = True


def _build_eye_svg(revealed: bool, color: str = MUTED_ICON, bg: str = BG) -> bytes:
    """Build eye / eye-off SVG bytes from assets/eye.svg (or inline fallback)."""
    eye_path = find_asset('eye.svg')
    if eye_path is not None:
        try:
            svg = eye_path.read_text(encoding='utf-8')
            svg = svg.replace('currentColor', color)
            if revealed and '</svg>' in svg:
                slash = (
                    f'<line x1="3" y1="3" x2="21" y2="21" stroke="{bg}" stroke-width="4.0" stroke-linecap="round"/>'
                    f'<line x1="3" y1="3" x2="21" y2="21" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>'
                )
                svg = svg.replace('</svg>', slash + '</svg>', 1)
            return svg.encode('utf-8')
        except OSError:
            pass
    slash = (
        f'<line x1="3" y1="3" x2="21" y2="21" stroke="{bg}" stroke-width="4.0" stroke-linecap="round"/>'
        f'<line x1="3" y1="3" x2="21" y2="21" stroke="{color}" stroke-width="1.8" stroke-linecap="round"/>'
        if revealed
        else ''
    )
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="24" height="24" '
        f'fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        f'<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7z"/>'
        f'<circle cx="12" cy="12" r="3"/>{slash}</svg>'
    ).encode('utf-8')


def _make_svg_image(svg_bytes: bytes, size: int) -> Gtk.Image | None:
    try:
        texture = Gdk.Texture.new_from_bytes(GLib.Bytes.new(svg_bytes))
        img = Gtk.Image.new_from_paintable(texture)
        img.set_pixel_size(size)
        return img
    except Exception:
        return None


def _make_lock_badge() -> Gtk.Image:
    logo_path = find_asset('foldervault.svg')
    if logo_path is not None:
        img = Gtk.Image.new_from_file(str(logo_path))
        img.set_pixel_size(40)
        return img
    img = Gtk.Image.new_from_icon_name('foldervault')
    img.set_pixel_size(40)
    return img


def _make_error_badge() -> Gtk.Image:
    img = _make_svg_image(_ERROR_BADGE_SVG.encode('utf-8'), 40)
    if img is not None:
        return img
    fallback = Gtk.Image.new_from_icon_name('dialog-error-symbolic')
    fallback.set_pixel_size(40)
    return fallback


def _attach_escape_close(window: Gtk.Window) -> None:
    ctrl = Gtk.EventControllerKey()

    def _on_key(_controller, keyval, _keycode, _state):
        if keyval == Gdk.KEY_Escape:
            window.close()
            return True
        return False

    ctrl.connect('key-pressed', _on_key)
    window.add_controller(ctrl)


def _create_password_field(parent: Gtk.Box, label_text: str) -> Gtk.Entry:
    wrapper = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)

    lbl = Gtk.Label(label=label_text)
    lbl.set_xalign(0)
    lbl.add_css_class('fv-field-label')
    wrapper.append(lbl)

    box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
    box.add_css_class('fv-entry-box')

    entry = Gtk.Entry()
    entry.set_visibility(False)
    entry.set_hexpand(True)
    entry.add_css_class('fv-entry')
    box.append(entry)

    state = {'revealed': False}
    eye_btn = Gtk.Button()
    eye_btn.set_has_frame(False)
    eye_btn.set_focusable(False)
    eye_btn.add_css_class('fv-eye-btn')

    def _set_eye_icon() -> None:
        img = _make_svg_image(_build_eye_svg(state['revealed']), 20)
        if img is not None:
            eye_btn.set_child(img)
        else:
            eye_btn.set_icon_name('view-conceal-symbolic' if state['revealed'] else 'view-reveal-symbolic')

    def _toggle_eye(_btn) -> None:
        state['revealed'] = not state['revealed']
        entry.set_visibility(state['revealed'])
        _set_eye_icon()
        entry.grab_focus()

    _set_eye_icon()
    eye_btn.connect('clicked', _toggle_eye)
    box.append(eye_btn)

    wrapper.append(box)
    parent.append(wrapper)
    return entry


class PasswordWindow(Gtk.ApplicationWindow):
    """Non-resizable password dialog matching the Windows Tkinter design."""

    def __init__(self, app, title: str, prompt: str, confirm: bool = False):
        super().__init__(application=app, title=f'{DIALOG_TITLE_PREFIX}{title}')
        _ensure_css()
        self.password: str | None = None
        self.add_css_class('fv-window')
        self.set_icon_name('foldervault')
        self.set_default_size(392, 1)
        self.set_resizable(False)
        self.set_modal(True)
        self.set_deletable(True)

        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        body.add_css_class('fv-body')

        # Header with vector lock badge, bold title, and muted subtitle.
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        header.set_margin_bottom(6)
        badge = _make_lock_badge()
        badge.set_valign(Gtk.Align.START)
        header.append(badge)

        header_text = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        header_text.set_hexpand(True)
        title_lbl = Gtk.Label(label=title)
        title_lbl.set_xalign(0)
        title_lbl.add_css_class('fv-title')
        prompt_lbl = Gtk.Label(label=prompt)
        prompt_lbl.set_xalign(0)
        prompt_lbl.set_wrap(True)
        prompt_lbl.set_max_width_chars(38)
        prompt_lbl.add_css_class('fv-subtitle')
        header_text.append(title_lbl)
        header_text.append(prompt_lbl)
        header.append(header_text)
        body.append(header)

        self.entry = _create_password_field(body, LABEL_PASSWORD)
        self.entry.connect('activate', self._on_entry_activate)

        self.confirm = None
        if confirm:
            self.confirm = _create_password_field(body, LABEL_CONFIRM_PASSWORD)
            self.confirm.connect('activate', self.submit)

        self.error_label = Gtk.Label(label='')
        self.error_label.set_wrap(True)
        self.error_label.set_max_width_chars(44)
        self.error_label.set_xalign(0)
        self.error_label.add_css_class('fv-error')
        self.error_label.set_visible(False)
        body.append(self.error_label)
        root_box.append(body)

        divider = Gtk.Box()
        divider.add_css_class('fv-divider')
        root_box.append(divider)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer.add_css_class('fv-footer')
        footer_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        footer_inner.set_halign(Gtk.Align.END)
        footer_inner.set_hexpand(True)

        cancel = Gtk.Button(label=BTN_CANCEL)
        cancel.add_css_class('fv-btn-secondary')
        cancel.connect('clicked', lambda *_: self.close())
        ok = Gtk.Button(label=BTN_CONTINUE)
        ok.add_css_class('fv-btn-primary')
        ok.connect('clicked', self.submit)
        footer_inner.append(cancel)
        footer_inner.append(ok)
        footer.append(footer_inner)
        root_box.append(footer)

        self.set_child(root_box)
        self.set_default_widget(ok)
        _attach_escape_close(self)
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
            self._set_error(ERR_ENTER_PASSWORD)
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
                self._set_error(ERR_PASSWORD_MISMATCH)
                self.confirm.set_text('')
                self.confirm.grab_focus()
                return
        self.password = password
        self.close()


class _MessageWindow(Gtk.ApplicationWindow):
    """Info or error dialog matching the Windows Tkinter notify() layout."""

    def __init__(self, app, title: str, message: str, *, error: bool = False):
        super().__init__(application=app, title=title)
        _ensure_css()
        self.add_css_class('fv-window')
        self.set_icon_name('foldervault')
        self.set_default_size(400, 1)
        self.set_resizable(False)
        self.set_modal(True)
        self.set_deletable(True)

        root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)

        body = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        body.add_css_class('fv-msg-body')

        badge = _make_error_badge() if error else _make_lock_badge()
        badge.set_valign(Gtk.Align.START)
        body.append(badge)

        text_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        text_col.set_hexpand(True)
        heading = Gtk.Label(label=ERROR_HEADING if error else title)
        heading.set_xalign(0)
        heading.add_css_class('fv-title-error' if error else 'fv-title')
        detail = Gtk.Label(label=message)
        detail.set_xalign(0)
        detail.set_wrap(True)
        detail.set_max_width_chars(42)
        detail.add_css_class('fv-subtitle')
        text_col.append(heading)
        text_col.append(detail)
        body.append(text_col)
        root_box.append(body)

        divider = Gtk.Box()
        divider.add_css_class('fv-divider')
        root_box.append(divider)

        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        footer.add_css_class('fv-footer')
        footer_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        footer_inner.set_halign(Gtk.Align.END)
        footer_inner.set_hexpand(True)

        ok = Gtk.Button(label=BTN_OK)
        ok.add_css_class('fv-btn-primary')
        ok.connect('clicked', lambda *_: self.close())
        footer_inner.append(ok)
        footer.append(footer_inner)
        root_box.append(footer)

        self.set_child(root_box)
        self.set_default_widget(ok)
        _attach_escape_close(self)
        ok.grab_focus()


def ask_password(app, title: str, prompt: str, confirm: bool = False) -> str | None:
    win = PasswordWindow(app, title, prompt, confirm)
    loop = GLib.MainLoop()
    win.connect('close-request', lambda *_: loop.quit())
    win.present()
    loop.run()
    return win.password


def _show_message_dialog(app, title: str, message: str, *, error: bool = False) -> None:
    win = _MessageWindow(app, title, message, error=error)
    loop = GLib.MainLoop()
    win.connect('close-request', lambda *_: loop.quit())
    if app:
        app.hold()
    try:
        win.present()
        loop.run()
    finally:
        if app:
            app.release()


def show_error(app, message: str) -> None:
    """Display an error dialog and wait until dismissed so headless actions never swallow errors."""
    _show_message_dialog(app, APP_NAME, message, error=True)


def notify(title: str, message: str, error: bool = False) -> None:
    app = Gio.Application.get_default()
    if app:
        _show_message_dialog(app, title, message, error=error)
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
                lambda title, message, error=False: _show_message_dialog(_app, title, message, error=error),
            )
        except Exception as exc:
            show_error(_app, str(exc))
        finally:
            _app.release()

    app.connect('activate', activate)
    app.run([])
