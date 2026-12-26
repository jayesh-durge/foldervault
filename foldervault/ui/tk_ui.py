"""Tkinter fallback user interface for Windows and minimal Linux systems."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from ..core import validate_new_password

_MASK_CHAR = '\u2022'  # •
_BG = '#FFFFFF'
_FOOTER_BG = '#F9FAFB'
_BORDER = '#D1D5DB'
_BORDER_FOCUS = '#2563EB'
_TEXT = '#111827'
_SUBTEXT = '#4B5563'
_LABEL = '#374151'
_MUTED_ICON = '#6B7280'
_ICON_HOVER_BG = '#F3F4F6'
_PRIMARY = '#2563EB'
_PRIMARY_HOVER = '#1D4ED8'
_PRIMARY_ACTIVE = '#1E40AF'
_ERROR = '#B91C1C'
_BADGE_BG = '#EFF6FF'


def _enable_dpi_awareness() -> None:
    """Enable sharp HiDPI rendering on Windows before creating Tk windows."""
    if os.name != 'nt':
        return
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            import ctypes
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def _ui_font(size: int, weight: str = 'normal') -> tuple:
    family = 'Segoe UI' if os.name == 'nt' else 'TkDefaultFont'
    if weight == 'normal':
        return (family, size)
    return (family, size, weight)


def _dpi_scale(widget) -> float:
    try:
        return max(1.0, float(widget.winfo_fpixels('1i')) / 96.0)
    except Exception:
        return 1.0


def _find_asset(filename: str) -> Path | None:
    """Locate an asset file in an installed or source checkout layout."""
    root = Path(__file__).resolve().parents[2]
    candidate = root / 'assets' / filename
    return candidate if candidate.is_file() else None


def _find_window_icon() -> str | None:
    """Locate folderlock-logo-block.ico in an installed or source checkout layout."""
    ico = _find_asset('folderlock-logo-block.ico')
    return str(ico) if ico else None


def _sample_cubic_bezier(p0, p1, p2, p3, steps: int = 16) -> list[float]:
    pts: list[float] = []
    for i in range(steps + 1):
        t = i / steps
        mt = 1.0 - t
        x = mt**3 * p0[0] + 3 * mt**2 * t * p1[0] + 3 * mt * t**2 * p2[0] + t**3 * p3[0]
        y = mt**3 * p0[1] + 3 * mt**2 * t * p1[1] + 3 * mt * t**2 * p2[1] + t**3 * p3[1]
        pts.extend((x, y))
    return pts


def _parse_svg_path(d: str) -> list[list[float]]:
    """Sample M/m, C/c, S/s, Z/z SVG path commands into polylines."""
    tokens = re.findall(r'[MmCcSsZz]|-?\d*\.?\d+(?:[eE][-+]?\d+)?', d)
    polylines: list[list[float]] = []
    current: list[float] = []
    idx = 0
    cmd = None
    cx = cy = 0.0
    sx = sy = 0.0
    last_c2 = None
    prev_cmd = None

    while idx < len(tokens):
        tok = tokens[idx]
        if tok.isalpha():
            cmd = tok
            idx += 1
            if cmd in ('Z', 'z'):
                if current:
                    current.extend((sx, sy))
                    polylines.append(current)
                    current = []
                cx, cy = sx, sy
                last_c2 = None
                prev_cmd = cmd
                continue
        if cmd in ('M', 'm'):
            x, y = float(tokens[idx]), float(tokens[idx + 1])
            idx += 2
            if cmd == 'm':
                x += cx
                y += cy
            if current:
                polylines.append(current)
            cx, cy = x, y
            sx, sy = x, y
            current = [cx, cy]
            last_c2 = None
            prev_cmd = cmd
            cmd = 'L' if cmd == 'M' else 'l'
        elif cmd in ('S', 's'):
            x2, y2, x, y = (float(tokens[idx + i]) for i in range(4))
            idx += 4
            if cmd == 's':
                x2 += cx
                y2 += cy
                x += cx
                y += cy
            if prev_cmd in ('C', 'c', 'S', 's') and last_c2 is not None:
                x1, y1 = 2 * cx - last_c2[0], 2 * cy - last_c2[1]
            else:
                x1, y1 = cx, cy
            seg = _sample_cubic_bezier((cx, cy), (x1, y1), (x2, y2), (x, y))
            current.extend(seg[2:] if current else seg)
            cx, cy = x, y
            last_c2 = (x2, y2)
            prev_cmd = cmd
        elif cmd in ('C', 'c'):
            x1, y1, x2, y2, x, y = (float(tokens[idx + i]) for i in range(6))
            idx += 6
            if cmd == 'c':
                x1 += cx
                y1 += cy
                x2 += cx
                y2 += cy
                x += cx
                y += cy
            seg = _sample_cubic_bezier((cx, cy), (x1, y1), (x2, y2), (x, y))
            current.extend(seg[2:] if current else seg)
            cx, cy = x, y
            last_c2 = (x2, y2)
            prev_cmd = cmd
        else:
            break
    if current:
        polylines.append(current)
    return polylines


@lru_cache(maxsize=1)
def _load_eye_svg_geometry() -> tuple[float, float, list[list[float]], list[tuple[float, float, float]]]:
    """Load eye contour, circles, viewBox size, and stroke width from assets/eye.svg."""
    eye_path = _find_asset('eye.svg')
    if eye_path is not None:
        try:
            root = ET.fromstring(eye_path.read_text(encoding='utf-8'))
            vb = [float(v) for v in root.attrib.get('viewBox', '0 0 24 24').split()]
            view_size = vb[2] if len(vb) == 4 else 24.0
            stroke_width = float(root.attrib.get('stroke-width', '1.8'))
            paths: list[list[float]] = []
            circles: list[tuple[float, float, float]] = []
            for elem in root.iter():
                tag = elem.tag.split('}')[-1]
                if tag == 'path' and elem.attrib.get('d'):
                    paths.extend(_parse_svg_path(elem.attrib['d']))
                elif tag == 'circle':
                    circles.append((
                        float(elem.attrib.get('cx', '12')),
                        float(elem.attrib.get('cy', '12')),
                        float(elem.attrib.get('r', '3')),
                    ))
            if paths:
                return view_size, stroke_width, paths, circles
        except (OSError, ET.ParseError, ValueError):
            pass
    # Fallback matching assets/eye.svg if the asset file is unavailable.
    return (
        24.0,
        1.8,
        _parse_svg_path('M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7-10-7-10-7z'),
        [(12.0, 12.0, 3.0)],
    )


def _draw_lock_badge(parent) -> object:
    import tkinter as tk
    s = _dpi_scale(parent)
    size = round(40 * s)
    canvas = tk.Canvas(parent, width=size, height=size, bg=_BG, highlightthickness=0, bd=0)
    k = size / 256.0
    # Match assets/folderlock-logo-block.svg geometry and palette.
    # Shackle depth + outline + inner band
    canvas.create_arc(86 * k + 10 * k, 28 * k + 10 * k, 170 * k + 10 * k, 112 * k + 10 * k, start=0, extent=180, style='arc', outline='#14213D', width=max(2, 26 * k))
    canvas.create_line(96 * k, 80 * k, 96 * k, 102 * k, fill='#14213D', width=max(2, 26 * k))
    canvas.create_line(180 * k, 80 * k, 180 * k, 102 * k, fill='#14213D', width=max(2, 26 * k))
    canvas.create_arc(86 * k, 28 * k, 170 * k, 112 * k, start=0, extent=180, style='arc', outline='#14213D', width=max(2, 38 * k))
    canvas.create_line(86 * k, 70 * k, 86 * k, 92 * k, fill='#14213D', width=max(2, 38 * k))
    canvas.create_line(170 * k, 70 * k, 170 * k, 92 * k, fill='#14213D', width=max(2, 38 * k))
    canvas.create_arc(86 * k, 28 * k, 170 * k, 112 * k, start=0, extent=180, style='arc', outline='#F4F1FF', width=max(1.5, 26 * k))
    canvas.create_line(86 * k, 70 * k, 86 * k, 92 * k, fill='#F4F1FF', width=max(1.5, 26 * k))
    canvas.create_line(170 * k, 70 * k, 170 * k, 92 * k, fill='#F4F1FF', width=max(1.5, 26 * k))
    # Block shadow + body
    canvas.create_rectangle(38 * k, 94 * k, 238 * k, 226 * k, fill='#14213D', outline='#14213D', width=max(1, 6 * k))
    canvas.create_rectangle(28 * k, 84 * k, 228 * k, 216 * k, fill='#5B4BE1', outline='#14213D', width=max(1.5, 10 * k))
    canvas.create_rectangle(33 * k, 184 * k, 223 * k, 211 * k, fill='#4534B8', outline='#4534B8')
    # Keyhole
    canvas.create_polygon(117 * k, 154 * k, 139 * k, 154 * k, 146 * k, 188 * k, 110 * k, 188 * k, fill='#FFD23F', outline='#14213D', width=max(1, 5 * k))
    canvas.create_oval(107 * k, 115 * k, 149 * k, 157 * k, fill='#FFD23F', outline='#14213D', width=max(1, 5 * k))
    canvas.create_polygon(119 * k, 150 * k, 137 * k, 150 * k, 143 * k, 185 * k, 113 * k, 185 * k, fill='#FFD23F', outline='#FFD23F')
    return canvas


def _draw_error_badge(parent) -> object:
    import tkinter as tk
    s = _dpi_scale(parent)
    size = round(40 * s)
    canvas = tk.Canvas(parent, width=size, height=size, bg=_BG, highlightthickness=0, bd=0)
    pad = max(1, round(2 * s))
    canvas.create_oval(pad, pad, size - pad, size - pad, fill='#FEF2F2', outline='#FECACA', width=max(1, round(s)))
    cx = size / 2
    canvas.create_line(cx, 11 * s, cx, 23 * s, fill=_ERROR, width=max(2, round(2.6 * s)), capstyle='round')
    r = max(1.4, 1.8 * s)
    canvas.create_oval(cx - r, 27.5 * s - r, cx + r, 27.5 * s + r, fill=_ERROR, outline=_ERROR)
    return canvas


def _render_eye_state(canvas, revealed: bool, color: str = _MUTED_ICON, scale: float = 1.0, bg: str = _BG) -> None:
    view_size, stroke_w, paths, circles = _load_eye_svg_geometry()
    size = float(canvas.cget('width')) or round(22 * scale)
    pad = 1.5 * scale
    k = (size - 2 * pad) / view_size
    w = max(1.2, stroke_w * k)
    canvas.delete('all')
    for poly in paths:
        scaled = [pad + v * k for v in poly]
        canvas.create_line(*scaled, fill=color, width=w, joinstyle='round', capstyle='round')
    for cx, cy, r in circles:
        canvas.create_oval(
            pad + (cx - r) * k,
            pad + (cy - r) * k,
            pad + (cx + r) * k,
            pad + (cy + r) * k,
            outline=color,
            width=w,
        )
    if revealed:
        # Synthesize the eye-off state on the spot from eye.svg with a clean
        # knockout halo + diagonal slash so no separate eye-off.svg is needed.
        x1, y1, x2, y2 = pad + 3 * k, pad + 3 * k, pad + 21 * k, pad + 21 * k
        canvas.create_line(x1, y1, x2, y2, fill=bg, width=w + max(2.0, 2.2 * scale), capstyle='round')
        canvas.create_line(x1, y1, x2, y2, fill=color, width=w, capstyle='round')


def toggle_entry_visibility(entry, eye_canvas=None, scale: float = 1.0, bg: str = _BG) -> bool:
    """Toggle a Tk Entry between masked and plaintext; return True if now visible."""
    revealed = entry.cget('show') == ''
    new_revealed = not revealed
    entry.configure(show='' if new_revealed else _MASK_CHAR)
    if eye_canvas is not None:
        _render_eye_state(eye_canvas, new_revealed, scale=scale, bg=bg)
    return new_revealed


def _create_password_field(parent, label_text: str):
    import tkinter as tk
    s = _dpi_scale(parent)

    wrapper = tk.Frame(parent, bg=_BG)
    wrapper.pack(fill='x', pady=(0, round(10 * s)))

    tk.Label(
        wrapper,
        text=label_text,
        bg=_BG,
        fg=_LABEL,
        font=_ui_font(9, 'bold'),
        anchor='w',
    ).pack(fill='x', pady=(0, round(4 * s)))

    box = tk.Frame(
        wrapper,
        bg=_BG,
        highlightbackground=_BORDER,
        highlightcolor=_BORDER_FOCUS,
        highlightthickness=1,
        bd=0,
    )
    box.pack(fill='x')

    entry = tk.Entry(
        box,
        show=_MASK_CHAR,
        bg=_BG,
        fg=_TEXT,
        insertbackground=_TEXT,
        relief='flat',
        bd=0,
        highlightthickness=0,
        font=_ui_font(10),
    )
    entry.pack(side='left', fill='x', expand=True, padx=(round(10 * s), round(4 * s)), pady=round(7 * s))

    eye_wrap = tk.Frame(box, bg=_BG, cursor='hand2')
    eye_wrap.pack(side='right', padx=(0, round(4 * s)), pady=round(3 * s))
    eye_size = round(22 * s)
    eye = tk.Canvas(eye_wrap, width=eye_size, height=eye_size, bg=_BG, highlightthickness=0, bd=0, cursor='hand2')
    eye.pack(padx=round(3 * s), pady=round(2 * s))
    _render_eye_state(eye, revealed=False, scale=s)

    state = {'revealed': False, 'hover': False}

    def set_focus_border(focused: bool) -> None:
        box.configure(highlightbackground=_BORDER_FOCUS if focused else _BORDER)

    def _refresh_eye() -> None:
        bg = _ICON_HOVER_BG if state['hover'] else _BG
        color = _TEXT if state['hover'] else _MUTED_ICON
        eye_wrap.configure(bg=bg)
        eye.configure(bg=bg)
        _render_eye_state(eye, state['revealed'], color=color, scale=s, bg=bg)

    def on_toggle(_event=None) -> str:
        bg = _ICON_HOVER_BG if state['hover'] else _BG
        state['revealed'] = toggle_entry_visibility(entry, eye, scale=s, bg=bg)
        _refresh_eye()
        entry.focus_set()
        return 'break'

    def on_enter(_event=None) -> None:
        state['hover'] = True
        _refresh_eye()

    def on_leave(_event=None) -> None:
        state['hover'] = False
        _refresh_eye()

    entry.bind('<FocusIn>', lambda _e: set_focus_border(True))
    entry.bind('<FocusOut>', lambda _e: set_focus_border(False))
    for widget in (eye_wrap, eye):
        widget.bind('<Button-1>', on_toggle)
        widget.bind('<Enter>', on_enter)
        widget.bind('<Leave>', on_leave)

    return entry, eye


def _style_flat_button(button, *, bg: str, hover_bg: str, active_bg: str, fg: str, border: str | None = None) -> None:
    button.configure(
        bg=bg,
        fg=fg,
        activebackground=active_bg,
        activeforeground=fg,
        relief='flat',
        bd=0,
        cursor='hand2',
        font=_ui_font(9, 'bold' if bg == _PRIMARY else 'normal'),
        padx=18,
        pady=7,
        highlightthickness=1 if border else 0,
        highlightbackground=border or bg,
        highlightcolor=border or bg,
    )
    button.bind('<Enter>', lambda _e: button.configure(bg=hover_bg))
    button.bind('<Leave>', lambda _e: button.configure(bg=bg))


def _apply_window_icon(root) -> None:
    import tkinter as tk
    if os.name != 'nt':
        return
    icon_path = _find_window_icon()
    if icon_path:
        try:
            root.iconbitmap(default=icon_path)
        except tk.TclError:
            pass


def _center_window(root, min_width: int = 392) -> None:
    root.update_idletasks()
    s = _dpi_scale(root)
    w = max(root.winfo_reqwidth(), round(min_width * s))
    h = root.winfo_reqheight()
    x = max(0, (root.winfo_screenwidth() - w) // 2)
    y = max(0, (root.winfo_screenheight() - h) // 2)
    root.geometry(f'{w}x{h}+{x}+{y}')


def notify(title: str, message: str, error: bool = False) -> None:
    if not error and shutil.which('notify-send'):
        try:
            subprocess.Popen(
                ['notify-send', '--app-name=FolderVault', '--icon=foldervault', '--', title, message],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return
        except OSError:
            pass
    _enable_dpi_awareness()
    import tkinter as tk
    root = tk.Tk()
    heading = 'Action could not complete' if error else title
    root.title(title)
    root.configure(bg=_BG)
    root.resizable(False, False)
    root.attributes('-topmost', True)
    _apply_window_icon(root)

    s = _dpi_scale(root)
    body = tk.Frame(root, bg=_BG, padx=round(22 * s), pady=round(22 * s))
    body.pack(fill='both', expand=True)

    header = tk.Frame(body, bg=_BG)
    header.pack(fill='x')
    badge = _draw_error_badge(header) if error else _draw_lock_badge(header)
    badge.pack(side='left', anchor='n', padx=(0, round(14 * s)))

    text_col = tk.Frame(header, bg=_BG)
    text_col.pack(side='left', fill='x', expand=True)
    tk.Label(
        text_col,
        text=heading,
        bg=_BG,
        fg=_ERROR if error else _TEXT,
        font=_ui_font(12, 'bold'),
        anchor='w',
    ).pack(fill='x')
    tk.Label(
        text_col,
        text=message,
        bg=_BG,
        fg=_SUBTEXT,
        font=_ui_font(9),
        anchor='w',
        justify='left',
        wraplength=round(310 * s),
    ).pack(fill='x', pady=(round(4 * s), 0))

    tk.Frame(root, bg='#E5E7EB', height=1).pack(fill='x')
    footer = tk.Frame(root, bg=_FOOTER_BG, padx=round(22 * s), pady=round(12 * s))
    footer.pack(fill='x')

    ok_btn = tk.Button(footer, text='OK', command=root.destroy)
    _style_flat_button(ok_btn, bg=_PRIMARY, hover_bg=_PRIMARY_HOVER, active_bg=_PRIMARY_ACTIVE, fg='#FFFFFF')
    ok_btn.pack(side='right')

    root.bind('<Return>', lambda _e: root.destroy())
    root.bind('<Escape>', lambda _e: root.destroy())
    _center_window(root, min_width=400)
    ok_btn.focus_force()
    root.mainloop()


def ask_password(title: str, prompt: str, confirm: bool = False) -> str | None:
    _enable_dpi_awareness()
    import tkinter as tk
    root = tk.Tk()
    root.title(f'FolderVault \u2014 {title}')
    root.configure(bg=_BG)
    root.resizable(False, False)
    root.attributes('-topmost', True)
    _apply_window_icon(root)
    result: dict[str, str | None] = {'password': None}

    body = tk.Frame(root, bg=_BG, padx=22, pady=20)
    body.pack(fill='both', expand=True)

    # Header with crisp vector lock badge, title, and subtitle.
    header = tk.Frame(body, bg=_BG)
    header.pack(fill='x', pady=(0, 16))
    badge = _draw_lock_badge(header)
    badge.pack(side='left', padx=(0, 12))

    header_text = tk.Frame(header, bg=_BG)
    header_text.pack(side='left', fill='x', expand=True)
    tk.Label(
        header_text,
        text=title,
        bg=_BG,
        fg=_TEXT,
        font=_ui_font(12, 'bold'),
        anchor='w',
    ).pack(fill='x')
    tk.Label(
        header_text,
        text=prompt,
        bg=_BG,
        fg=_SUBTEXT,
        font=_ui_font(9),
        anchor='w',
        justify='left',
        wraplength=290,
    ).pack(fill='x', pady=(2, 0))

    entry, _entry_eye = _create_password_field(body, 'Password')
    confirm_entry = None
    if confirm:
        confirm_entry, _confirm_eye = _create_password_field(body, 'Confirm password')

    error_var = tk.StringVar(value='')
    error_label = tk.Label(
        body,
        textvariable=error_var,
        bg=_BG,
        fg=_ERROR,
        font=_ui_font(9),
        anchor='w',
        justify='left',
        wraplength=336,
    )

    def _resize_and_center() -> None:
        _center_window(root, min_width=392)

    def set_error(message: str) -> None:
        error_var.set(message)
        if message:
            if not error_label.winfo_ismapped():
                error_label.pack(fill='x', pady=(0, 2))
        elif error_label.winfo_ismapped():
            error_label.pack_forget()
        _resize_and_center()

    def submit(_event=None):
        password = entry.get()
        if not password:
            set_error('Enter a password.')
            entry.focus_set()
            return
        if confirm_entry is not None:
            pw_error = validate_new_password(password)
            if pw_error:
                set_error(pw_error)
                entry.focus_set()
                return
            if password != confirm_entry.get():
                set_error('Passwords do not match.')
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
    root.bind('<Escape>', lambda _e: root.destroy())

    # Subtle divider + footer action bar.
    tk.Frame(root, bg='#E5E7EB', height=1).pack(fill='x')
    footer = tk.Frame(root, bg=_FOOTER_BG, padx=22, pady=12)
    footer.pack(fill='x')

    ok_btn = tk.Button(footer, text='Continue', command=submit)
    _style_flat_button(ok_btn, bg=_PRIMARY, hover_bg=_PRIMARY_HOVER, active_bg=_PRIMARY_ACTIVE, fg='#FFFFFF')
    ok_btn.pack(side='right')

    cancel_btn = tk.Button(footer, text='Cancel', command=root.destroy)
    _style_flat_button(cancel_btn, bg='#FFFFFF', hover_bg='#F3F4F6', active_bg='#E5E7EB', fg='#1F2937', border=_BORDER)
    cancel_btn.pack(side='right', padx=(0, 8))

    # Enforce clean minimum width and center dialog on screen.
    _resize_and_center()

    entry.focus_force()
    root.mainloop()
    return result['password']


def run_tk(action: str, path: str, executor) -> None:
    try:
        executor(action, path, ask_password, notify)
    except Exception as exc:
        notify('FolderVault', str(exc), error=True)
