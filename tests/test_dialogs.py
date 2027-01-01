import tkinter as tk
from tkinter import ttk

import pytest

from core.dialogs import SHORTCUTS, Tooltip, UpdateWindow, ask_for_updates, ask_tag, show_centered, show_shortcuts
from core.version import VERSION


@pytest.fixture
def root():
    root = tk.Tk()
    yield root
    root.destroy()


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


@pytest.fixture
def tooltip(root):
    return Tooltip(root)


def popup(root):
    return next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))


def test_show_sets_the_text_and_leaves_the_focus_where_it_was(root, tooltip):
    entry = ttk.Entry(root)
    entry.pack()
    root.update()
    entry.focus_force()
    root.update()
    before = str(root.tk.call("focus"))
    tooltip.show("night drive.mp3", 100, 100)
    root.update()
    assert tooltip.text == "night drive.mp3"
    assert popup(root).winfo_viewable()
    assert str(root.tk.call("focus")) == before == str(entry)


def test_hiding_twice_is_fine(root, tooltip):
    tooltip.show("night drive.mp3", 100, 100)
    for _ in range(2):
        tooltip.hide()
        root.update()
        assert tooltip.text == "" and not popup(root).winfo_viewable()


@pytest.mark.parametrize("text", ["night drive 140bpm f#min.mp3", "a very long folder/" * 20])
def test_it_stays_on_the_screen_and_never_under_the_mouse(root, tooltip, text):
    right, bottom = root.winfo_screenwidth(), root.winfo_screenheight()
    for x, y in ((100, 100), (right - 5, 100), (100, bottom - 5), (right - 5, bottom - 5)):
        tooltip.show(text, x, y)
        root.update()
        window = popup(root)
        left, top = window.winfo_rootx(), window.winfo_rooty()
        width, height = window.winfo_width(), window.winfo_height()
        assert 0 <= left and left + width <= right and 0 <= top and top + height <= bottom
        assert not (left <= x < left + width and top <= y < top + height)


def texts(widget):
    own = [str(widget["text"])] if widget.winfo_class() == "TLabel" else []
    return own + [text for child in widget.winfo_children() for text in texts(child)]


def test_the_window_shows_every_shortcut_and_the_version(root):
    window = show_shortcuts(root)
    root.update()
    assert window.winfo_viewable()
    assert texts(window) == [*(text for shortcut in SHORTCUTS for text in shortcut), f"Beatfinder {VERSION}"]


@pytest.mark.parametrize("key", ["<Escape>", "<F1>"])
def test_the_window_can_be_closed_with_a_key(root, key):
    window = show_shortcuts(root)
    window.focus_force()
    window.update()
    window.event_generate(key)
    assert not window.winfo_exists()


def test_opening_it_twice_shows_the_same_window_again(root):
    window = show_shortcuts(root)
    assert show_shortcuts(root) is window
    window.destroy()
    assert show_shortcuts(root) is not window


def test_beatfinder_can_be_used_beside_it(root):
    show_shortcuts(root)
    root.update()
    assert not root.grab_current()


def checkboxes(window):
    return [child for child in window.winfo_children() if child.winfo_class() == "TCheckbutton"]


def test_without_updates_there_is_no_checkbox(root):
    assert not checkboxes(show_shortcuts(root))


def test_the_checkbox_for_updates(root):
    allowed, calls = tk.BooleanVar(root, True), []
    box, = checkboxes(show_shortcuts(root, allowed, lambda: calls.append(allowed.get())))
    assert box["text"] == "Look for updates once a day"
    assert box.instate(["selected"])
    box.invoke()
    box.invoke()
    assert calls == [False, True]


def children(widget, kind):
    own = [widget] if widget.winfo_class() == kind else []
    return own + [found for child in widget.winfo_children() for found in children(child, kind)]


def button(window, text):
    return next(button for button in children(window, "TButton") if button["text"] == text)


def shown(window):
    return " ".join(str(label["text"]) for label in children(window, "TLabel") if label.winfo_ismapped())


@pytest.mark.parametrize("answer, expected", [("Yes", True), ("No", False), ("<Escape>", False), ("close", False)])
def test_question(root, answer, expected):
    seen = []

    def reply():
        window = next(child for child in root.winfo_children() if isinstance(child, tk.Toplevel))
        window.update()  # the first window takes a moment to appear
        seen.append(shown(window))
        if answer == "close":
            window.tk.call(*window.tk.splitlist(window.protocol("WM_DELETE_WINDOW") or f"destroy {window}"))
        elif answer.startswith("<"):
            window.focus_force()
            window.update()
            window.event_generate(answer)
        else:
            button(window, answer).invoke()

    root.after(100, reply)
    assert ask_for_updates(root) is expected
    assert "Look for updates once a day?" in seen[0] and "IP address" in seen[0]


@pytest.fixture
def stopped():
    return []


@pytest.fixture
def window(root, stopped):
    root.update()
    window = UpdateWindow(root, "1.2.1", "1.3.0", lambda: stopped.append(True))
    root.update()
    return window


def test_progress(root, window):
    assert "Beatfinder 1.2.1 → 1.3.0" in shown(window.window)
    assert "Your stars, tags and settings stay." in shown(window.window)
    window.show_progress(60, 100)
    root.update()
    assert "Downloading… 60 %" in shown(window.window)
    assert float(children(window.window, "TProgressbar")[0]["value"]) == 60
    window.show_progress(100, 100)
    root.update()
    assert "Checking the file…" in shown(window.window)
    window.show_restart()
    assert "Restarting…" in shown(window.window)


def test_it_blocks_the_main_window(root, window):
    assert root.grab_current() == window.window


@pytest.mark.parametrize("how", ["button", "<Escape>"])
def test_not_now(root, window, stopped, how):
    if how == "button":
        button(window.window, "Not now").invoke()
    else:
        window.window.focus_force()
        root.update()
        window.window.event_generate(how)
    assert stopped == [True]
    assert not window.window.winfo_exists()


def test_a_failure_stays_until_it_is_closed(root, window, stopped):
    window.show_failure("It did not work.")
    root.update()
    assert "It did not work." in shown(window.window)
    assert not any(bar.winfo_ismapped() for bar in children(window.window, "TProgressbar"))
    assert [button["text"] for button in children(window.window, "TButton") if button.winfo_ismapped()] == ["Close"]
    button(window.window, "Close").invoke()
    assert not window.window.winfo_exists()


def test_a_failure_with_a_link(root, window):
    opened = []
    window.show_failure("Write-protected.", lambda: opened.append(True))
    root.update()
    button(window.window, "Open download page").invoke()
    assert opened == [True]
