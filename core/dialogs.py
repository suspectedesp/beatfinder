import ctypes
import sys
import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from core.theme import BACKGROUND, BORDER, darken_title_bar, load_theme
from core.version import VERSION

SHORTCUTS_CLASS = "Shortcuts"  # how an open window is found again
SHORTCUTS = (
    ("Space", "Play / stop"),
    ("Up / down", "Change the beat"),
    ("Right / left", "Open / close the versions"),
    ("F", "Set or remove the star"),
    ("T, right-click", "Choose tags"),
    ("R", "Play a random beat"),
    ("Enter, double-click", "Show in Explorer"),
    ("Ctrl+A", "Select all rows"),
    ("Ctrl+C", "Copy the selected files"),
    ("Drag a beat", "Copy it into another program"),
    ("Click the waveform", "Jump there"),
    ("Right-drag on the waveform", "Repeat this part"),
    ("F1", "Show this list"),
)

UPDATE_QUESTION = "Look for updates once a day?"
UPDATE_EXPLANATION = (
    "Beatfinder then asks GitHub for the newest version when you start it. "
    "GitHub sees your IP address, as with any website. Nothing about you or your beats is sent."
)
UPDATE_WIDTH = 24  # lines of text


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


class Tooltip:
    """A small window next to the mouse. It never takes the focus."""

    def __init__(self, window: tk.Misc) -> None:
        theme = load_theme(window)
        self.line = theme.line
        self.text = ""
        self.window = tk.Toplevel(window, background=BORDER, padx=1, pady=1)
        self.window.withdraw()
        self.window.overrideredirect(True)  # no title bar, and Windows does not give it the focus
        self.label = ttk.Label(self.window, style="Tooltip.TLabel", wraplength=self.line * 40)
        self.label.pack()

    def show(self, text: str, x: int, y: int) -> None:
        """Below this point, which is where the mouse is, or above it at the bottom of the screen."""
        self.text = text
        self.label.configure(text=text)
        self.window.update_idletasks()
        width, height = self.window.winfo_reqwidth(), self.window.winfo_reqheight()
        # The virtual root spans all screens, so the tooltip also works on a second one.
        left, top = self.window.winfo_vrootx(), self.window.winfo_vrooty()
        right, bottom = left + self.window.winfo_vrootwidth(), top + self.window.winfo_vrootheight()
        below, above = y + self.line * 5 // 4, y - self.line // 2 - height
        self.window.geometry(f"+{max(min(x, right - width), left)}+{below if below + height <= bottom else max(above, top)}")
        self.window.deiconify()

    def hide(self) -> None:
        if self.text:
            self.text = ""
            self.window.withdraw()


def show_shortcuts(
        parent: tk.Misc, updates_allowed: tk.BooleanVar | None = None, on_switch: Callable[[], None] | None = None,
) -> tk.Toplevel:
    """Without waiting for it to be closed, so that Beatfinder can be used beside it."""
    for window in parent.winfo_children():
        if window.winfo_class() == SHORTCUTS_CLASS:
            window.lift()
            window.focus_set()
            return window
    line = load_theme(parent).line
    window = new_window(parent, "Shortcuts", SHORTCUTS_CLASS)
    for row, (keys, effect) in enumerate(SHORTCUTS):
        gap = line // 3 if row else 0
        ttk.Label(window, text=keys).grid(row=row, column=0, sticky="w", pady=(gap, 0))
        ttk.Label(window, text=effect, style="MutedBody.TLabel").grid(
            row=row, column=1, sticky="w", padx=(line * 2, 0), pady=(gap, 0))
    ttk.Label(window, text=f"Beatfinder {VERSION}", style="Muted.TLabel").grid(
        row=len(SHORTCUTS), column=0, sticky="w", pady=(line, 0))
    if updates_allowed:
        ttk.Checkbutton(
            window, text="Look for updates once a day", variable=updates_allowed, command=on_switch,
            style="Toggle.TCheckbutton",
        ).grid(row=len(SHORTCUTS), column=1, sticky="e", padx=(line * 2, 0), pady=(line, 0))
    for key in ("<Escape>", "<F1>"):
        window.bind(key, lambda _: window.destroy())
    show_centered(window, parent)
    window.focus_set()
    return window


def ask_for_updates(parent: tk.Misc) -> bool:
    """Closing the window counts as No."""
    line = load_theme(parent).line
    answers: list[bool] = []
    window = new_window(parent, "Updates")

    def answer(allowed: bool) -> None:
        answers.append(allowed)
        window.destroy()

    ttk.Label(window, text=UPDATE_QUESTION).grid(row=0, column=0, columnspan=2, sticky="w")
    ttk.Label(window, text=UPDATE_EXPLANATION, style="MutedBody.TLabel", wraplength=line * UPDATE_WIDTH).grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(line // 2, line))
    window.columnconfigure(0, weight=1)
    yes = ttk.Button(window, text="Yes", command=lambda: answer(True))
    yes.grid(row=2, column=0, sticky="e")
    ttk.Button(window, text="No", command=lambda: answer(False)).grid(row=2, column=1, padx=(line // 2, 0))
    window.bind("<Escape>", lambda _: window.destroy())

    show_centered(window, parent)
    window.grab_set()
    window.focus_set()
    window.wait_window()
    return bool(answers and answers[0])


class UpdateWindow:
    """Blocks the main window, so that nothing starts to play or to be saved shortly before the restart."""

    def __init__(self, parent: tk.Misc, current: str, new: str, on_close: Callable[[], None]) -> None:
        line = load_theme(parent).line
        self.on_close = on_close
        window = self.window = new_window(parent, "Updating…")
        window.columnconfigure(0, weight=1, minsize=line * UPDATE_WIDTH)
        self.status = tk.StringVar(window, "Downloading…")
        ttk.Label(window, text=f"Beatfinder {current} → {new}").grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Label(window, textvariable=self.status, style="MutedBody.TLabel", wraplength=line * UPDATE_WIDTH).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(line // 2, 0))
        self.bar = ttk.Progressbar(window, maximum=100)
        self.bar.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(line // 2, 0))
        self.note = ttk.Label(window, text="Your stars, tags and settings stay.", style="Muted.TLabel")
        self.note.grid(row=3, column=0, sticky="w", pady=(line, 0))
        self.link = ttk.Button(window, text="Open download page")
        self.button = ttk.Button(window, text="Not now", command=self.close)
        self.button.grid(row=3, column=1, sticky="e", padx=(line // 2, 0), pady=(line, 0))
        window.protocol("WM_DELETE_WINDOW", self.close)
        window.bind("<Escape>", lambda _: self.close())
        show_centered(window, parent)
        window.grab_set()
        window.focus_set()

    def show_progress(self, received: int, size: int) -> None:
        percent = received * 100 // size
        self.bar["value"] = percent
        self.status.set("Checking the file…" if received >= size else f"Downloading… {percent} %")

    def show_restart(self) -> None:
        self.status.set("Restarting…")
        self.window.update_idletasks()

    def show_failure(self, text: str, open_page: Callable[[], None] | None = None) -> None:
        self.status.set(text)
        self.bar.grid_remove()
        self.note.grid_remove()
        self.button.configure(text="Close")
        if open_page:
            self.link.configure(command=open_page)
            self.link.grid(row=3, column=0, sticky="e", pady=self.button.grid_info()["pady"])

    def close(self) -> None:
        self.window.destroy()
        self.on_close()
