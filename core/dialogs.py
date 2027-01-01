import ctypes
import sys
import tkinter as tk
from tkinter import ttk

from core.theme import BACKGROUND, darken_title_bar, load_theme


def new_window(parent: tk.Misc, title: str, class_name: str = "Toplevel") -> tk.Toplevel:
    """Hidden until show_centered, otherwise the title bar flashes white."""
    theme = load_theme(parent)
    window = tk.Toplevel(parent, class_=class_name, background=BACKGROUND, padx=theme.line, pady=theme.line)
    window.withdraw()
    window.title(title)
    window.iconphoto(False, theme.window_icon)
    window.resizable(False, False)
    window.transient(parent.winfo_toplevel())
    return window


def show_centered(window: tk.Toplevel, parent: tk.Misc) -> None:
    window.update_idletasks()
    x = parent.winfo_rootx() + (parent.winfo_width() - window.winfo_reqwidth()) // 2
    y = parent.winfo_rooty() + (parent.winfo_height() - window.winfo_reqheight()) // 3
    # The virtual root spans all screens. One on the left of the main screen or above it has negative positions.
    window.geometry(f"+{max(x, window.winfo_vrootx())}+{max(y, window.winfo_vrooty())}")
    darken_title_bar(window)
    window.deiconify()


def is_blocked(window: tk.Tk | tk.Toplevel) -> bool:
    """While another window has to be answered first: one of Beatfinder, or one of Windows, such as the choice of a folder."""
    if window.tk.call("grab", "current", window):
        return True
    return sys.platform == "win32" and not ctypes.windll.user32.IsWindowEnabled(ctypes.c_void_p(int(window.wm_frame(), 16)))


def ask_tag(parent: tk.Misc) -> str | None:
    theme = load_theme(parent)
    answers: list[str] = []
    window = new_window(parent, "New tag")

    def accept(_=None) -> None:
        answers.append(entry.get())
        window.destroy()

    entry = ttk.Entry(window, width=28, font=theme.body)
    entry.grid(row=0, column=0, sticky="ns")
    ttk.Button(window, text="Add", command=accept).grid(row=0, column=1, sticky="ns", padx=(theme.line // 2, 0))
    window.bind("<Return>", accept)
    window.bind("<Escape>", lambda _: window.destroy())

    show_centered(window, parent)
    window.grab_set()
    entry.focus_set()
    window.wait_window()
    return answers[0] if answers else None
