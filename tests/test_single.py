import ctypes
import subprocess
import sys
import tkinter as tk
from pathlib import Path
from tkinter import messagebox
from uuid import uuid4

import pytest

from core import app as app_module
from core.single import claim, release, show_window

PROJECT = Path(app_module.__file__).resolve().parents[1]
WM_CLOSE = 0x10


@pytest.fixture
def name():
    return f"Beatfinder test {uuid4()}"


def claim_elsewhere(name):
    code = "import sys; from core.single import claim; print(claim(sys.argv[1]))"
    return subprocess.run([sys.executable, "-c", code, name], cwd=PROJECT, capture_output=True, text=True).stdout.strip()


def test_only_the_first_start_gets_the_name(name):
    assert claim(name) is True
    assert claim_elsewhere(name) == "False"


def test_name_is_free_again_after_the_program_ends(name):
    assert claim_elsewhere(name) == "True"
    assert claim_elsewhere(name) == "True"


def test_name_can_be_given_to_another_program(name):
    """After an update, the new version starts while the old one is still closing."""
    assert claim(name) is True
    release(name)
    assert claim_elsewhere(name) == "True"
    assert claim(name) is True
    assert claim_elsewhere(name) == "False"


def test_a_name_that_is_taken_can_still_be_released_by_its_owner(name):
    assert claim(name) is True
    assert claim(name) is False
    release(name)
    assert claim_elsewhere(name) == "True"
    release(name)  # without having it


CLOSED_WHILE_SAVING = """
import sys, threading
from pathlib import Path
from core import app

def start(window, *_):
    threading.Thread(target=sys.stdin.read).start()  # like a ZIP that is not finished yet
    window.after(1, window.destroy)

app.TITLE, app.App = sys.argv[1], start
app.run(None, Path("config.json"))
print("closed", flush=True)
"""


def test_name_is_free_as_soon_as_the_window_is_closed(name):
    """The program can go on without its window until a ZIP is finished."""
    with subprocess.Popen([sys.executable, "-c", CLOSED_WHILE_SAVING, name], cwd=PROJECT, text=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as program:
        assert "closed" in iter(lambda: program.stdout.readline().strip(), "")
        assert claim_elsewhere(name) == "True"
        assert program.poll() is None
        program.stdin.close()
        assert program.wait(10) == 0


def test_minimized_window_is_restored(name):
    window = tk.Tk()
    try:
        window.title(name)
        window.iconify()
        window.update()
        show_window(name)
        window.update()
        assert window.state() == "normal"
    finally:
        window.destroy()


def in_front():
    title = ctypes.create_unicode_buffer(100)
    ctypes.windll.user32.GetWindowTextW(ctypes.windll.user32.GetForegroundWindow(), title, 100)
    return title.value


@pytest.mark.parametrize("dialog", [False, True])
@pytest.mark.parametrize("minimized", [False, True])
def test_window_or_its_open_dialog_comes_to_the_front(name, dialog, minimized):
    window = tk.Tk()
    try:
        window.title(name)
        window.update()
        if dialog:
            box = tk.Toplevel(window)
            box.title(f"{name} dialog")
            box.transient(window)
            window.update()
        if minimized:
            window.iconify()
        other = tk.Toplevel(window)
        other.title("other")
        other.focus_force()
        window.update()
        assert in_front() == "other"
        show_window(name)
        window.update()
        assert in_front() == (f"{name} dialog" if dialog else name)
    finally:
        window.destroy()


def test_error_during_the_start_comes_to_the_front(name):
    """The error box opens before the main window is shown."""
    window = tk.Tk()
    seen = []

    def check():
        try:
            other.focus_force()
            seen.append(in_front())
            show_window(name)
            seen.append(in_front())
        finally:
            ctypes.windll.user32.PostMessageW(ctypes.windll.user32.FindWindowW("#32770", f"{name} error"), WM_CLOSE, 0, 0)

    try:
        window.title(name)
        window.withdraw()
        other = tk.Toplevel(window)
        other.title("other")
        window.update()
        window.after(200, check)
        messagebox.showerror(f"{name} error", "Test", parent=window)
        assert seen == ["other", f"{name} error"]
    finally:
        window.destroy()


def test_window_that_is_still_starting_stays_hidden(name):
    window = tk.Tk()
    try:
        window.title(name)
        window.withdraw()
        window.update()
        show_window(name)
        window.update()
        assert window.state() == "withdrawn"
    finally:
        window.destroy()


def test_missing_window_is_ignored(name):
    show_window(name)


def test_second_start_shows_the_running_window_instead_of_a_new_one(name, monkeypatch, tmp_path):
    shown = []
    monkeypatch.setattr(app_module, "TITLE", name)
    monkeypatch.setattr(app_module, "show_window", shown.append, raising=False)
    monkeypatch.setattr(app_module.tk, "Tk", lambda: pytest.fail("opened a second window"))
    claim(name)
    app_module.run(None, tmp_path / "config.json")
    assert shown == [name]
