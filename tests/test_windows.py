import ctypes
import os
import struct
import subprocess
import sys
import tkinter as tk
from ctypes import HRESULT, POINTER, WINFUNCTYPE, byref, c_void_p, wintypes
from pathlib import Path, PureWindowsPath
from tkinter import messagebox
from uuid import uuid4

import pytest

from core import app as app_module
from core import windows
from core.windows import CF_HDROP, claim, drag_files, explorer_command, file_list, release, show_window

PROJECT = Path(app_module.__file__).resolve().parents[1]
WM_CLOSE = 0x10


def test_file_list_is_what_windows_expects():
    path = Path(r"C:\Beats\pi'erre, type beat\märchenkönig 140bpm f♯min.mp3")
    data = file_list(path)
    offset, x, y, outside_window, is_unicode = struct.unpack_from("<IiiII", data)
    assert (offset, x, y, outside_window, is_unicode) == (20, 0, 0, 0, 1)
    assert data[offset:].decode("utf-16-le") == f"{path}\0\0"  # one end for the path, one for the list


def test_file_list_contains_the_whole_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert file_list(Path("x.mp3"))[20:].decode("utf-16-le") == f"{tmp_path / 'x.mp3'}\0\0"


def test_file_list_contains_several_paths_in_their_order():
    paths = [Path(r"C:\Beats\b 90bpm.mp3"), Path(r"D:\märchen\a 100bpm.wav")]
    assert file_list(*paths)[20:].decode("utf-16-le") == f"{paths[0]}\0{paths[1]}\0\0"


def test_file_windows_cannot_find_is_an_error(tmp_path):
    with pytest.raises(OSError):
        drag_files([tmp_path / "missing 140bpm.mp3"], 0)


def test_one_missing_file_among_others_is_an_error(tmp_path):
    (tmp_path / "there.mp3").touch()
    with pytest.raises(OSError):
        drag_files([tmp_path / "there.mp3", tmp_path / "missing.mp3"], 0)


class Format(ctypes.Structure):
    _fields_ = [("format", wintypes.WORD), ("device", c_void_p), ("aspect", wintypes.DWORD), ("index", wintypes.LONG),
                ("medium", wintypes.DWORD)]


class Medium(ctypes.Structure):
    _fields_ = [("medium", wintypes.DWORD), ("handle", c_void_p), ("owner", c_void_p)]


def dropped_files(data):
    """Reads the files like the program they are dropped into."""
    get_data = WINFUNCTYPE(HRESULT, POINTER(Format), POINTER(Medium))(3, "GetData")
    shell32, ole32 = ctypes.WinDLL("shell32"), ctypes.OleDLL("ole32")
    shell32.DragQueryFileW.argtypes = c_void_p, wintypes.UINT, wintypes.LPWSTR, wintypes.UINT
    ole32.ReleaseStgMedium.argtypes, ole32.ReleaseStgMedium.restype = (POINTER(Medium),), None
    medium = Medium()
    get_data(data, byref(Format(CF_HDROP, None, 1, -1, 1)), byref(medium))
    names = []
    for index in range(shell32.DragQueryFileW(medium.handle, 0xFFFFFFFF, None, 0)):
        name = ctypes.create_unicode_buffer(1000)
        shell32.DragQueryFileW(medium.handle, index, name, len(name))
        names.append(name.value)
    ole32.ReleaseStgMedium(byref(medium))
    return names


@pytest.mark.parametrize("names", [
    ["one/a 90bpm.mp3"],
    ["one/b 90bpm.mp3", "two/deeper/märchen, 'f♯min'.wav", "one/a 90bpm.mp3"],
])
def test_files_from_different_folders_are_all_dropped(tmp_path, monkeypatch, names):
    paths = [tmp_path / name for name in names]
    for path in paths:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"beat")
    dropped, offered = [], []

    def drop(window, data, source, effects, effect):
        dropped.extend(dropped_files(data))
        offered.append(effects)

    monkeypatch.setattr(windows, "_do_drag_drop", drop)
    drag_files(paths, 0)
    assert [os.path.normcase(name) for name in dropped] == [os.path.normcase(path) for path in paths]
    assert offered == [windows.DROPEFFECT_COPY]  # never moved


def test_explorer_command_quotes_only_the_path():
    path = PureWindowsPath(r"F:\Beats\pi'erre, type beat\märchenkönig 140bpm fmin.mp3")
    assert explorer_command(path) == (
        'explorer /select,"F:\\Beats\\pi\'erre, type beat\\märchenkönig 140bpm fmin.mp3"'
    )


@pytest.fixture
def name():
    return f"Beatfinder test {uuid4()}"


def claim_elsewhere(name):
    code = "import sys; from core.windows import claim; print(claim(sys.argv[1]))"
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
