"""Tkinter fallback user interface for Windows and minimal Linux systems."""
from __future__ import annotations

import shutil
import subprocess

from ..core import validate_new_password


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
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    root.attributes('-topmost', True)
    if error:
        messagebox.showerror(title, message, parent=root)
    else:
        messagebox.showinfo(title, message, parent=root)
    root.destroy()


def ask_password(title: str, prompt: str, confirm: bool = False) -> str | None:
    import tkinter as tk
    root = tk.Tk()
    root.title(title)
    root.resizable(False, False)
    root.attributes('-topmost', True)
    result: dict[str, str | None] = {'password': None}

    frame = tk.Frame(root, padx=16, pady=14)
    frame.pack(fill='both', expand=True)

    tk.Label(frame, text=prompt, anchor='w', justify='left', wraplength=320).pack(fill='x', pady=(0, 8))

    entry = tk.Entry(frame, show='*', width=34)
    entry.pack(fill='x', pady=(0, 8))

    confirm_entry = None
    if confirm:
        confirm_entry = tk.Entry(frame, show='*', width=34)
        confirm_entry.pack(fill='x', pady=(0, 4))

    error_var = tk.StringVar(value='')
    error_label = tk.Label(frame, textvariable=error_var, fg='#b91c1c', anchor='w', justify='left', wraplength=320)
    error_label.pack(fill='x', pady=(0, 6))

    def submit(_event=None):
        password = entry.get()
        if not password:
            error_var.set('Enter a password.')
            entry.focus_set()
            return
        if confirm_entry is not None:
            pw_error = validate_new_password(password)
            if pw_error:
                error_var.set(pw_error)
                entry.focus_set()
                return
            if password != confirm_entry.get():
                error_var.set('Passwords do not match.')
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

    buttons = tk.Frame(frame)
    buttons.pack(fill='x', pady=(4, 0))
    tk.Button(buttons, text='Continue', command=submit).pack(side='right')
    tk.Button(buttons, text='Cancel', command=root.destroy).pack(side='right', padx=(0, 8))

    # Center dialog on screen.
    root.update_idletasks()
    w, h = root.winfo_width(), root.winfo_height()
    x = max(0, (root.winfo_screenwidth() - w) // 2)
    y = max(0, (root.winfo_screenheight() - h) // 2)
    root.geometry(f'+{x}+{y}')

    entry.focus_force()
    root.mainloop()
    return result['password']


def run_tk(action: str, path: str, executor) -> None:
    try:
        executor(action, path, ask_password, notify)
    except Exception as exc:
        notify('FolderVault', str(exc), error=True)
