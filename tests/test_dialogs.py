import tkinter as tk

import pytest

from core.dialogs import ask_tag, show_centered


@pytest.mark.parametrize("key, expected", [("<Return>", "sad"), ("<Escape>", None)])
def test_ask_tag(key, expected):
    root = tk.Tk()

    def answer():
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        entry = next(child for child in window.winfo_children() if child.winfo_class() == "TEntry")
        entry.focus_force()
        entry.insert(0, "sad")
        window.update()
        entry.event_generate(key)

    root.after(100, answer)
    result = ask_tag(root)
    root.destroy()
    assert result == expected


@pytest.mark.parametrize("screens, parent, expected", [
    ((-1920, 0), (-1000, 90), "+-700+256"),  # a second screen on the left
    ((0, 0), (-500, -300), "+0+0"),
])
def test_dialog_opens_above_its_window_on_every_screen(monkeypatch, screens, parent, expected):
    root = tk.Tk()
    try:
        window, positions = tk.Toplevel(root), []
        for widget, sizes in (
            (root, {"rootx": parent[0], "rooty": parent[1], "width": 800, "height": 600}),
            (window, {"vrootx": screens[0], "vrooty": screens[1], "reqwidth": 200, "reqheight": 100}),
        ):
            for name, value in sizes.items():
                monkeypatch.setattr(widget, f"winfo_{name}", lambda value=value: value)
        monkeypatch.setattr(window, "geometry", positions.append)
        show_centered(window, root)
        assert positions == [expected]
    finally:
        root.destroy()
