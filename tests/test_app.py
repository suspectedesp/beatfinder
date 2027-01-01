import json
import os
import threading
import time
import tkinter as tk
import zipfile
from datetime import date

import pytest

from core import app as app_module
from core.app import App
from core.preview import PreviewError
from core.theme import ACCENT, ACCENT_LIGHT, load_theme
from core.update import Release, UpdateError, WriteProtected
from core.version import VERSION
from core.waveform import Waveform

NOON = 1798455600  # 2026-12-28, midday in Europe


class SilentPreview:
    def __init__(self):
        self.current = None
        self.played = []
        self.closed = False
        self.error = None
        self.unplayable = set()
        self.length = 200
        self.position = 0
        self.section = None
        self.loop_error = None
        self.waveforms = {}
        self.asked = []
        self.prepared = []

    @property
    def duration(self):
        return self.length if self.current else 0

    def seek(self, seconds):
        self.position = seconds
        if self.section and not self.section[0] <= seconds < self.section[1]:
            self.section = None

    def waveform(self, path, wanted=lambda: True):
        if not wanted():
            return None
        self.asked.append(path.stem)
        return self.waveforms.get(path.stem)

    def prepare(self, path):
        self.prepared.append(path.stem)

    def loop(self, path, start, end):
        if self.loop_error:
            raise self.loop_error
        self.current = path
        self.section = (start, end)
        self.position = start

    def unloop(self):
        self.section = None

    @property
    def is_playing(self):
        return self.current is not None

    def play(self, path, start=0):
        if self.error:
            raise self.error
        if path.stem in self.unplayable:
            raise PreviewError("This file cannot be played.")
        self.current = path
        self.position = start
        self.section = None
        self.played.append(path.stem)

    def stop(self):
        self.current = None
        self.section = None

    def set_volume(self, value):
        pass

    def close(self):
        self.stop()
        self.closed = True


@pytest.fixture(scope="module")
def tk_root():
    root = tk.Tk()
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def errors(monkeypatch):
    shown = []
    monkeypatch.setattr(app_module.messagebox, "showerror", lambda title, text, **_: shown.append(text))
    return shown


@pytest.fixture
def opened(monkeypatch):
    paths = []
    monkeypatch.setattr(app_module, "show_in_explorer", lambda path: paths.append(path.stem))
    return paths


@pytest.fixture
def copied(monkeypatch):
    paths = []
    monkeypatch.setattr(app_module, "copy_files", lambda files, window: paths.extend(path.stem for path in files))
    return paths


@pytest.fixture
def dragged(monkeypatch):
    paths = []
    monkeypatch.setattr(app_module, "drag_files", lambda files, window: paths.extend(path.stem for path in files))
    return paths


def add_beat(stick, name, days_old, folder=None):
    file = stick / "Beats" / (folder or name) / f"{name}.mp3"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.touch()
    os.utime(file, (NOON - days_old * 86400,) * 2)


@pytest.fixture
def stick(tmp_path):
    for days_old, name in enumerate(["Gameboy 160bpm bmin", "was geht 140bpm gmin", "was los 140bpm gmin"]):
        add_beat(tmp_path, name, days_old)
    (tmp_path / "config.json").write_text('{"search_folders": ["Beats"]}', encoding="utf-8")
    return tmp_path


@pytest.fixture
def app(tk_root, stick, errors, opened):
    window = tk.Toplevel(tk_root)
    app = App(window, stick, stick / "config.json", SilentPreview())
    wait(app, lambda: not app.scanning)
    yield app
    if window.winfo_exists():
        app.close()


def wait(app, condition, seconds=3):
    end = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < end, "timed out"
        app.window.update()
        time.sleep(0.005)


def settle(app):
    wait(app, lambda: app.search_job is None)
    app.window.update()


def rows(app):
    return [app.rows[row].name for row in app.tree.get_children()]


def find(app, name="", bpm="", key=""):
    app.name.set(name)
    app.bpm.set(bpm)
    app.key.set(key)
    settle(app)


def focus(app, widget):
    """Windows does not always hand over the focus at the first try, and it can take it back."""
    def focused():
        widget.focus_force()
        app.window.update()
        return str(app.window.tk.call("focus")) == str(widget)

    wait(app, focused)


def press(app, key):
    focus(app, app.tree)
    app.tree.event_generate(key)
    app.window.update()


def rescan(app):
    app.rescan()
    wait(app, lambda: not app.scanning)


def click(app, row, column):
    app.window.update()
    x, y, width, height = app.tree.bbox(row, column)
    click_at(app, x + width // 2, y + height // 2)


def click_at(app, x, y):
    app.tree.event_generate("<ButtonPress-1>", x=x, y=y)
    app.tree.event_generate("<ButtonRelease-1>", x=x, y=y)
    app.window.update()


def drag(app, row, column, distance=100):
    app.window.update()
    x, y, width, height = app.tree.bbox(row, column)
    x, y = x + width // 2, y + height // 2
    app.tree.event_generate("<ButtonPress-1>", x=x, y=y)
    for moved in (distance // 2, distance, distance + 1):
        app.tree.event_generate("<B1-Motion>", x=x, y=y + moved)
    app.tree.event_generate("<ButtonRelease-1>", x=x, y=y + distance)
    app.window.update()


def click_heading(app, column):
    app.tree.tk.call(*app.tree.tk.splitlist(app.tree.heading(column, "command")))
    app.window.update()


def names_below(app, row):
    return [app.rows[child].name for child in app.tree.get_children(row)]


def headings(app):
    return [app.tree.heading(column, "text") for column in ("name", "bpm", "key", "folder", "date")]


@pytest.fixture
def versions(app, stick):
    add_beat(stick, "Gameboy 160bpm bmin_2", 5, "Gameboy 160bpm bmin")
    add_beat(stick, "Gameboy 160bpm bmin_3", -1, "Gameboy 160bpm bmin")
    rescan(app)
    return app.tree.get_children()[0]


def test_starts_with_every_beat_newest_first(app):
    assert rows(app) == ["Gameboy 160bpm bmin", "was geht 140bpm gmin", "was los 140bpm gmin"]
    assert app.tree.set(app.tree.get_children()[0], "date") == "2026-12-28"
    assert app.status.get() == "3 beats"
    assert app.scan_status.get() == "3 beats loaded"


def test_details_with_their_own_column_are_not_repeated_in_the_row(app):
    find(app, "160bpm")
    row, = app.tree.get_children()
    assert [app.tree.set(row, column) for column in ("name", "bpm", "key", "folder")] == ["Gameboy", "160", "bmin", "Beats"]
    press(app, "<Home>")
    assert app.player_title.get() == "Gameboy 160bpm bmin"


def test_versions_share_one_row_led_by_the_newest(app, versions):
    assert rows(app) == ["Gameboy 160bpm bmin_3", "was geht 140bpm gmin", "was los 140bpm gmin"]
    assert names_below(app, versions) == ["Gameboy 160bpm bmin", "Gameboy 160bpm bmin_2"]
    assert app.tree.set(versions, "versions") == "+2"
    assert app.status.get() == "3 beats · 5 files"
    find(app, "gameboy")
    assert app.status.get() == "1 match · 3 files"


def test_click_on_the_version_count_opens_and_closes_the_group(app, versions):
    click(app, versions, "versions")
    assert app.tree.item(versions, "open")
    click(app, versions, "versions")
    assert not app.tree.item(versions, "open")
    assert app.selected_beat() is None


def test_closing_a_group_selects_its_newest_version_instead_of_a_hidden_one(app, versions):
    click(app, versions, "versions")
    click(app, app.tree.get_children(versions)[1], "name")
    assert app.selected_beat().name == "Gameboy 160bpm bmin_2"
    click(app, versions, "versions")
    assert app.selected_beat().name == "Gameboy 160bpm bmin_3"


def test_explorer_does_not_open_the_group(app, versions, opened):
    press(app, "<Home>")
    press(app, "<Return>")
    click(app, versions, "name")
    click(app, versions, "name")
    assert opened == ["Gameboy 160bpm bmin_3"] * 2
    assert not app.tree.item(versions, "open")


def test_arrow_keys_reach_the_versions(app, versions):
    press(app, "<Home>")
    press(app, "<Right>")
    press(app, "<Down>")
    press(app, "<space>")
    assert app.preview.played == ["Gameboy 160bpm bmin"]


def test_open_group_stays_open_after_sorting(app, versions):
    press(app, "<Home>")
    press(app, "<Right>")
    click_heading(app, "name")
    row = app.tree.get_children()[0]
    assert app.rows[row].name == "Gameboy 160bpm bmin_3" and app.tree.item(row, "open")


def test_click_on_a_heading_sorts_and_a_second_click_reverses(app):
    assert headings(app) == ["NAME", "BPM", "KEY", "FOLDER", "DATE ▼"]
    click_heading(app, "bpm")
    assert rows(app)[-1] == "Gameboy 160bpm bmin"
    assert headings(app)[1] == "BPM ▲"
    click_heading(app, "bpm")
    assert rows(app)[0] == "Gameboy 160bpm bmin"
    find(app, "was")
    assert headings(app) == ["NAME", "BPM ▼", "KEY", "FOLDER", "DATE"]


def test_two_quick_clicks_on_a_heading_reverse_the_order(app, opened):
    app.window.update()
    x, y, width, _ = app.tree.bbox(app.tree.get_children()[0], "bpm")
    for _ in range(2):
        click_at(app, x + width // 2, y // 2)
    assert headings(app)[1] == "BPM ▼"
    assert opened == []


@pytest.mark.parametrize("times", [2, 3, 4, 5])
def test_quick_clicks_on_a_name_open_explorer_once(app, opened, times):
    for _ in range(times):
        click(app, app.tree.get_children()[0], "name")
    assert opened == ["Gameboy 160bpm bmin"]


def test_quick_clicks_on_a_star_count_one_by_one(app, opened):
    for _ in range(3):
        click(app, app.tree.get_children()[1], "star")
    assert stars(app) == ["☆", "★", "☆"]
    assert opened == []


def test_quick_clicks_on_the_version_count_count_one_by_one(app, versions, opened):
    for _ in range(3):
        click(app, versions, "versions")
    assert app.tree.item(versions, "open")
    assert opened == []


def test_three_quick_clicks_on_a_heading_sort_three_times(app, opened):
    app.window.update()
    x, y, width, _ = app.tree.bbox(app.tree.get_children()[0], "bpm")
    for _ in range(3):
        click_at(app, x + width // 2, y // 2)
    assert headings(app)[1] == "BPM ▲"
    assert opened == []


def test_typing_filters_the_list(app):
    find(app, "was")
    assert rows(app) == ["was geht 140bpm gmin", "was los 140bpm gmin"]
    assert app.status.get() == "2 matches"
    find(app, "was", key="bmin")
    assert rows(app) == []
    assert app.status.get() == "No beat found."


def test_invalid_bpm_shows_hint(app, errors):
    find(app, bpm="130-")
    assert app.status.get() == "Enter the BPM as a number, such as 140."
    assert errors == []


def test_bpm_range_lists_only_beats_in_between(app):
    app.bpm_to.set("150")
    find(app, bpm="130")
    assert rows(app) == ["was geht 140bpm gmin", "was los 140bpm gmin"]
    app.bpm_to.set("160")
    settle(app)
    assert len(rows(app)) == 3
    app.bpm_to.set("")
    settle(app)
    assert rows(app) == []


def test_clear_empties_all_fields(app):
    app.bpm_to.set("150")
    find(app, "was", "140", "gmin")
    app.clear()
    settle(app)
    assert (app.name.get(), app.bpm.get(), app.bpm_to.get(), app.key.get(), len(rows(app))) == ("", "", "", "", 3)


def test_space_toggles_and_arrows_switch_the_preview(app):
    find(app, "was")
    app.tree.selection_set(app.tree.get_children()[0])
    app.tree.focus(app.tree.get_children()[0])
    press(app, "<Down>")
    assert app.preview.played == []
    press(app, "<space>")
    press(app, "<Up>")
    assert app.preview.played == ["was los 140bpm gmin", "was geht 140bpm gmin"]
    press(app, "<space>")
    assert app.preview.is_playing is False


def press_focused(app, key):
    """Sends the key to whatever has the focus, like a real keyboard."""
    app.window.tk.call("event", "generate", app.window.tk.call("focus"), key)
    app.window.update()


def click_widget(app, widget):
    widget.event_generate("<ButtonPress-1>", x=5, y=5)
    widget.event_generate("<ButtonRelease-1>", x=5, y=5)
    app.window.update()


def test_arrows_move_through_the_list_after_clicking_play(app):
    press(app, "<Home>")
    click_widget(app, app.play_button)
    press_focused(app, "<Down>")
    press_focused(app, "<Down>")
    press_focused(app, "<Up>")
    assert app.preview.played == [
        "Gameboy 160bpm bmin", "was geht 140bpm gmin", "was los 140bpm gmin", "was geht 140bpm gmin"]


def test_arrows_move_through_the_list_from_other_buttons_and_fields(app):
    press(app, "<Home>")
    for widget in (app.rescan_button, app.name_entry):
        app.tree.selection_set(app.tree.get_children()[0])
        app.tree.focus(app.tree.get_children()[0])
        widget.focus_force()
        app.window.update()
        press_focused(app, "<Down>")
        assert app.selected_beat().name == "was geht 140bpm gmin"


def test_first_arrow_without_a_selection_selects_the_first_beat(app):
    app.name_entry.focus_force()
    app.window.update()
    press_focused(app, "<Down>")
    assert app.selected_beat().name == "Gameboy 160bpm bmin"


def test_arrows_move_through_the_list_after_choosing_from_a_dropdown(app):
    press(app, "<Home>")
    app.tag_filter.focus_force()
    app.window.update()
    app.tag_filter.event_generate("<<ComboboxSelected>>")
    app.window.update()
    press_focused(app, "<Down>")
    assert app.selected_beat().name == "was geht 140bpm gmin"


def test_arrow_in_a_dropdown_does_not_move_through_the_list(app):
    press(app, "<Home>")
    app.tag_filter.focus_force()
    app.window.update()
    press_focused(app, "<Down>")
    app.window.tk.call("ttk::combobox::Unpost", app.tag_filter)
    assert app.selected_beat().name == "Gameboy 160bpm bmin"


def test_enter_opens_explorer_and_stops_preview(app, opened):
    find(app, "gameboy")
    press(app, "<space>")
    press(app, "<Return>")
    assert opened == ["Gameboy 160bpm bmin"]
    assert app.preview.is_playing is False


@pytest.mark.parametrize("key", ["<Control-c>", "<Control-C>"])  # upper case is what Caps Lock sends
def test_ctrl_c_copies_the_selected_beat_and_the_preview_goes_on(app, copied, key):
    press(app, "<Home>")
    press(app, "<space>")
    press(app, key)
    assert copied == ["Gameboy 160bpm bmin"]
    assert app.preview.is_playing


def test_ctrl_c_copies_the_selected_version(app, versions, copied):
    press(app, "<Home>")
    press(app, "<Control-c>")
    press(app, "<Right>")
    press(app, "<Down>")
    press(app, "<Control-c>")
    assert copied == ["Gameboy 160bpm bmin_3", "Gameboy 160bpm bmin"]


def test_ctrl_c_works_after_clicking_a_button(app, copied):
    press(app, "<Home>")
    click_widget(app, app.play_button)
    press_focused(app, "<Control-c>")
    assert copied == ["Gameboy 160bpm bmin"]


def test_ctrl_c_copies_the_playing_beat_when_a_search_hides_it(app, copied):
    find(app, "gameboy")
    press(app, "<space>")
    find(app, "nothing like this")
    press(app, "<Control-c>")
    assert copied == ["Gameboy 160bpm bmin"]


def test_ctrl_c_in_a_search_field_copies_no_beat(app, copied):
    press(app, "<Home>")
    focus(app, app.name_entry)
    press_focused(app, "<Control-c>")
    assert copied == []


def test_ctrl_c_without_a_beat_does_nothing(app, copied, errors):
    find(app, "nothing like this")
    press(app, "<Control-c>")
    assert copied == errors == []


def test_ctrl_c_on_a_missing_file_shows_an_error(app, stick, copied, errors):
    press(app, "<Home>")
    (stick / "Beats" / "Gameboy 160bpm bmin" / "Gameboy 160bpm bmin.mp3").unlink()
    press(app, "<Control-c>")
    assert copied == []
    assert len(errors) == 1 and errors[0].startswith("The file is no longer there:")


def test_blocked_clipboard_shows_an_error(app, monkeypatch, errors):
    def blocked(files, window):
        raise OSError(0, "Access denied")

    monkeypatch.setattr(app_module, "copy_files", blocked)
    press(app, "<Home>")
    press(app, "<Control-c>")
    assert errors == ["The beat could not be copied:\nAccess denied"]


def test_dragging_a_beat_drags_its_file_once(app, dragged):
    drag(app, app.tree.get_children()[1], "name")
    assert dragged == ["was geht 140bpm gmin"]
    assert app.selected_beat().name == "was geht 140bpm gmin"


def test_dragging_does_not_stop_the_preview(app, dragged):
    press(app, "<Home>")
    press(app, "<space>")
    drag(app, app.tree.get_children()[0], "name")
    assert dragged == ["Gameboy 160bpm bmin"]
    assert app.preview.is_playing


def test_dragging_a_version_drags_that_version(app, versions, dragged):
    press(app, "<Home>")
    press(app, "<Right>")
    drag(app, app.tree.get_children(versions)[0], "name")
    assert dragged == ["Gameboy 160bpm bmin"]


def test_a_shaky_click_drags_nothing(app, dragged):
    drag(app, app.tree.get_children()[0], "name", distance=2)
    assert dragged == []


def test_moving_the_mouse_after_a_click_drags_nothing(app, dragged):
    click(app, app.tree.get_children()[0], "name")
    app.tree.event_generate("<B1-Motion>", x=5, y=200)
    app.window.update()
    assert dragged == []


def test_dragging_from_the_star_or_the_version_count_only_clicks(app, versions, dragged):
    drag(app, versions, "star")
    drag(app, versions, "versions")
    assert dragged == []
    assert stars(app)[0] == "★" and app.tree.item(versions, "open")


def test_dragging_a_heading_drags_no_beat(app, dragged):
    app.window.update()
    x, y, _, _ = app.tree.bbox(app.tree.get_children()[0], "name")
    app.tree.event_generate("<ButtonPress-1>", x=x + 30, y=y // 2)
    app.tree.event_generate("<B1-Motion>", x=x + 30, y=y + 100)
    app.tree.event_generate("<ButtonRelease-1>", x=x + 30, y=y + 100)
    assert dragged == []


def test_dragging_a_missing_file_shows_an_error(app, stick, dragged, errors):
    (stick / "Beats" / "Gameboy 160bpm bmin" / "Gameboy 160bpm bmin.mp3").unlink()
    drag(app, app.tree.get_children()[0], "name")
    assert dragged == []
    assert len(errors) == 1 and errors[0].startswith("The file is no longer there:")


def test_failed_drag_shows_an_error(app, monkeypatch, errors):
    def failing(files, window):
        raise OSError(0, "Access denied")

    monkeypatch.setattr(app_module, "drag_files", failing)
    drag(app, app.tree.get_children()[0], "name")
    assert errors == ["The beat could not be dragged:\nAccess denied"]


def test_narrowing_the_search_keeps_the_playing_beat_selected(app):
    find(app, "was")
    app.tree.selection_set(app.tree.get_children()[1])
    app.window.update()
    app.play()
    find(app, "was", "140")
    assert app.selected_beat().name == "was los 140bpm gmin"
    assert app.preview.played == ["was los 140bpm gmin"]


def test_preview_error_is_shown(app, errors):
    find(app, "gameboy")
    app.preview.error = PreviewError("No audio device found.")
    press(app, "<space>")
    assert errors == ["No audio device found."]
    assert app.window.winfo_exists()


def test_rescan_reads_config_again(app, stick):
    (stick / "config.json").write_text('{"search_folders": ["Beats", "Collabs"], "exclude_folders": ["Gameboy*"]}', encoding="utf-8")
    app.rescan()
    wait(app, lambda: not app.scanning)
    assert app.scan_status.get() == "2 beats loaded · Not found: Collabs"


def deny(monkeypatch, *folders):
    scandir = os.scandir

    def list_folder(path):
        if os.fspath(path) in map(str, folders):
            raise PermissionError(13, "Access is denied", path)
        return scandir(path)

    monkeypatch.setattr(os, "scandir", list_folder)


@pytest.fixture
def warnings(monkeypatch):
    shown = []
    monkeypatch.setattr(app_module.messagebox, "showwarning", lambda title, text, **_: shown.append(text))
    return shown


def test_unreadable_folders_are_counted_and_can_be_shown(app, stick, monkeypatch, warnings):
    assert app.unreadable_button.winfo_manager() == ""
    with monkeypatch.context() as patch:
        deny(patch, stick / "Beats/was los 140bpm gmin")
        rescan(app)
    assert app.scan_status.get() == "2 beats loaded · 1 folder could not be read"
    assert len(rows(app)) == 2
    app.unreadable_button.invoke()
    assert str(stick / "Beats/was los 140bpm gmin") in warnings[0]
    rescan(app)
    assert app.scan_status.get() == "3 beats loaded"
    assert app.unreadable_button.winfo_manager() == ""


def test_long_list_of_unreadable_folders_is_shortened(app, stick, monkeypatch, warnings):
    folders = [stick / f"Beats/locked {number:02}" for number in range(app_module.MOST_FOLDERS_SHOWN + 2)]
    for folder in folders:
        folder.mkdir()
    deny(monkeypatch, *folders)
    rescan(app)
    app.unreadable_button.invoke()
    assert warnings[0].count("locked") == app_module.MOST_FOLDERS_SHOWN
    assert warnings[0].endswith("and 2 more")


def test_no_beats_because_of_an_unreadable_folder_does_not_blame_the_choice(app, stick, monkeypatch):
    deny(monkeypatch, stick / "Beats")
    rescan(app)
    assert "1 folder could not be read" in app.status.get()
    assert "right folder" not in app.status.get()


def test_broken_config_on_rescan_keeps_beats_and_window(app, stick, errors):
    (stick / "config.json").write_text("{", encoding="utf-8")
    app.rescan()
    wait(app, lambda: not app.scanning)
    assert "line 1" in errors[0]
    find(app, "gameboy")
    assert rows(app) == ["Gameboy 160bpm bmin"]


def scan_buttons_work(app):
    return not any(button.instate(["disabled"]) for button in (app.rescan_button, app.folder_setting, app.choose_button))


def test_search_folder_outside_the_beat_folder_is_explained_and_can_be_corrected(app, stick, errors, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside").as_posix()
    config = stick / "config.json"
    config.write_text(json.dumps({"search_folders": ["Beats", outside]}), encoding="utf-8")
    rescan(app)
    assert len(errors) == 1
    assert f'"{outside}" in search_folders is not inside the beat folder.' in errors[0]
    assert app.scan_status.get() == "3 beats loaded · Scan failed"
    assert len(rows(app)) == 3
    assert scan_buttons_work(app)

    add_beat(stick, "new 150bpm", 0)
    config.write_text('{"search_folders": ["Beats"]}', encoding="utf-8")
    app.rescan_button.invoke()
    wait(app, lambda: not app.scanning)
    assert app.scan_status.get() == "4 beats loaded"
    assert len(errors) == 1


@pytest.mark.parametrize("step", ["find_beats_folder", "scan"])
@pytest.mark.parametrize("error, shown", [
    (RuntimeError("something broke"), "RuntimeError: something broke"),
    (PermissionError(13, "Access is denied"), "Access is denied"),
    (OSError("no error number"), "no error number"),
])
def test_unexpected_error_during_the_scan_keeps_beats_and_buttons(start, stick, errors, monkeypatch, step, error, shown):
    app = start({"beats_folder": stick.as_posix()})

    def fail(*_):
        raise error

    with monkeypatch.context() as patch:
        patch.setattr(app_module, step, fail)
        rescan(app)
    assert errors == [f"The folders could not be searched:\n{shown}"]
    assert app.scan_status.get() == "3 beats loaded · Scan failed"
    assert len(rows(app)) == 3
    assert scan_buttons_work(app)
    app.rescan_button.invoke()
    wait(app, lambda: not app.scanning)
    assert app.scan_status.get() == "3 beats loaded"


def test_vanished_file_is_reported_instead_of_opened(app, stick, errors, opened):
    find(app, "gameboy")
    (stick / "Beats/Gameboy 160bpm bmin/Gameboy 160bpm bmin.mp3").unlink()
    press(app, "<Return>")
    assert opened == [] and len(errors) == 1


def test_close_closes_the_preview(app):
    app.close()
    assert app.preview.closed is True


def marked(app):
    return [app.rows[row].name for row in app.tree.get_children() if app.tree.tag_has("playing", row)]


def test_playing_beat_is_marked_until_it_stops(app):
    find(app, "was")
    press(app, "<Home>")
    press(app, "<space>")
    assert marked(app) == ["was geht 140bpm gmin"]
    press(app, "<Down>")
    assert marked(app) == ["was los 140bpm gmin"]
    press(app, "<space>")
    assert marked(app) == []


def test_mark_disappears_when_the_beat_ends(app):
    find(app, "gameboy")
    press(app, "<space>")
    app.preview.current = None
    wait(app, lambda: marked(app) == [])
    assert app.playing is None


def test_mark_survives_a_new_search(app):
    find(app, "was")
    app.tree.selection_set(app.tree.get_children()[1])
    app.play()
    find(app, "gameboy")
    assert marked(app) == []
    find(app, "was")
    assert marked(app) == ["was los 140bpm gmin"]


def test_play_button_toggles_the_preview(app):
    assert app.play_button.instate(["disabled"])
    find(app, "gameboy")
    press(app, "<Home>")
    app.play_button.invoke()
    assert app.preview.is_playing is True
    app.play_button.invoke()
    assert app.preview.is_playing is False


def test_playing_beat_can_be_stopped_when_it_is_filtered_out(app):
    find(app, "gameboy")
    press(app, "<space>")
    find(app, "was")
    assert app.player_title.get() == "Gameboy 160bpm bmin"
    app.play_button.invoke()
    assert app.preview.is_playing is False
    assert app.player_title.get() == "Gameboy 160bpm bmin"


def test_playing_beat_can_be_shown_in_explorer_when_it_is_filtered_out(app, opened):
    find(app, "gameboy")
    press(app, "<space>")
    find(app, "nothing like this")
    app.folder_button.invoke()
    assert opened == ["Gameboy 160bpm bmin"]
    assert app.preview.is_playing is False


def test_hidden_beat_stays_in_the_player_after_showing_it_in_explorer(app, opened):
    find(app, "gameboy")
    press(app, "<space>")
    find(app, "nothing like this")
    app.folder_button.invoke()
    assert app.player_title.get() == "Gameboy 160bpm bmin"
    app.folder_button.invoke()
    assert opened == ["Gameboy 160bpm bmin"] * 2
    app.play_button.invoke()
    assert app.preview.played == ["Gameboy 160bpm bmin"] * 2


def test_selecting_another_beat_replaces_the_hidden_one_in_the_player(app):
    find(app, "gameboy")
    press(app, "<space>")
    find(app, "was geht")
    app.play_button.invoke()
    app.tree.selection_set(app.tree.get_children()[0])
    app.window.update()
    assert app.player_title.get() == "was geht 140bpm gmin"
    find(app, "nothing like this")
    assert app.player_title.get() == "No beat selected"


def test_player_shows_the_selected_beat(app):
    find(app, "gameboy")
    press(app, "<Home>")
    assert app.player_title.get() == "Gameboy 160bpm bmin"
    assert app.player_details.get() == "160 BPM · bmin"


def test_hint_is_only_shown_without_results(app):
    find(app, "was")
    assert app.hint.winfo_manager() == ""
    find(app, "nothing like this")
    assert app.hint.winfo_manager() == "place"


def mouse(app, event, fraction):
    app.window.update()
    app.progress_bar.event_generate(event, x=round(app.progress_bar.winfo_width() * fraction), y=2)
    app.window.update()


def times(app):
    return app.elapsed.get(), app.total.get()


def test_progress_follows_the_preview(app):
    find(app, "gameboy")
    assert times(app) == ("–:––", "–:––")
    press(app, "<space>")
    app.preview.position = 65
    wait(app, lambda: times(app) == ("1:05", "3:20"))
    assert app.progress_bar._progress == pytest.approx(65 / 200)
    press(app, "<space>")
    assert times(app) == ("–:––", "–:––")
    assert app.progress_bar._progress == 0


def test_click_on_the_progress_bar_jumps(app):
    find(app, "gameboy")
    press(app, "<space>")
    mouse(app, "<ButtonPress-1>", 0.5)
    mouse(app, "<ButtonRelease-1>", 0.5)
    assert app.preview.position == pytest.approx(100, abs=1)
    assert app.preview.is_playing is True


def test_dragging_jumps_only_on_release(app):
    find(app, "gameboy")
    press(app, "<space>")
    mouse(app, "<ButtonPress-1>", 0.1)
    mouse(app, "<B1-Motion>", 0.75)
    wait(app, lambda: app.elapsed.get() in ("2:29", "2:30"))
    assert app.preview.position == 0
    mouse(app, "<B1-Motion>", 1.5)
    mouse(app, "<ButtonRelease-1>", 1.5)
    assert app.preview.position == 200


def test_progress_bar_does_nothing_without_a_playing_beat(app):
    find(app, "gameboy")
    mouse(app, "<ButtonPress-1>", 0.5)
    mouse(app, "<ButtonRelease-1>", 0.5)
    assert app.preview.position == 0
    assert app.progress_bar._progress == 0


def test_switching_beats_while_dragging_cancels_the_jump(app):
    find(app, "was")
    press(app, "<Home>")
    press(app, "<space>")
    mouse(app, "<ButtonPress-1>", 0.5)
    press(app, "<Down>")
    mouse(app, "<ButtonRelease-1>", 0.5)
    assert app.preview.position == 0


def test_unknown_length_is_not_seekable(app):
    find(app, "gameboy")
    app.preview.length = 0
    press(app, "<space>")
    mouse(app, "<ButtonPress-1>", 0.5)
    mouse(app, "<ButtonRelease-1>", 0.5)
    assert app.preview.position == 0
    assert app.progress_bar._progress == 0


@pytest.fixture
def autoplay(app):
    app.autoplay_switch.invoke()
    return app


def play_row(app, row):
    app.tree.selection_set(row)
    app.window.update()
    app.play()


def end_beat(app):
    """The beat ends by itself, and the app has the time to notice it."""
    app.preview.current = None
    let_time_pass(app)


def let_time_pass(app):
    end = time.monotonic() + 3 * app_module.PREVIEW_POLL_MS / 1000
    wait(app, lambda: time.monotonic() > end)


def test_autoplay_plays_the_next_beat_when_one_ends(autoplay):
    play_row(autoplay, autoplay.tree.get_children()[0])
    end_beat(autoplay)
    assert autoplay.preview.played == ["Gameboy 160bpm bmin", "was geht 140bpm gmin"]
    assert autoplay.selected_beat().name == "was geht 140bpm gmin"
    assert marked(autoplay) == ["was geht 140bpm gmin"]
    assert autoplay.player_title.get() == "was geht 140bpm gmin"


def test_autoplay_stops_after_the_last_beat(autoplay):
    play_row(autoplay, autoplay.tree.get_children()[-1])
    end_beat(autoplay)
    assert autoplay.preview.played == ["was los 140bpm gmin"]
    assert autoplay.playing is None
    assert autoplay.selected_beat().name == "was los 140bpm gmin"


def test_without_autoplay_the_preview_stops_when_a_beat_ends(app):
    assert app.autoplay.get() is False
    play_row(app, app.tree.get_children()[0])
    end_beat(app)
    assert app.preview.played == ["Gameboy 160bpm bmin"]
    assert app.playing is None
    assert app.selected_beat().name == "Gameboy 160bpm bmin"


@pytest.mark.parametrize("stop", [
    lambda app: press(app, "<space>"),
    lambda app: app.play_button.invoke(),
    lambda app: press(app, "<Return>"),
    lambda app: app.folder_button.invoke(),
], ids=["space", "button", "enter", "explorer"])
def test_autoplay_does_not_continue_after_stopping_by_hand(autoplay, stop):
    play_row(autoplay, autoplay.tree.get_children()[0])
    stop(autoplay)
    let_time_pass(autoplay)
    assert autoplay.preview.played == ["Gameboy 160bpm bmin"]
    assert autoplay.playing is None


@pytest.mark.parametrize("switched_on", [False, True])
def test_stopping_in_the_moment_a_beat_ends_starts_nothing(app, switched_on):
    app.autoplay.set(switched_on)
    play_row(app, app.tree.get_children()[0])
    app.preview.current = None
    app.toggle()
    let_time_pass(app)
    assert app.preview.played == ["Gameboy 160bpm bmin"]
    assert app.playing is None


def test_autoplay_follows_the_search_and_the_order(autoplay):
    find(autoplay, "was")
    click_heading(autoplay, "name")
    click_heading(autoplay, "name")
    assert rows(autoplay) == ["was los 140bpm gmin", "was geht 140bpm gmin"]
    play_row(autoplay, autoplay.tree.get_children()[0])
    end_beat(autoplay)
    end_beat(autoplay)
    assert autoplay.preview.played == ["was los 140bpm gmin", "was geht 140bpm gmin"]
    assert autoplay.playing is None


def test_autoplay_skips_the_versions_of_a_closed_group(autoplay, versions):
    autoplay.tree.item(versions, open=False)  # with the keyboard focus a beat was selected, and the scan opened its group
    play_row(autoplay, versions)
    end_beat(autoplay)
    assert autoplay.preview.played == ["Gameboy 160bpm bmin_3", "was geht 140bpm gmin"]


def test_autoplay_plays_the_versions_of_an_open_group(autoplay, versions):
    autoplay.tree.item(versions, open=True)
    play_row(autoplay, versions)
    for _ in range(3):
        end_beat(autoplay)
    assert autoplay.preview.played == [
        "Gameboy 160bpm bmin_3", "Gameboy 160bpm bmin", "Gameboy 160bpm bmin_2", "was geht 140bpm gmin"]


def test_autoplay_leaves_a_group_that_was_closed_by_a_search(autoplay, versions):
    autoplay.tree.item(versions, open=True)
    play_row(autoplay, autoplay.tree.get_children(versions)[0])
    find(autoplay, "was")
    find(autoplay)
    end_beat(autoplay)
    assert autoplay.preview.played == ["Gameboy 160bpm bmin", "was geht 140bpm gmin"]


def test_autoplay_stops_when_a_search_has_hidden_the_beat(autoplay):
    find(autoplay, "gameboy")
    press(autoplay, "<space>")
    find(autoplay, "was")
    end_beat(autoplay)
    assert autoplay.preview.played == ["Gameboy 160bpm bmin"]
    assert autoplay.playing is None


def test_autoplay_skips_files_that_cannot_be_played(autoplay, errors):
    autoplay.preview.unplayable = {"was geht 140bpm gmin"}
    play_row(autoplay, autoplay.tree.get_children()[0])
    end_beat(autoplay)
    assert autoplay.preview.played == ["Gameboy 160bpm bmin", "was los 140bpm gmin"]
    assert autoplay.selected_beat().name == "was los 140bpm gmin"
    assert errors == []


def test_autoplay_stops_quietly_when_nothing_else_can_be_played(autoplay, errors):
    autoplay.preview.unplayable = {"was geht 140bpm gmin", "was los 140bpm gmin"}
    play_row(autoplay, autoplay.tree.get_children()[0])
    end_beat(autoplay)
    assert autoplay.playing is None
    assert autoplay.selected_beat().name == "Gameboy 160bpm bmin"
    assert errors == []


def test_space_stops_the_beat_after_clicking_the_autoplay_switch(app):
    play_row(app, app.tree.get_children()[0])
    focus(app, app.autoplay_switch)
    click_widget(app, app.autoplay_switch)
    assert app.autoplay.get() is True
    press_focused(app, "<space>")
    assert app.preview.is_playing is False
    assert app.autoplay.get() is True


@pytest.fixture
def loop(app):
    app.loop_switch.invoke()
    return app


def right_drag(app, start, end):
    mouse(app, "<ButtonPress-3>", start)
    mouse(app, "<B3-Motion>", (start + end) / 2)
    mouse(app, "<B3-Motion>", end)
    mouse(app, "<ButtonRelease-3>", end)


@pytest.fixture
def hook(app):
    """A section of the first beat repeats, from 50 to 99.5 seconds: 33 bars with 160 BPM."""
    play_row(app, app.tree.get_children()[0])
    right_drag(app, 0.25, 0.5)
    return app


def test_loop_is_off_at_the_start(app):
    assert app.loop.get() is False


@pytest.mark.parametrize("with_autoplay", [False, True])
def test_loop_plays_the_same_beat_again(loop, with_autoplay):
    loop.autoplay.set(with_autoplay)
    play_row(loop, loop.tree.get_children()[0])
    end_beat(loop)
    end_beat(loop)
    assert loop.preview.played == [GAMEBOY] * 3
    assert loop.playing.name == GAMEBOY and marked(loop) == [GAMEBOY]


def test_loop_keeps_the_window_responsive_near_the_end(loop):
    play_row(loop, loop.tree.get_children()[0])
    loop.preview.position = 199.9
    let_time_pass(loop)
    end_beat(loop)
    assert loop.preview.played == [GAMEBOY] * 2


def test_loop_goes_on_when_a_search_has_hidden_the_beat(loop):
    play_row(loop, loop.tree.get_children()[0])
    find(loop, "was")
    end_beat(loop)
    assert loop.preview.played == [GAMEBOY] * 2


def test_loop_repeats_the_playing_beat_and_not_the_selected_one(loop):
    first, _, third = loop.tree.get_children()
    play_row(loop, first)
    ctrl_click(loop, third)
    ctrl_click(loop, first)
    assert selected(loop) == [LOS]
    end_beat(loop)
    assert loop.preview.played == [GAMEBOY] * 2
    assert selected(loop) == [LOS]


def test_loop_switched_off_lets_the_beat_end(loop):
    play_row(loop, loop.tree.get_children()[0])
    loop.loop_switch.invoke()
    end_beat(loop)
    assert loop.preview.played == [GAMEBOY]
    assert loop.playing is None


def test_loop_stops_quietly_when_the_beat_is_gone(loop, errors):
    play_row(loop, loop.tree.get_children()[0])
    loop.preview.unplayable = {GAMEBOY}
    end_beat(loop)
    assert loop.playing is None
    assert errors == []


def test_loop_does_not_continue_after_stopping_by_hand(loop):
    play_row(loop, loop.tree.get_children()[0])
    loop.toggle()
    let_time_pass(loop)
    assert loop.preview.played == [GAMEBOY]
    assert loop.playing is None


def test_space_stops_the_beat_after_clicking_the_loop_switch(app):
    play_row(app, app.tree.get_children()[0])
    focus(app, app.loop_switch)
    click_widget(app, app.loop_switch)
    assert app.loop.get() is True
    press_focused(app, "<space>")
    assert app.preview.is_playing is False
    assert app.loop.get() is True


def section_shown(app):
    """From where to where the section covers the waveform, None if there is none."""
    app.window.update()
    if app.progress_bar.itemcget("section", "state") == "hidden":
        return None
    left, _, right, _ = app.progress_bar.coords("section")
    return left / app.progress_bar.winfo_width(), right / app.progress_bar.winfo_width()


def test_right_drag_repeats_whole_bars(hook):
    assert hook.preview.section == pytest.approx((50, 99.5), abs=0.5)
    start, end = hook.preview.section
    assert end - start == pytest.approx(33 * 1.5)
    assert hook.loop.get() is True
    assert section_shown(hook) == pytest.approx((0.25, 0.4975), abs=0.01)


def test_right_drag_to_the_left_marks_the_same(app):
    play_row(app, app.tree.get_children()[0])
    right_drag(app, 0.5, 0.25)
    assert app.preview.section == pytest.approx((50, 99.5), abs=0.5)


def test_beat_is_prepared_once_while_a_section_is_marked(app):
    play_row(app, app.tree.get_children()[0])
    mouse(app, "<ButtonPress-3>", 0.25)
    assert app.preview.prepared == []
    for place in (0.3, 0.4, 0.5):
        mouse(app, "<B3-Motion>", place)
        assert app.preview.prepared == [GAMEBOY]
    mouse(app, "<ButtonRelease-3>", 0.5)
    assert app.preview.prepared == [GAMEBOY]


def test_right_click_prepares_nothing(app):
    play_row(app, app.tree.get_children()[0])
    mouse(app, "<ButtonPress-3>", 0.3)
    mouse(app, "<B3-Motion>", 0.3)
    mouse(app, "<ButtonRelease-3>", 0.3)
    assert app.preview.prepared == []


def test_section_is_shown_while_it_is_marked(app):
    play_row(app, app.tree.get_children()[0])
    mouse(app, "<ButtonPress-3>", 0.25)
    assert section_shown(app) is None
    mouse(app, "<B3-Motion>", 0.5)
    assert section_shown(app) == pytest.approx((0.25, 0.4975), abs=0.01)
    let_time_pass(app)
    assert section_shown(app) is not None
    assert app.preview.section is None


def test_right_click_returns_to_the_whole_beat(hook):
    mouse(hook, "<ButtonPress-3>", 0.3)
    mouse(hook, "<ButtonRelease-3>", 0.3)
    assert hook.preview.section is None
    assert section_shown(hook) is None
    assert hook.loop.get() is True and hook.preview.is_playing


@pytest.mark.parametrize("fraction, stays", [(0.3, True), (0.1, False), (0.8, False)])
def test_left_click_leaves_the_section_only_outside_of_it(hook, fraction, stays):
    mouse(hook, "<ButtonPress-1>", fraction)
    mouse(hook, "<ButtonRelease-1>", fraction)
    assert hook.preview.position == pytest.approx(200 * fraction, abs=1)
    assert (hook.preview.section is not None) is stays
    assert (section_shown(hook) is not None) is stays
    assert hook.loop.get() is True


def test_switching_loop_off_leaves_the_section(hook):
    hook.loop_switch.invoke()
    assert hook.preview.section is None
    assert section_shown(hook) is None
    assert hook.preview.is_playing and hook.preview.played == [GAMEBOY]


def test_another_beat_starts_without_the_section(hook):
    hook.tree.selection_set(hook.tree.get_children()[1])
    hook.window.update()
    assert hook.preview.played == [GAMEBOY, GEHT]
    assert section_shown(hook) is None
    assert hook.loop.get() is True


def test_stopping_hides_the_section(hook):
    hook.toggle()
    assert section_shown(hook) is None


@pytest.fixture
def seen(app):
    """The first beat is selected and its waveform is shown, but nothing plays."""
    app.preview.waveforms = {
        GAMEBOY: Waveform([0.5, 1.0], 200), GEHT: Waveform([1.0, 0.5], 100)}
    app.tree.selection_set(app.tree.get_children()[0])
    wait(app, lambda: app.waveform)
    return app


def bar_heights(app):
    app.window.update()
    boxes = [app.progress_bar.coords(bar) for bar in app.progress_bar.bars]
    return [bottom - top for _, top, _, bottom in boxes]


def test_waveform_of_the_selected_beat_is_shown(seen):
    heights = bar_heights(seen)
    assert len(heights) > 50
    assert heights[0] == pytest.approx(heights[-1] / 2, abs=2)
    assert times(seen) == ("0:00", "3:20")
    assert seen.preview.played == [] and seen.playing is None


def test_waveform_changes_with_the_beat(seen):
    seen.tree.selection_set(seen.tree.get_children()[1])
    wait(seen, lambda: seen.waveform and seen.waveform.duration == 100)
    heights = bar_heights(seen)
    assert heights[-1] == pytest.approx(heights[0] / 2, abs=2)


def test_waveform_of_the_playing_beat_stays_while_others_are_selected(seen):
    first, second, third = seen.tree.get_children()
    play_row(seen, first)
    ctrl_click(seen, second)
    ctrl_click(seen, third)
    let_time_pass(seen)
    assert seen.waveform.duration == 200
    assert seen.preview.asked == [GAMEBOY]


def test_only_the_last_beat_is_loaded_while_moving_through_the_list(app):
    for row in app.tree.get_children():
        app.tree.selection_set(row)
        app.window.update()
    wait(app, lambda: app.preview.asked)
    let_time_pass(app)
    assert app.preview.asked == [LOS]


def test_late_waveform_of_another_beat_is_not_shown(seen):
    first, second, _ = seen.tree.get_children()
    ready = threading.Event()
    load = seen.preview.waveform

    def slow(path, wanted):
        waveform = load(path, wanted)
        if path.stem == GEHT:
            ready.wait(3)
        return waveform

    seen.preview.waveform = slow
    seen.tree.selection_set(second)
    wait(seen, lambda: GEHT in seen.preview.asked)
    seen.tree.selection_set(first)
    wait(seen, lambda: seen.waveform)
    ready.set()
    let_time_pass(seen)
    assert seen.waveform.duration == 200


def test_known_waveform_is_shown_at_once(seen):
    first, second, _ = seen.tree.get_children()
    seen.tree.selection_set(second)
    wait(seen, lambda: seen.waveform and seen.waveform.duration == 100)
    seen.tree.selection_set(first)
    seen.window.update()
    assert seen.waveform and seen.waveform.duration == 200
    assert max(bar_heights(seen)) > 4
    let_time_pass(seen)
    assert seen.preview.asked == [GAMEBOY, GEHT]


def test_only_so_many_waveforms_are_remembered(seen, monkeypatch):
    monkeypatch.setattr(app_module, "MOST_WAVEFORMS", 1)
    first, second, _ = seen.tree.get_children()
    for row in (second, first):
        seen.tree.selection_set(row)
        seen.window.update()
        wait(seen, lambda: seen.waveform)
    assert seen.preview.asked == [GAMEBOY, GEHT, GAMEBOY]


def test_beat_that_was_exported_again_gets_a_new_waveform(seen, stick):
    seen.preview.waveforms[GAMEBOY] = Waveform([1.0], 180)
    add_beat(stick, GAMEBOY, -1)
    rescan(seen)
    seen.tree.selection_set(seen.tree.get_children()[0])
    wait(seen, lambda: seen.waveform and seen.waveform.duration == 180)
    assert seen.preview.asked == [GAMEBOY, GAMEBOY]


def test_returning_to_a_beat_that_is_still_loading_shows_it_without_loading_it_twice(app):
    app.preview.waveforms = {GAMEBOY: Waveform([0.5, 1.0], 200), GEHT: Waveform([1.0, 0.5], 100)}
    first, second, _ = app.tree.get_children()
    one_at_a_time, ready = threading.Lock(), threading.Event()  # like the real preview
    load = app.preview.waveform

    def slow(path, wanted):
        with one_at_a_time:
            waveform = load(path, wanted)
            ready.wait(3)
            return waveform

    app.preview.waveform = slow
    app.tree.selection_set(first)
    wait(app, lambda: app.preview.asked)
    for row in (second, first):
        app.tree.selection_set(row)
        let_time_pass(app)
    assert app.waveform is None
    ready.set()
    wait(app, lambda: app.waveform)
    let_time_pass(app)
    assert app.waveform.duration == 200
    assert max(bar_heights(app)) > 4
    assert app.preview.asked == [GAMEBOY]


def test_beat_without_a_waveform_is_asked_again(seen):
    first, second, third = seen.tree.get_children()
    for row in (third, first, third):
        seen.tree.selection_set(row)
        let_time_pass(seen)
    assert seen.preview.asked == [GAMEBOY, LOS, LOS]


def test_beat_without_a_waveform_has_flat_bars(app):
    play_row(app, app.tree.get_children()[0])
    let_time_pass(app)
    assert app.waveform is None
    assert max(bar_heights(app)) <= 4


def test_played_part_is_coloured(app):
    play_row(app, app.tree.get_children()[0])
    app.preview.position = 100
    let_time_pass(app)
    colours = [app.progress_bar.itemcget(bar, "fill") for bar in app.progress_bar.bars]
    middle = len(colours) // 2
    assert set(colours[:middle - 1]) == {ACCENT}
    assert ACCENT not in colours[middle + 1:]


def test_section_is_visible_in_the_loudest_part(seen):
    seen.preview.waveforms[GAMEBOY] = Waveform([1.0], 200)
    seen.shown = None
    seen._update_player()
    wait(seen, lambda: seen.waveform)
    right_drag(seen, 0.25, 0.5)
    bar = seen.progress_bar
    colours = [bar.itemcget(item, "fill") for item in bar.bars]
    inside = colours[len(colours) * 3 // 10:len(colours) * 45 // 100]
    assert set(inside) == {ACCENT_LIGHT}
    assert ACCENT_LIGHT not in colours[len(colours) * 6 // 10:]
    assert max(bar_heights(seen)) < bar.winfo_height() * 0.9
    seen.loop_switch.invoke()
    assert ACCENT_LIGHT not in [bar.itemcget(item, "fill") for item in bar.bars]


def test_section_can_be_marked_before_the_beat_plays(seen):
    right_drag(seen, 0.25, 0.5)
    assert seen.playing.name == GAMEBOY and marked(seen) == [GAMEBOY]
    assert seen.preview.section == pytest.approx((50, 99.5), abs=0.5)
    assert seen.preview.played == []  # never from the start of the beat
    assert seen.loop.get() is True
    assert section_shown(seen) == pytest.approx((0.25, 0.4975), abs=0.01)
    assert seen.waveform.duration == 200


def test_click_plays_a_stopped_beat_from_there(seen):
    mouse(seen, "<ButtonPress-1>", 0.5)
    assert seen.preview.played == []
    mouse(seen, "<ButtonRelease-1>", 0.5)
    assert seen.preview.played == [GAMEBOY]
    assert seen.preview.position == pytest.approx(100, abs=1)
    assert seen.playing.name == GAMEBOY and marked(seen) == [GAMEBOY]
    assert seen.loop.get() is False


def test_dragging_on_a_stopped_beat_shows_the_time_and_plays_on_release(seen):
    mouse(seen, "<ButtonPress-1>", 0.1)
    mouse(seen, "<B1-Motion>", 0.75)
    assert seen.elapsed.get() in ("2:29", "2:30")
    assert seen.preview.played == []
    mouse(seen, "<ButtonRelease-1>", 0.75)
    assert seen.preview.position == pytest.approx(150, abs=1)


def test_choosing_another_beat_while_dragging_starts_nothing(seen):
    mouse(seen, "<ButtonPress-1>", 0.5)
    seen.tree.selection_set(seen.tree.get_children()[1])
    seen.window.update()
    mouse(seen, "<ButtonRelease-1>", 0.5)
    assert seen.preview.played == [] and seen.playing is None


def test_click_on_a_stopped_beat_that_cannot_be_played_explains_it(seen, errors):
    seen.preview.unplayable = {GAMEBOY}
    mouse(seen, "<ButtonPress-1>", 0.5)
    mouse(seen, "<ButtonRelease-1>", 0.5)
    assert errors == ["This file cannot be played."]
    assert seen.playing is None


def test_right_click_before_the_beat_plays_does_nothing(seen):
    mouse(seen, "<ButtonPress-3>", 0.3)
    mouse(seen, "<ButtonRelease-3>", 0.3)
    assert seen.playing is None and seen.loop.get() is False


def test_choosing_another_beat_while_marking_cancels_the_section(seen):
    mouse(seen, "<ButtonPress-3>", 0.25)
    mouse(seen, "<B3-Motion>", 0.5)
    seen.tree.selection_set(seen.tree.get_children()[1])
    seen.window.update()
    assert section_shown(seen) is None
    mouse(seen, "<ButtonRelease-3>", 0.5)
    assert seen.playing is None and seen.preview.section is None


def test_beat_that_cannot_be_repeated_stays_stopped(seen, errors):
    seen.preview.loop_error = PreviewError("This file cannot be repeated.")
    right_drag(seen, 0.25, 0.5)
    assert errors == ["This file cannot be repeated."]
    assert seen.playing is None and seen.loop.get() is False


def test_right_drag_without_a_waveform_and_a_playing_beat_does_nothing(app):
    app.tree.selection_set(app.tree.get_children()[0])
    right_drag(app, 0.25, 0.5)
    assert app.preview.section is None
    assert section_shown(app) is None
    assert app.loop.get() is False


def test_waveform_adapts_to_the_width_of_the_window(seen):
    before = len(bar_heights(seen))
    seen.window.geometry("{}x{}".format(*seen.window.minsize()))
    seen.window.update()
    assert 50 < len(bar_heights(seen)) < before


def test_switching_beats_while_marking_cancels_the_section(app):
    first, second, _ = app.tree.get_children()
    play_row(app, first)
    mouse(app, "<ButtonPress-3>", 0.25)
    mouse(app, "<B3-Motion>", 0.5)
    app.tree.selection_set(second)
    app.window.update()
    mouse(app, "<ButtonRelease-3>", 0.5)
    assert app.preview.section is None
    assert section_shown(app) is None
    assert app.loop.get() is False


def test_beat_goes_on_if_the_section_cannot_be_repeated(app, errors):
    app.preview.loop_error = PreviewError("This file cannot be repeated.")
    play_row(app, app.tree.get_children()[0])
    right_drag(app, 0.25, 0.5)
    assert errors == ["This file cannot be repeated."]
    assert app.preview.is_playing and app.playing.name == GAMEBOY
    assert app.loop.get() is False
    assert section_shown(app) is None


def test_player_fits_into_the_smallest_window(app):
    app.window.geometry("{}x{}".format(*app.window.minsize()))
    app.window.update()
    player = app.folder_button.master
    assert player.winfo_reqwidth() <= player.winfo_width()
    for button in (app.project_button, app.folder_button):
        assert button.winfo_width() >= button.winfo_reqwidth()
    assert app.title_label.winfo_width() >= app.line * 9  # a name such as "night drive 140bpm" stays readable
    for switch in (app.loop_switch, app.autoplay_switch):
        assert switch.winfo_width() >= switch.winfo_reqwidth()


@pytest.fixture
def start(tk_root, tmp_path, errors, opened):
    """Starts the app like a double-click does, without --root."""
    apps = []

    def start(config=None):
        program = tmp_path / "program"
        program.mkdir(exist_ok=True)
        if config is not None:
            (program / "config.json").write_text(json.dumps(config), encoding="utf-8")
        app = App(tk.Toplevel(tk_root), None, program / "config.json", SilentPreview())
        apps.append(app)
        wait(app, lambda: not app.scanning)
        return app

    yield start
    for app in apps:
        if app.window.winfo_exists():
            app.close()


def pick(monkeypatch, folder):
    monkeypatch.setattr(app_module.filedialog, "askdirectory", lambda **_: str(folder).replace("\\", "/") if folder else "")


def test_first_start_asks_for_the_folder_and_remembers_it(start, stick, monkeypatch):
    app = start()
    assert app.status.get() == app_module.ASK_FOLDER
    assert app.choose_button.winfo_manager() == "pack"
    pick(monkeypatch, stick / "Beats")
    app.choose_button.invoke()
    wait(app, lambda: not app.scanning)
    assert app.scan_status.get() == "3 beats loaded"
    assert app.status.get() == "3 beats"
    assert app.choose_button.winfo_manager() == ""
    app.close()
    assert start().scan_status.get() == "3 beats loaded"


def test_cancelling_the_folder_dialog_changes_nothing(start, monkeypatch):
    app = start()
    before = app.config_path.read_text(encoding="utf-8")
    pick(monkeypatch, None)
    app.choose_button.invoke()
    assert app.scanning is False
    assert app.status.get() == app_module.ASK_FOLDER
    assert app.config_path.read_text(encoding="utf-8") == before


def test_unplugged_stick_is_explained_and_found_by_rescan(start, tmp_path):
    stick = tmp_path / "stick"
    app = start({"beats_folder": stick.as_posix()})
    assert stick.as_posix() in app.status.get() and "Plug in" in app.status.get()
    assert app.choose_button.winfo_manager() == "pack"
    stick.mkdir()
    (stick / "x 90bpm.mp3").touch()
    app.rescan()
    wait(app, lambda: not app.scanning)
    assert app.scan_status.get() == "1 beat loaded"
    assert app.choose_button.winfo_manager() == ""


@pytest.mark.parametrize("next_to_program", [False, True])
def test_stick_that_disappears_during_the_scan_is_explained(start, tmp_path, monkeypatch, next_to_program):
    stick = tmp_path / ("program" if next_to_program else "stick")
    for name in ("a", "b"):
        add_beat(stick, name, 0)
    app = start({"search_folders": ["Beats"], "beats_folder": "" if next_to_program else stick.as_posix()})
    assert app.scan_status.get() == "2 beats loaded"
    scandir = os.scandir

    def list_folder(path):
        if os.fspath(path) == str(stick / "Beats/b"):
            stick.rename(tmp_path / "unplugged")
        return scandir(path)

    monkeypatch.setattr(os, "scandir", list_folder)
    rescan(app)
    assert rows(app) == []
    assert app.scan_status.get() == "0 beats loaded"
    assert f"{stick} was not found" in app.status.get() and "Plug in" in app.status.get()
    assert app.unreadable_button.winfo_manager() == ""


def test_folder_without_beats_offers_to_choose_another_one(start, tmp_path):
    (tmp_path / "empty").mkdir()
    app = start({"beats_folder": (tmp_path / "empty").as_posix()})
    assert "No beats found in" in app.status.get()
    assert app.choose_button.winfo_manager() == "pack"


def test_choosing_a_folder_with_a_broken_config_shows_the_error(app, stick, errors, monkeypatch):
    (stick / "config.json").write_text("{", encoding="utf-8")
    pick(monkeypatch, stick)
    app.choose_folder()
    assert "line 1" in errors[0]
    assert app.scan_status.get() == "3 beats loaded"


def test_filter_for_missing_details(app, stick):
    add_beat(stick, "Euro Million", 0)
    add_beat(stick, "helldiver 175bpm unknown key", 1)
    rescan(app)
    app.incomplete.set(True)
    settle(app)
    assert rows(app) == ["Euro Million", "helldiver 175bpm unknown key"]
    assert app.status.get() == "2 matches"
    app.clear()
    settle(app)
    assert len(rows(app)) == 5


def test_random_beat_comes_from_the_results_and_is_never_the_same_twice(app):
    find(app, "was")
    for _ in range(6):
        app.random_button.invoke()
        app.window.update()
    played = app.preview.played
    assert len(played) == 6 and "Gameboy 160bpm bmin" not in played
    assert all(first != second for first, second in zip(played, played[1:]))


def test_random_beat_with_one_or_no_result(app):
    find(app, "nothing like this")
    app.random_button.invoke()
    assert app.preview.played == []
    find(app, "gameboy")
    app.random_button.invoke()
    app.random_button.invoke()
    assert app.preview.played == ["Gameboy 160bpm bmin"] * 2


def test_r_plays_a_random_beat_even_with_caps_lock(app):
    press(app, "<r>")
    press(app, "<R>")
    assert len(app.preview.played) == 2


def test_r_works_without_a_selection_and_space_stops_it(app):
    for widget in (app.window, app.rescan_button, app.play_button, app.random_button, app.tag_filter):
        app.preview.played.clear()
        app.tree.selection_set()
        widget.focus_force()
        app.window.update()
        assert app.selected_beat() is None
        press_focused(app, "<r>")
        assert app.preview.played == [app.selected_beat().name], widget
        press_focused(app, "<space>")
        assert app.preview.is_playing is False, widget


def test_r_in_a_text_field_is_only_a_letter(app):
    entries = [widget for widget in app.name_entry.master.winfo_children() if widget.winfo_class() == "TEntry"]
    assert len(entries) == 3
    for entry in entries:
        entry.focus_force()
        app.window.update()
        press_focused(app, "<r>")
        assert entry.get() == "r"
    assert app.preview.played == []


def test_r_does_nothing_with_ctrl_or_alt_outside_the_list(app):
    app.rescan_button.focus_force()
    app.window.update()
    for modifier in ("Control", "Alt", "Control-Alt"):
        for key in "rR":
            press_focused(app, f"<{modifier}-{key}>")
            assert app.preview.played == [], (modifier, key)


def stars(app):
    return [app.tree.set(row, "star") for row in app.tree.get_children()]


def test_click_on_a_star_keeps_the_selection_and_the_music(app):
    press(app, "<Home>")
    press(app, "<space>")
    click(app, app.tree.get_children()[1], "star")
    assert stars(app) == ["☆", "★", "☆"]
    assert app.selected_beat().name == "Gameboy 160bpm bmin"
    assert app.preview.played == ["Gameboy 160bpm bmin"]
    click(app, app.tree.get_children()[1], "star")
    assert stars(app) == ["☆", "☆", "☆"]


def test_f_marks_all_versions_and_the_filter_finds_them(app, versions):
    press(app, "<Home>")
    press(app, "<f>")
    assert [app.tree.set(row, "star") for row in app.tree.get_children(versions)] == ["★", "★"]
    app.favourites.set(True)
    settle(app)
    assert app.status.get() == "1 match · 3 files"
    press(app, "<F>")
    assert stars(app) == ["☆"]
    settle(app)
    find(app, "gam")
    assert rows(app) == []
    app.clear()
    settle(app)
    assert len(rows(app)) == 3


def test_f_in_the_name_field_is_only_a_letter(app):
    press(app, "<Home>")
    app.name_entry.focus_force()
    app.window.update()
    app.name_entry.event_generate("<f>")
    settle(app)
    assert app.name.get() == "f"
    assert app.marks.tags() == [] and not app.marks.path.exists()


def test_stars_survive_a_restart(app, tk_root, stick):
    app.toggle_favourite(app.rows[app.tree.get_children()[1]])
    again = App(tk.Toplevel(tk_root), stick, stick / "config.json", SilentPreview())
    wait(again, lambda: not again.scanning)
    assert stars(again) == ["☆", "★", "☆"]
    again.close()


def test_scan_keeps_marks_of_beats_whose_bpm_was_not_recognized_before(app, stick, errors):
    add_beat(stick, "x bpm140 gmin", -1)
    (stick / "marks.json").write_text('{"xbpm140||gmin": {"favourite": true, "tags": ["sad"]}}', encoding="utf-8")
    rescan(app)
    assert rows(app)[0] == "x bpm140 gmin"
    assert stars(app) == ["★", "☆", "☆", "☆"]
    assert app.marks.tags() == ["sad"] and errors == []


def test_scan_keeps_marks_of_beats_whose_key_was_not_recognized_before(app, stick, errors):
    add_beat(stick, "x 140bpm g#moll", -1)
    (stick / "marks.json").write_text('{"x|140|": {"favourite": true, "up_to_date": true}}', encoding="utf-8")
    rescan(app)
    assert rows(app)[0] == "x 140bpm g#moll"
    assert stars(app) == ["★", "☆", "☆", "☆"] and errors == []
    assert '"x|140|g#min"' in (stick / "marks.json").read_text(encoding="utf-8")


def fill(stick, name):
    """Gives the beat content, because empty files all look the same."""
    file = stick / "Beats" / name / f"{name}.mp3"
    modified = file.stat().st_mtime
    file.write_bytes(name.encode())
    os.utime(file, (modified, modified))
    return file


def known_files(app):
    return [file.path.rsplit("/")[-1] for mark in app.marks._marks.values() for file in mark.files]


def test_star_and_tag_follow_a_beat_that_is_renamed_right_after_marking(app, stick, errors):
    file = fill(stick, "was geht 140bpm gmin")
    beat = app.rows[app.tree.get_children()[1]]
    app.marks.set_tag([beat], "sad", True)
    app.toggle_favourite(beat)
    wait(app, lambda: known_files(app) == ["was geht 140bpm gmin.mp3"])
    file.rename(file.with_name("was geht jetzt 141bpm amin.mp3"))
    rescan(app)
    assert rows(app)[1] == "was geht jetzt 141bpm amin" and stars(app) == ["☆", "★", "☆"]
    assert app.tree.set(app.tree.get_children()[1], "tags") == "sad" and errors == []


def test_stick_pulled_out_after_the_check_moves_no_marks(app, stick, monkeypatch):
    file = fill(stick, "was geht 140bpm gmin")
    app.toggle_favourite(app.rows[app.tree.get_children()[1]])
    wait(app, lambda: known_files(app))
    before = app.marks.path.read_bytes()
    file.rename(file.with_name("was geht jetzt 140bpm gmin.mp3"))
    check = app.marks.check

    def check_and_pull_out(beats):
        found = check(beats)
        (stick / "Beats").rename(stick / "pulled out")
        return found

    app.root = stick / "Beats"
    (stick / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setattr(app.marks, "check", check_and_pull_out)
    rescan(app)
    assert rows(app) == [] and app.marks.path.read_bytes() == before


def test_marking_remembers_every_version(app, versions):
    for beat in app.rows.values():
        beat.path.write_bytes(beat.name.encode())
    press(app, "<Home>")
    press(app, "<f>")
    names = ["Gameboy 160bpm bmin.mp3", "Gameboy 160bpm bmin_2.mp3", "Gameboy 160bpm bmin_3.mp3"]
    wait(app, lambda: known_files(app) == names)


def test_scan_remembers_beats_marked_before_files_were_remembered(app, stick):
    fill(stick, "was geht 140bpm gmin")
    (stick / "marks.json").write_text('{"wasgeht|140|gmin": {"favourite": true, "up_to_date": true}}', encoding="utf-8")
    rescan(app)
    wait(app, lambda: known_files(app) == ["was geht 140bpm gmin.mp3"])


def test_unsaved_carry_over_is_reported_and_beats_still_load(app, stick, errors, monkeypatch):
    add_beat(stick, "x bpm140 gmin", -1)
    (stick / "marks.json").write_text('{"xbpm140||gmin": {"favourite": true}}', encoding="utf-8")
    monkeypatch.setattr("core.files.os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("locked")))
    rescan(app)
    assert len(errors) == 1 and "cannot be saved" in errors[0]
    assert stars(app) == ["★", "☆", "☆", "☆"]


def test_broken_marks_are_reported_and_beats_still_load(app, stick, errors):
    (stick / "marks.json").write_text("{", encoding="utf-8")
    rescan(app)
    assert len(errors) == 1 and "marks.json" in errors[0]
    assert len(rows(app)) == 3
    press(app, "<Home>")
    press(app, "<f>")
    assert len(errors) == 2 and stars(app) == ["☆", "☆", "☆"]


def test_new_tag_is_offered_for_other_beats_and_can_be_filtered(app, monkeypatch):
    first, second = (app.rows[row] for row in app.tree.get_children()[:2])
    monkeypatch.setattr(app_module, "ask_tag", lambda _: "for Juli")
    app.tag_menu(first).invoke("end")
    app.tag_menu(second).invoke(0)
    assert [app.tree.set(row, "tags") for row in app.tree.get_children()] == ["for Juli", "for Juli", ""]
    assert app.tag_menu(second).entrycget(0, "label") == "✓ for Juli"
    app.tag.set("for Juli")
    settle(app)
    assert rows(app) == [first.name, second.name]
    app.clear()
    settle(app)
    assert len(rows(app)) == 3


@pytest.mark.parametrize("answer", [None, "  ", "SAD"])
def test_new_tag_never_removes_one(app, monkeypatch, answer):
    beat = app.rows[app.tree.get_children()[0]]
    app.marks.set_tag([beat], "sad", True)
    monkeypatch.setattr(app_module, "ask_tag", lambda _: answer)
    app.tag_menu(beat).invoke("end")
    assert app.marks.get(beat).tags == ("sad",)


@pytest.mark.parametrize("answer", ["All tags", "all tags", " ALL  TAGS "])
def test_name_of_the_filter_entry_is_rejected_as_a_new_tag(app, monkeypatch, errors, answer):
    beat = app.rows[app.tree.get_children()[0]]
    app.marks.set_tag([beat], "sad", True)
    before = app.marks.path.read_bytes()
    monkeypatch.setattr(app_module, "ask_tag", lambda _: answer)
    app.tag_menu(beat).invoke("end")
    assert errors == ['"All tags" is already used by the filter. Please choose another name.']
    assert app.marks.path.read_bytes() == before
    assert app.marks.tags() == ["sad"]


def test_existing_tag_named_like_the_filter_entry_can_be_removed(app, stick, errors):
    app.marks.path.write_text('{"gameboy|160|bmin": {"tags": ["All tags"]}}', encoding="utf-8")
    rescan(app)
    row = app.tree.get_children()[0]
    assert app.tree.set(row, "tags") == "All tags"
    app.tag_menu(app.rows[row]).invoke(0)
    assert app.tree.set(row, "tags") == "" and app.marks.tags() == []
    assert json.loads(app.marks.path.read_text(encoding="utf-8")) == {} and errors == []


def test_removing_the_last_use_of_a_tag_resets_its_filter(app):
    beat = app.rows[app.tree.get_children()[0]]
    app.marks.set_tag([beat], "sad", True)
    app.tag.set("sad")
    settle(app)
    app.tag_menu(beat).invoke(0)
    settle(app)
    assert app.tag.get() == "All tags" and len(rows(app)) == 3


def test_t_and_right_click_open_the_tag_menu(app, monkeypatch):
    shown = []
    monkeypatch.setattr(app, "_popup", lambda beat, x, y: shown.append(beat.name))
    press(app, "<Home>")
    press(app, "<t>")
    press(app, "<T>")
    x, y, _, height = app.tree.bbox(app.tree.get_children()[1], "name")
    app.tree.event_generate("<Button-3>", x=x + 5, y=y + height // 2)
    app.tree.event_generate("<Button-3>", x=x + 5, y=5)
    assert shown == ["Gameboy 160bpm bmin", "Gameboy 160bpm bmin", "was geht 140bpm gmin"]


def test_letter_shortcuts_do_nothing_with_ctrl_or_alt(app, monkeypatch):
    shown = []
    monkeypatch.setattr(app, "_popup", lambda beat, x, y: shown.append(beat.name))
    press(app, "<Home>")
    app.toggle_favourite()
    before = app.marks.path.read_bytes()
    for modifier in ("Control", "Alt", "Control-Alt"):
        for key in "fFtTrR":  # upper case is what Caps Lock sends
            press(app, f"<{modifier}-{key}>")
            assert app.marks.path.read_bytes() == before and stars(app) == ["★", "☆", "☆"], (modifier, key)
            assert shown == [] and app.preview.played == [], (modifier, key)


def test_smallest_window_shows_several_beats(app, stick):
    for number in range(9):
        add_beat(stick, f"night drive {number} 140bpm gmin", number)
    rescan(app)
    app.window.geometry("{}x{}".format(*app.window.minsize()))
    app.window.update()
    boxes = [app.tree.bbox(row) for row in app.tree.get_children()]
    assert len(boxes) == 12
    assert sum(y + height <= app.tree.winfo_height() for _, y, _, height in filter(None, boxes)) >= 5


def test_smallest_window_fits_on_a_low_screen(tk_root, start, monkeypatch):
    line = load_theme(tk_root).line
    monkeypatch.setattr(tk.Toplevel, "winfo_screenheight", lambda _: line * 40)
    app = start()
    app.window.update()
    assert app.window.minsize()[1] <= app.window.winfo_height() <= line * 34


@pytest.mark.parametrize("size", ["default", "smallest"])
def test_all_columns_fit_into_the_window(app, size):
    if size == "smallest":
        app.window.geometry("{}x{}".format(*app.window.minsize()))
    app.window.update()
    shown = app.tree["displaycolumns"]
    assert sum(app.tree.column(column, "width") for column in ("#0", *shown)) <= app.tree.winfo_width()


@pytest.mark.parametrize("size", ["default", "smallest"])
def test_all_columns_fit_if_the_screen_is_too_narrow_for_the_window(tk_root, stick, size):
    window = tk.Toplevel(tk_root)
    line = load_theme(tk_root).line
    window.maxsize(line * 67, line * 60)  # as Windows limits it to the screen, such as 1024 pixels
    app = App(window, stick, stick / "config.json", SilentPreview())
    wait(app, lambda: not app.scanning)
    test_all_columns_fit_into_the_window(app, size)
    app.close()


@pytest.mark.parametrize("modified, expected", [(NOON, "2026-12-28"), (0.0, ""), (-1e11, ""), (1e12, "")])
def test_impossible_file_dates_are_left_empty(modified, expected):
    assert app_module.format_date(modified) == expected


def test_mouse_wheel_over_a_closed_dropdown_changes_nothing(app):
    app.marks.set_tag([app.beats[0]], "sad", True)
    app._update_tag_filter()
    for dropdown in (app.key_filter, app.tag_filter):
        dropdown.event_generate("<MouseWheel>", delta=-120)
    settle(app)
    assert (app.key.get(), app.tag.get(), len(rows(app))) == ("", "All tags", 3)


def tag_beats(app, *tags):
    """Gives the first beat the first tag and so on, None leaves one out."""
    for beat, tag in zip([app.rows[row] for row in app.tree.get_children()], tags):
        if tag:
            app.marks.set_tag([beat], tag, True)
    app._update_tag_filter()


def hide(app, *positions):
    for position in positions:
        app.hide_menu().invoke(position)
    settle(app)


def test_hiding_tags_removes_every_beat_with_one_of_them(app):
    tag_beats(app, "sold", "used")
    assert app.hide_button["text"] == "Hide tags"
    hide(app, 0)
    assert rows(app) == ["was geht 140bpm gmin", "was los 140bpm gmin"]
    assert app.hide_button["text"] == "Hiding 1 tag"
    hide(app, 1)
    assert rows(app) == ["was los 140bpm gmin"]
    assert app.hide_button["text"] == "Hiding 2 tags"
    assert app.status.get() == "1 match"
    assert [app.hide_menu().entrycget(index, "label")[0] for index in (0, 1)] == ["✓", "✓"]


def test_clicking_a_hidden_tag_again_shows_its_beats(app):
    tag_beats(app, "used")
    hide(app, 0, 0)
    assert len(rows(app)) == 3 and app.hide_button["text"] == "Hide tags"
    assert app.hide_menu().entrycget(0, "label") == f"{app_module.NOT_USED} used"


def test_hide_menu_without_tags_has_one_greyed_out_entry(app):
    menu = app.hide_menu()
    assert menu.index("end") == 0
    assert (menu.entrycget(0, "label"), menu.entrycget(0, "state")) == ("No tags yet", "disabled")


def test_hide_button_opens_the_menu_below_it(app, monkeypatch):
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, x, y: shown.append((menu.entrycget(0, "label"), x, y)))
    app.window.update()
    app.hide_button.invoke()
    button = app.hide_button
    assert shown == [("No tags yet", button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())]


def test_clear_shows_hidden_beats_again(app):
    tag_beats(app, "used")
    hide(app, 0)
    app.clear()
    settle(app)
    assert len(rows(app)) == 3 and app.hide_button["text"] == "Hide tags"


def test_tag_that_is_gone_is_no_longer_hidden(app):
    tag_beats(app, "sold", "used")
    first = app.rows[app.tree.get_children()[0]]
    hide(app, 0, 1)
    app.tag_menu(first).invoke(0)
    settle(app)
    assert app.hide_button["text"] == "Hiding 1 tag"
    assert first.name in rows(app)


def test_random_beat_skips_a_beat_that_was_just_given_a_hidden_tag(app):
    tag_beats(app, None, None, "used")
    hide(app, 0)
    first, second = app.tree.get_children()
    app.tag_menu(app.rows[first]).invoke(0)
    settle(app)
    assert len(rows(app)) == 2  # its row stays until the list is built again
    for _ in range(8):
        app.play_random()
        app.window.update()
    assert set(app.preview.played) == {"was geht 140bpm gmin"}


def test_random_beat_does_nothing_if_only_hidden_beats_are_left(app):
    tag_beats(app, None, None, "used")
    hide(app, 0)
    for row in app.tree.get_children():
        app.tag_menu(app.rows[row]).invoke(0)
    app.play_random()
    assert app.preview.played == [] and app.selected_beat() is None


def test_filters_fit_into_the_smallest_window(app):
    tag_beats(app, "sold", "used", "sad")
    hide(app, 0, 1, 2)
    app.window.geometry("{}x{}".format(*app.window.minsize()))
    app.window.update()
    filters = app.hide_button.master
    assert filters.winfo_reqwidth() <= filters.winfo_width()
    assert app.random_button.winfo_x() >= app.hide_button.winfo_x() + app.hide_button.winfo_width()


@pytest.fixture
def started(monkeypatch):
    projects = []
    monkeypatch.setattr(app_module, "start_project", lambda path: projects.append(path.name))
    return projects


def add_project(stick, folder, name, days_old=0):
    file = stick / "Beats" / folder / name
    file.touch()
    os.utime(file, (NOON - days_old * 86400,) * 2)
    return file


def can_open_project(app):
    return app.project_button.instate(["!disabled"])


def test_project_button_opens_the_newest_project_and_stops_the_preview(app, stick, started):
    add_project(stick, "was geht 140bpm gmin", "old.flp", 5)
    add_project(stick, "was geht 140bpm gmin", "new.flp", 1)
    rescan(app)
    play_row(app, app.tree.get_children()[1])
    app.window.update()
    assert can_open_project(app)
    app.project_button.invoke()
    assert started == ["new.flp"] and app.preview.is_playing is False


def test_project_button_is_greyed_out_without_a_project_or_a_beat(app, stick):
    add_project(stick, "was geht 140bpm gmin", "x.flp")
    rescan(app)
    app.tree.selection_set()
    app.window.update()
    assert not can_open_project(app)
    for row, expected in zip(app.tree.get_children(), (False, True, False)):
        app.tree.selection_set(row)
        app.window.update()
        assert can_open_project(app) is expected


def test_project_of_another_beat_in_the_same_folder_is_never_opened(app, stick, started):
    for name in ("one 100bpm", "two 110bpm"):
        add_beat(stick, name, -1, "Public")
    add_project(stick, "Public", "one.flp")
    rescan(app)
    for name, expected in (("one 100bpm", True), ("two 110bpm", False)):
        app.tree.selection_set(next(row for row, beat in app.rows.items() if beat.name == name))
        app.window.update()
        assert can_open_project(app) is expected
    app.open_project()
    assert started == []


def select(app, name):
    app.tree.selection_set(next(row for row, beat in app.rows.items() if beat.name == name))
    app.window.update()


@pytest.mark.parametrize("projects, expected", [
    (("bravo 90bpm amin.flp", "alpha 140bpm gmin.flp"), ["bravo 90bpm amin.flp"]),
    (("alpha 140bpm gmin.flp",), []),
])
def test_project_of_a_beat_that_is_hidden_as_a_duplicate_is_never_opened(app, stick, started, projects, expected):
    add_beat(stick, "alpha 140bpm gmin", 2, "X")
    add_beat(stick, "bravo 90bpm amin", 2, "X")
    add_beat(stick, "alpha 140bpm gmin", 1, "Y")
    for days_old, name in zip((1, 0), projects):  # the project of alpha is the newest
        add_project(stick, "X", name, days_old)
    rescan(app)
    select(app, "bravo 90bpm amin")
    assert can_open_project(app) is bool(expected)
    app.project_button.invoke()
    assert started == expected


def test_mp3_and_wav_of_one_beat_share_every_project_there(app, stick, started):
    add_beat(stick, "night 140bpm gmin", 1, "N")
    (stick / "Beats/N/night 140bpm gmin.wav").touch()
    add_project(stick, "N", "whatever.flp")
    rescan(app)
    select(app, "night 140bpm gmin")
    app.project_button.invoke()
    assert started == ["whatever.flp"]


def test_versions_in_one_folder_share_every_project_there(app, stick, versions, started):
    add_project(stick, "Gameboy 160bpm bmin", "whatever.flp")
    rescan(app)
    app.tree.selection_set(app.tree.get_children()[0])
    app.window.update()
    app.project_button.invoke()
    assert started == ["whatever.flp"]


def test_project_saved_after_the_scan_is_opened(app, stick, started):
    add_project(stick, "Gameboy 160bpm bmin", "old.flp", 3)
    rescan(app)
    add_project(stick, "Gameboy 160bpm bmin", "saved later.flp")
    app.tree.selection_set(app.tree.get_children()[0])
    app.window.update()
    app.project_button.invoke()
    assert started == ["saved later.flp"]


def test_project_that_is_gone_is_reported(app, stick, started, errors):
    file = add_project(stick, "Gameboy 160bpm bmin", "x.flp")
    rescan(app)
    file.unlink()
    app.tree.selection_set(app.tree.get_children()[0])
    app.window.update()
    app.project_button.invoke()
    assert errors == ["There is no FL project next to this beat any more."] and started == []


def test_project_windows_cannot_open_is_reported(app, stick, monkeypatch, errors):
    def failing(path):
        raise OSError(0, "No program is associated")

    monkeypatch.setattr(app_module, "start_project", failing)
    add_project(stick, "Gameboy 160bpm bmin", "x.flp")
    rescan(app)
    app.tree.selection_set(app.tree.get_children()[0])
    app.window.update()
    app.project_button.invoke()
    assert errors == ["The project could not be opened:\nNo program is associated"]


def test_project_of_a_playing_beat_can_be_opened_when_a_search_hides_it(app, stick, started):
    add_project(stick, "Gameboy 160bpm bmin", "x.flp")
    rescan(app)
    play_row(app, app.tree.get_children()[0])
    find(app, "nothing like this")
    app.project_button.invoke()
    assert started == ["x.flp"]


def click_with(app, modifier, row, column="name"):
    app.window.update()
    x, y, width, height = app.tree.bbox(row, column)
    x, y = x + width // 2, y + height // 2
    app.tree.event_generate(f"<{modifier}-ButtonPress-1>", x=x, y=y)
    app.tree.event_generate(f"<{modifier}-ButtonRelease-1>", x=x, y=y)
    app.window.update()


def ctrl_click(app, row, column="name"):
    click_with(app, "Control", row, column)


def shift_click(app, row, column="name"):
    click_with(app, "Shift", row, column)


def selected(app):
    return [beat.name for beat in app.selected_beats()]


GAMEBOY, GEHT, LOS = "Gameboy 160bpm bmin", "was geht 140bpm gmin", "was los 140bpm gmin"


def test_ctrl_click_adds_and_removes_a_beat(app):
    first, second, third = app.tree.get_children()
    click(app, third, "name")
    ctrl_click(app, first)
    assert selected(app) == [GAMEBOY, LOS]
    ctrl_click(app, second)
    assert selected(app) == [GAMEBOY, GEHT, LOS]
    ctrl_click(app, first)
    assert selected(app) == [GEHT, LOS]


def test_quick_ctrl_clicks_on_one_beat_count_one_by_one(app, opened):
    first, second, _ = app.tree.get_children()
    click(app, first, "name")
    for expected in ([GAMEBOY, GEHT], [GAMEBOY], [GAMEBOY, GEHT], [GAMEBOY]):
        ctrl_click(app, second)
        assert selected(app) == expected
    assert opened == []


def test_quick_shift_clicks_open_nothing(app, opened):
    first, _, third = app.tree.get_children()
    click(app, first, "name")
    for _ in range(3):
        shift_click(app, third)
    assert selected(app) == [GAMEBOY, GEHT, LOS] and opened == []


def test_double_click_that_began_with_ctrl_opens_the_clicked_beat(app, opened):
    first, second, _ = app.tree.get_children()
    click(app, first, "name")
    ctrl_click(app, second)
    click(app, second, "name")
    assert opened == [GEHT] and selected(app) == [GEHT]


def test_shift_click_over_a_closed_group_selects_only_its_newest_version(app, versions):
    click(app, app.tree.get_children()[1], "name")
    shift_click(app, versions)
    assert selected(app) == ["Gameboy 160bpm bmin_3", GEHT]
    click(app, versions, "bpm")
    shift_click(app, app.tree.get_children()[2])
    assert selected(app) == ["Gameboy 160bpm bmin_3", GEHT, LOS]


def test_shift_click_over_an_open_group_selects_its_versions_too(app, versions):
    app.tree.item(versions, open=True)
    click(app, versions, "name")
    shift_click(app, app.tree.get_children()[1])
    assert selected(app) == ["Gameboy 160bpm bmin_3", GAMEBOY, "Gameboy 160bpm bmin_2", GEHT]


@pytest.mark.parametrize("key", ["<Control-a>", "<Control-A>"])
def test_ctrl_a_selects_the_rows_you_can_see(app, versions, key):
    press(app, key)
    assert selected(app) == ["Gameboy 160bpm bmin_3", GEHT, LOS]
    app.tree.item(versions, open=True)
    press(app, key)
    assert len(selected(app)) == 5


def test_ctrl_a_works_after_clicking_a_button_and_then_keys_reach_the_list(app):
    focus(app, app.rescan_button)
    press_focused(app, "<Control-a>")
    assert len(selected(app)) == 3
    assert str(app.window.tk.call("focus")) == str(app.tree)


def test_ctrl_a_in_the_name_field_selects_only_the_text(app):
    find(app, "was")
    focus(app, app.name_entry)
    app.name_entry.selection_clear()
    press_focused(app, "<Control-a>")
    assert app.name_entry.selection_get() == "was"
    assert selected(app) == []


def test_player_keeps_showing_the_beat_that_was_clicked_first(app):
    click(app, app.tree.get_children()[2], "name")
    ctrl_click(app, app.tree.get_children()[0])
    assert app.player_title.get() == LOS and app.selected_beat().name == LOS
    ctrl_click(app, app.tree.get_children()[2])
    assert app.player_title.get() == GAMEBOY


def test_selecting_several_beats_does_not_switch_the_music(app):
    first, second, third = app.tree.get_children()
    play_row(app, first)
    ctrl_click(app, second)
    ctrl_click(app, first)  # leaves only another beat than the playing one
    assert selected(app) == [GEHT]
    shift_click(app, third)
    press(app, "<Control-a>")
    assert app.preview.played == [GAMEBOY] and app.preview.is_playing
    assert app.player_title.get() == GAMEBOY


def test_arrow_after_selecting_several_beats_switches_the_music_again(app):
    first, second, _ = app.tree.get_children()
    play_row(app, first)
    ctrl_click(app, second)
    press(app, "<Down>")
    assert selected(app) == [GEHT] and app.preview.played == [GAMEBOY, GEHT]


def test_plain_click_reduces_the_selection_to_one_beat(app):
    press(app, "<Control-a>")
    click(app, app.tree.get_children()[1], "name")
    assert selected(app) == [GEHT]


def test_autoplay_leaves_several_selected_beats_alone(autoplay):
    first, second, third = autoplay.tree.get_children()
    play_row(autoplay, first)
    ctrl_click(autoplay, third)
    end_beat(autoplay)
    assert autoplay.preview.played == [GAMEBOY, GEHT]
    assert selected(autoplay) == [GAMEBOY, LOS]
    assert marked(autoplay) == [GEHT] and autoplay.player_title.get() == GEHT


def test_player_buttons_refer_to_the_beat_shown_there(autoplay, opened, stick, started):
    add_project(stick, GEHT, "playing.flp")
    rescan(autoplay)
    first, _, third = autoplay.tree.get_children()
    for button, result in ((autoplay.folder_button, opened), (autoplay.project_button, started)):
        play_row(autoplay, first)
        ctrl_click(autoplay, third)
        end_beat(autoplay)
        assert autoplay.player_title.get() == GEHT
        button.invoke()
    assert opened == [GEHT] and started == ["playing.flp"]


def test_random_beat_replaces_a_selection_of_several(app):
    press(app, "<Control-a>")
    app.play_random()
    app.window.update()
    assert selected(app) == app.preview.played and len(selected(app)) == 1


def test_searching_and_sorting_keep_several_selected_beats(app):
    first, _, third = app.tree.get_children()
    play_row(app, first)
    ctrl_click(app, third)
    click_heading(app, "name")
    click_heading(app, "name")
    assert selected(app) == [LOS, GAMEBOY]
    assert app.selected_beat().name == GAMEBOY
    find(app, "was")
    assert selected(app) == [LOS]
    assert app.preview.played == [GAMEBOY]


def test_selected_beat_that_becomes_an_older_version_stays_selected_and_visible(app, versions):
    find(app, "bmin_2")
    first = app.tree.get_children()[0]
    click(app, first, "name")
    app.name.set("")
    settle(app)
    ctrl_click(app, app.tree.get_children()[1])
    click_heading(app, "name")
    assert selected(app) == ["Gameboy 160bpm bmin_2", GEHT]


def test_closing_a_group_keeps_the_other_selected_beats(app, versions):
    click(app, versions, "versions")
    click(app, app.tree.get_children(versions)[1], "name")
    ctrl_click(app, app.tree.get_children()[1])
    click(app, versions, "versions")
    assert selected(app) == ["Gameboy 160bpm bmin_3", GEHT]
    assert app.selected_beat().name == "Gameboy 160bpm bmin_3"


def test_number_of_selected_beats_is_shown_from_two_on(app):
    label = app.selected_count
    first, second, _ = app.tree.get_children()
    click(app, first, "name")
    assert label.winfo_manager() == ""
    ctrl_click(app, second)
    assert label.winfo_manager() == "grid" and label["text"] == "2 selected"
    press(app, "<Control-a>")
    assert label["text"] == "3 selected"
    find(app, "gameboy")
    assert label.winfo_manager() == ""
    press(app, "<Control-a>")
    find(app, "nothing like this")
    assert label.winfo_manager() == ""


def test_t_opens_the_menu_at_the_beat_clicked_first(app, monkeypatch):
    shown = []
    monkeypatch.setattr(app, "_popup", lambda beat, x, y: shown.append(beat.name))
    click(app, app.tree.get_children()[2], "name")
    ctrl_click(app, app.tree.get_children()[0])
    press(app, "<t>")
    assert shown == [LOS]


def test_keys_reach_the_list_after_a_ctrl_click(app):
    focus(app, app.name_entry)
    ctrl_click(app, app.tree.get_children()[1])
    assert str(app.window.tk.call("focus")) == str(app.tree)
    assert selected(app) == [GEHT]


def tags(app):
    return [app.tree.set(row, "tags") for row in app.tree.get_children()]


def labels(menu):
    return [menu.entrycget(index, "label")[0] for index in range(menu.index("end"))]


@pytest.fixture
def menus(monkeypatch):
    """The menus that were opened, without waiting for a click."""
    shown = []
    monkeypatch.setattr(tk.Menu, "tk_popup", lambda menu, x, y: shown.append(menu))
    return shown


def right_click(app, row):
    app.window.update()
    x, y, _, height = app.tree.bbox(row, "name")
    app.tree.event_generate("<Button-3>", x=x + 5, y=y + height // 2)
    app.window.update()


def test_f_gives_all_selected_beats_a_star_and_then_removes_all(app):
    first, _, third = app.tree.get_children()
    app.toggle_favourite(app.rows[third])
    click(app, first, "name")
    ctrl_click(app, third)
    press(app, "<f>")
    assert stars(app) == ["★", "☆", "★"]
    press(app, "<f>")
    assert stars(app) == ["☆", "☆", "☆"]


def test_f_on_two_versions_of_one_beat_counts_once(app, versions):
    app.tree.item(versions, open=True)
    click(app, versions, "name")
    ctrl_click(app, app.tree.get_children(versions)[0])
    press(app, "<f>")
    assert stars(app)[0] == "★"


def test_stars_of_several_beats_are_remembered_with_all_their_files(app):
    for beat in app.rows.values():
        beat.path.write_bytes(beat.name.encode())
    press(app, "<Control-a>")
    press(app, "<f>")
    wait(app, lambda: sorted(known_files(app)) == [f"{name}.mp3" for name in (GAMEBOY, GEHT, LOS)])


def test_click_on_a_star_in_a_selection_changes_only_that_beat(app):
    press(app, "<Control-a>")
    click(app, app.tree.get_children()[1], "star")
    assert stars(app) == ["☆", "★", "☆"] and len(selected(app)) == 3


def test_failed_save_leaves_all_selected_beats_unchanged(app, errors, monkeypatch):
    monkeypatch.setattr("core.files.os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("locked")))
    press(app, "<Control-a>")
    press(app, "<f>")
    assert stars(app) == ["☆", "☆", "☆"] and len(errors) == 1


def test_tag_menu_for_several_beats_shows_which_of_them_have_a_tag(app, menus):
    tag_beats(app, "all", "all", "some")
    tag_beats(app, None, "some")
    first, second, _ = app.tree.get_children()
    app.marks.set_tag([app.beats[-1]], "zero", True)
    click(app, first, "name")
    ctrl_click(app, second)
    press(app, "<t>")
    assert labels(menus[-1]) == ["✓", "–", app_module.NOT_USED]


def test_click_in_the_tag_menu_changes_all_selected_beats(app, menus):
    tag_beats(app, "sad")
    first, second, _ = app.tree.get_children()
    click(app, first, "name")
    ctrl_click(app, second)
    right_click(app, second)
    menus[-1].invoke(0)
    assert tags(app) == ["sad", "sad", ""]
    right_click(app, first)
    menus[-1].invoke(0)
    assert tags(app) == ["", "", ""]


def test_new_tag_goes_to_all_selected_beats_in_the_known_spelling(app, menus, monkeypatch):
    tag_beats(app, None, None, "Sad")
    monkeypatch.setattr(app_module, "ask_tag", lambda _: "sad")
    first, second, _ = app.tree.get_children()
    click(app, first, "name")
    ctrl_click(app, second)
    press(app, "<t>")
    menus[-1].invoke("end")
    assert tags(app) == ["Sad", "Sad", "Sad"]


def test_right_click_on_another_beat_changes_only_that_beat(app, menus):
    tag_beats(app, "sad")
    first, second, third = app.tree.get_children()
    click(app, first, "name")
    ctrl_click(app, second)
    right_click(app, third)
    menus[-1].invoke(0)
    assert tags(app) == ["sad", "", "sad"] and selected(app) == [GAMEBOY, GEHT]


def test_ctrl_c_copies_all_selected_beats_in_the_order_of_the_list(app, copied):
    first, _, third = app.tree.get_children()
    click(app, third, "name")
    ctrl_click(app, first)
    press(app, "<Control-c>")
    assert copied == [GAMEBOY, LOS]


def test_dragging_a_selected_beat_drags_all_and_keeps_the_selection(app, dragged):
    first, second, third = app.tree.get_children()
    play_row(app, first)
    ctrl_click(app, third)
    drag(app, third, "bpm")
    assert dragged == selected(app) == [GAMEBOY, LOS]
    assert app.preview.played == [GAMEBOY]
    app.tree.event_generate("<ButtonRelease-1>", x=5, y=5)  # a late release changes nothing either
    app.window.update()
    assert selected(app) == [GAMEBOY, LOS]


def test_dragging_another_beat_drags_only_that_one(app, dragged):
    first, second, third = app.tree.get_children()
    click(app, first, "name")
    ctrl_click(app, second)
    drag(app, third, "name")
    assert dragged == [LOS]


def test_pressing_on_a_selected_beat_reduces_the_selection_only_on_release(app, dragged):
    press(app, "<Control-a>")
    focus(app, app.name_entry)
    x, y, _, height = app.tree.bbox(app.tree.get_children()[1], "name")
    app.tree.event_generate("<ButtonPress-1>", x=x + 5, y=y + height // 2)
    app.window.update()
    assert len(selected(app)) == 3
    app.tree.event_generate("<B1-Motion>", x=x + 6, y=y + height // 2)  # only a shaky click
    app.tree.event_generate("<ButtonRelease-1>", x=x + 6, y=y + height // 2)
    app.window.update()
    assert selected(app) == [GEHT] and dragged == []
    assert str(app.window.tk.call("focus")) == str(app.tree)


def test_plain_click_on_a_selected_beat_switches_the_music(app):
    first, second, _ = app.tree.get_children()
    play_row(app, first)
    ctrl_click(app, second)
    click(app, second, "bpm")
    assert selected(app) == [GEHT] and app.preview.played == [GAMEBOY, GEHT]


def test_double_click_on_a_selected_beat_opens_explorer_once(app, opened):
    press(app, "<Control-a>")
    row = app.tree.get_children()[1]
    click(app, row, "name")
    click(app, row, "name")
    assert opened == [GEHT] and selected(app) == [GEHT]


@pytest.mark.parametrize("action", ["copy", "drag"])
def test_one_missing_file_stops_the_whole_selection(app, stick, copied, dragged, errors, action):
    missing = stick / "Beats" / GEHT / f"{GEHT}.mp3"
    missing.unlink()
    press(app, "<Control-a>")
    if action == "copy":
        press(app, "<Control-c>")
    else:
        drag(app, app.tree.get_children()[0], "name")
    assert copied == dragged == []
    assert errors == [f"The file is no longer there:\n{missing}"]


def test_several_missing_files_are_named_in_one_message(app, stick, copied, errors):
    for name in (GAMEBOY, GEHT):
        (stick / "Beats" / name / f"{name}.mp3").unlink()
    press(app, "<Control-a>")
    press(app, "<Control-c>")
    assert copied == [] and len(errors) == 1
    assert errors[0].startswith("These files are no longer there:\n")
    assert GAMEBOY in errors[0] and GEHT in errors[0] and LOS not in errors[0]


@pytest.fixture
def save_as(monkeypatch, tmp_path):
    """Chooses this file in the save dialog and collects what the dialog was opened with."""
    asked = []

    def choose(name):
        path = str(tmp_path / name).replace("\\", "/") if name else ""
        monkeypatch.setattr(app_module.filedialog, "asksaveasfilename", lambda **options: asked.append(options) or path)
        return asked

    return choose


@pytest.fixture
def held_zip(monkeypatch):
    """Holds back the writing until the event is set."""
    release, save = threading.Event(), app_module.save_package
    monkeypatch.setattr(app_module, "save_package", lambda *arguments: (release.wait(5), save(*arguments)))
    yield release
    release.set()


def test_background_work_that_fails_still_ends(app):
    error, results = OSError("x"), []

    def work():
        raise error

    app._in_background(work, results.append)
    wait(app, lambda: results)
    assert results == [error]


def saved(app):
    wait(app, lambda: not app.saving)


def test_zip_of_the_selected_beats_is_saved_and_shown(app, tmp_path, save_as, opened):
    asked = save_as("Juli.zip")
    first, _, third = app.tree.get_children()
    play_row(app, first)
    ctrl_click(app, third)
    app.zip_button.invoke()
    saved(app)
    assert zipfile.ZipFile(tmp_path / "Juli.zip").namelist() == [f"{GAMEBOY}.mp3", f"{LOS}.mp3"]
    assert opened == ["Juli"] and app.preview.is_playing
    assert asked[0]["initialfile"] == f"Beats {date.today().isoformat()}.zip"


def test_zip_button_appears_with_two_selected_beats(app):
    first, second, _ = app.tree.get_children()
    click(app, first, "name")
    assert app.zip_button.winfo_manager() == ""
    ctrl_click(app, second)
    assert app.zip_button.winfo_manager() == "grid" and app.zip_button.instate(["!disabled"])


def test_zip_button_is_greyed_out_while_saving_and_the_window_stays_usable(app, save_as, held_zip, opened):
    save_as("x.zip")
    press(app, "<Control-a>")
    app.zip_button.invoke()
    assert app.zip_button.instate(["disabled"]) and app.selected_count["text"] == "Saving 3 beats…"
    find(app, "gameboy")  # fewer selected beats do not hide what is going on
    assert app.zip_button.winfo_manager() == "grid" and app.selected_count["text"] == "Saving 3 beats…"
    assert opened == []
    held_zip.set()
    saved(app)
    assert opened == ["x"] and app.zip_button.winfo_manager() == ""


def test_cancelling_the_save_dialog_does_nothing(app, tmp_path, save_as, opened):
    save_as("")
    press(app, "<Control-a>")
    app.zip_button.invoke()
    assert not app.saving and opened == [] and list(tmp_path.glob("*.zip*")) == []


def test_missing_file_is_named_before_the_save_dialog(app, stick, save_as, errors):
    asked = save_as("x.zip")
    (stick / "Beats" / GEHT / f"{GEHT}.mp3").unlink()
    press(app, "<Control-a>")
    app.zip_button.invoke()
    assert asked == [] and not app.saving and len(errors) == 1 and GEHT in errors[0]


def test_failed_zip_shows_an_error_and_can_be_tried_again(app, save_as, errors, opened, monkeypatch):
    save_as("x.zip")

    def failing(target, files):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(app_module, "save_package", failing)
    press(app, "<Control-a>")
    app.zip_button.invoke()
    saved(app)
    assert errors == ["The ZIP could not be saved:\nNo space left on device"] and opened == []
    assert app.zip_button.instate(["!disabled"]) and app.selected_count["text"] == "3 selected"


def test_zip_never_replaces_a_file_that_is_no_zip(app, stick, save_as, errors):
    beat = stick / "Beats" / LOS / f"{LOS}.mp3"
    beat.write_bytes(b"beat")
    save_as(beat.relative_to(stick))
    press(app, "<Control-a>")
    app.zip_button.invoke()
    assert not app.saving and beat.read_bytes() == b"beat"
    assert errors == ["The name has to end in .zip."]


def test_zip_is_finished_even_if_the_window_is_closed(app, tmp_path, save_as, held_zip):
    save_as("x.zip")
    press(app, "<Control-a>")
    before = set(threading.enumerate())
    app.zip_button.invoke()
    writer, = set(threading.enumerate()) - before
    app.close()
    assert writer.daemon is False  # Python waits for it before the program ends
    held_zip.set()
    writer.join(5)
    assert len(zipfile.ZipFile(tmp_path / "x.zip").namelist()) == 3


def test_closing_while_a_zip_is_written_leaves_no_timer_that_another_window_could_get(app, tk_root, save_as, held_zip):
    """Tkinter names a callback after its address and function. A new lambda can get the name of one that is gone."""
    save_as("x.zip")
    press(app, "<Control-a>")
    app.zip_button.invoke()
    app.close()
    call = tk_root.tk.call
    timers = [str(call("after", "info", timer)) for timer in tk_root.tk.splitlist(call("after", "info"))]
    assert [timer for timer in timers if "<lambda>" in timer] == []


@pytest.mark.parametrize("saving", [False, True])
def test_footer_fits_into_the_smallest_window(app, save_as, held_zip, saving):
    save_as("x.zip")
    press(app, "<Control-a>")
    if saving:
        app.zip_button.invoke()
    app.status.set("1234 matches · 2345 files")
    app.window.geometry("{}x{}".format(*app.window.minsize()))
    app.window.update()
    footer = app.zip_button.master
    assert footer.winfo_reqwidth() <= footer.winfo_width()


LONG = "night drive " * 8 + "home"  # 100 characters


@pytest.fixture
def long_row(app, stick):
    add_beat(stick, f"{LONG} 140bpm gmin", -1, "long")
    rescan(app)
    return app.tree.get_children()[0]


def cell_center(app, row, column):
    app.window.update()
    x, y, width, height = app.tree.bbox(row, column)
    return x + width // 2, y + height // 2


def move_mouse(app, row, column, right=0):
    x, y = cell_center(app, row, column)
    app.tree.event_generate("<Motion>", x=x + right, y=y, sendevent=True)
    app.window.update()


def rest(app, row, column):
    move_mouse(app, row, column)
    wait(app, lambda: app.tooltip.text)
    return app.tooltip.text


@pytest.fixture
def short_delay(app, monkeypatch):
    monkeypatch.setattr(app_module, "TOOLTIP_DELAY_MS", 20)
    # Windows also reports the real mouse when a window opens under it. That would close the tooltip for good,
    # so the list only gets the movements of the test, which are marked with sendevent.
    tag = f"OnlyTheTest{app.window}"
    for event in ("<Motion>", "<Leave>"):
        app.tree.bind_class(tag, event, lambda event: None if event.send_event else "break")
    app.tree.bindtags((tag, *app.tree.bindtags()))


def let_a_tooltip_open(app):
    end = time.monotonic() + 0.1
    while time.monotonic() < end:
        app.window.update()
        time.sleep(0.005)


def test_long_name_is_cut_and_a_wider_window_shows_more(app, long_row):
    smallest = "{}x{}".format(*app.window.minsize())  # a wider one than at the start may not fit on the screen
    app.window.geometry(smallest)
    app.window.update()
    wait(app, lambda: not app.fit_job)
    narrow = app.tree.set(long_row, "name")
    assert narrow.endswith("…") and LONG.startswith(narrow[:-1])
    app.window.geometry(f"{app.line * 68}x{app.line * 40}")
    wait(app, lambda: len(app.tree.set(long_row, "name")) > len(narrow))
    app.window.update()
    wide = app.tree.set(long_row, "name")
    assert load_theme(app.window).body.measure(wide) <= app.tree.column("name", "width") - 8
    app.window.geometry(smallest)
    wait(app, lambda: app.tree.set(long_row, "name") == narrow)


def test_cut_text_leaves_room_for_the_margins_of_the_cells(app):
    """Tk 8.6 and 9 have different ones, so they have to come from the theme."""
    app.window.update()
    margin = load_theme(app.window).style.lookup("Treeview.Cell", "padding")
    assert margin, "left to Tk"
    assert app.widths["name"] == app.tree.column("name", "width") - 2 * int(str(margin[0]))


def test_dragging_the_edge_of_a_column_fits_the_text_again(app, long_row):
    app.window.update()
    before = app.tree.set(long_row, "name")
    x, y, width, _ = app.tree.bbox(long_row, "name")
    edge = x + width - 1
    app.tree.event_generate("<ButtonPress-1>", x=edge, y=y // 2)
    app.tree.event_generate("<B1-Motion>", x=edge - app.line * 5, y=y // 2)
    app.tree.event_generate("<ButtonRelease-1>", x=edge - app.line * 5, y=y // 2)
    assert app.tree.column("name", "width") < width
    wait(app, lambda: len(app.tree.set(long_row, "name")) < len(before))


def test_beat_with_a_cut_name_is_copied_and_dragged_as_the_real_file(app, long_row, copied, dragged):
    drag(app, long_row, "name")
    app.copy_beats()
    assert copied == dragged == [f"{LONG} 140bpm gmin"]


def test_many_tags_are_cut_and_can_be_read_in_full(app, short_delay):
    row = app.tree.get_children()[0]
    app._mark([app.rows[row]], lambda: app.marks.set_tag([app.rows[row]], "sold", True))
    move_mouse(app, row, "tags")
    let_a_tooltip_open(app)
    assert app.tree.set(row, "tags") == "sold" and app.tooltip.text == ""
    for tag in ("for Juli", "for Jakob", "used in a video"):
        app._mark([app.rows[row]], lambda: app.marks.set_tag([app.rows[row]], tag, True))
    assert app.tree.set(row, "tags").endswith("…")
    move_mouse(app, row, "name")
    assert sorted(rest(app, row, "tags").split(", ")) == ["for Jakob", "for Juli", "sold", "used in a video"]


def test_resting_on_a_cell_shows_all_of_it(app, short_delay):
    row = app.tree.get_children()[0]
    assert rest(app, row, "name") == "Gameboy 160bpm bmin.mp3"
    move_mouse(app, row, "bpm")
    assert app.tooltip.text == ""
    assert rest(app, row, "folder") == "Beats/Gameboy 160bpm bmin"


def test_tooltip_waits_until_the_mouse_rests(app):
    row = app.tree.get_children()[0]
    move_mouse(app, row, "name")
    let_a_tooltip_open(app)
    assert app.tooltip.text == ""


def test_tooltip_opens_where_the_mouse_came_to_rest(app, short_delay):
    row = app.tree.get_children()[0]
    move_mouse(app, row, "name")
    x, y = cell_center(app, row, "name")
    app.tree.event_generate("<Motion>", x=x + 40, y=y + 5, sendevent=True)
    wait(app, lambda: app.tooltip.text)
    app.window.update()
    assert app.tooltip.window.winfo_rootx() == app.tree.winfo_rootx() + x + 40
    assert app.tooltip.window.winfo_rooty() > app.tree.winfo_rooty() + y + 5


def test_moving_within_a_cell_does_not_close_the_tooltip(app, short_delay):
    row = app.tree.get_children()[0]
    rest(app, row, "name")
    move_mouse(app, row, "name", right=5)
    assert app.tooltip.text == "Gameboy 160bpm bmin.mp3"


@pytest.mark.parametrize("end", [
    lambda app: app.tree.event_generate("<Leave>", sendevent=True),
    lambda app: app.tree.event_generate("<MouseWheel>", delta=-120),
    lambda app: press(app, "<space>"),
    lambda app: press(app, "<Down>"),
    lambda app: (app.name_entry.focus_force(), app.window.update(), app.name_entry.event_generate("<w>")),
    lambda app: app.update_results(),
], ids=["leaving", "wheel", "space", "arrow", "typing", "new list"])
def test_tooltip_closes(app, short_delay, end):
    rest(app, app.tree.get_children()[0], "name")
    end(app)
    assert app.tooltip.text == ""
    let_a_tooltip_open(app)
    assert app.tooltip.text == ""


def test_new_search_closes_the_tooltip(app, short_delay):
    rest(app, app.tree.get_children()[0], "name")
    find(app, "was")
    assert app.tooltip.text == ""


def test_pressing_the_mouse_closes_the_tooltip_and_dragging_still_works(app, short_delay, dragged):
    row = app.tree.get_children()[0]
    rest(app, row, "name")
    x, y = cell_center(app, row, "name")
    app.tree.event_generate("<ButtonPress-1>", x=x, y=y)
    assert app.tooltip.text == ""
    app.tree.event_generate("<B1-Motion>", x=x, y=y + 100, sendevent=True)
    app.tree.event_generate("<ButtonRelease-1>", x=x, y=y + 100)
    assert dragged == ["Gameboy 160bpm bmin"]


def test_press_before_the_tooltip_opens_keeps_it_away(app, short_delay):
    row = app.tree.get_children()[0]
    move_mouse(app, row, "name")
    x, y = cell_center(app, row, "name")
    app.tree.event_generate("<ButtonPress-1>", x=x, y=y)
    app.tree.event_generate("<ButtonRelease-1>", x=x, y=y)
    let_a_tooltip_open(app)
    assert app.tooltip.text == ""


def show_active(app, *filters):
    settle(app)
    assert app.active_filters() == list(filters)
    assert app.clear_button.instate(["!disabled"]) == bool(filters)


@pytest.mark.parametrize("set_filter, text", [
    (lambda app: app.name.set(" zzz "), 'name "zzz"'),
    (lambda app: app.bpm.set("140"), "BPM 140"),
    (lambda app: (app.bpm.set("130"), app.bpm_to.set("150")), "BPM 130 to 150"),
    (lambda app: app.bpm_to.set("150"), "BPM up to 150"),
    (lambda app: app.key.set("f#min"), "f#min"),
    (lambda app: app.favourites.set(True), "★ Favourites"),
    (lambda app: app.incomplete.set(True), "No BPM/key"),
    (lambda app: app.tag.set("for Juli"), 'tag "for Juli"'),
    (lambda app: hide(app, 0), "1 hidden tag"),
    (lambda app: hide(app, 0, 1), "2 hidden tags"),
])
def test_every_filter_is_named(app, set_filter, text):
    tag_beats(app, "for Juli", "sold")
    show_active(app)
    set_filter(app)
    show_active(app, text)
    app.clear()
    show_active(app)


def test_several_filters_are_named_in_a_fixed_order(app):
    app.favourites.set(True)
    app.bpm.set("130")
    app.bpm_to.set("150")
    app.name.set("was")
    show_active(app, 'name "was"', "BPM 130 to 150", "★ Favourites")


def test_spaces_alone_are_no_filter(app):
    app.name.set("  ")
    show_active(app)


def filter_help(app):
    """What stands below "No beat found.", if anything."""
    app.window.update()
    return app.filter_summary.get() if app.clear_search_button.winfo_ismapped() else None


def test_search_without_results_names_the_filters_and_can_be_cleared(app):
    app.favourites.set(True)
    find(app, "was")
    assert app.status.get() == "No beat found."
    assert filter_help(app) == 'name "was" · ★ Favourites'
    app.clear_search_button.invoke()
    settle(app)
    assert len(rows(app)) == 3 and filter_help(app) is None


def test_other_hints_do_not_offer_to_clear_the_search(app, start, tmp_path):
    find(app, "zzz", bpm="abc")
    assert app.status.get() == "Enter the BPM as a number, such as 140."
    assert filter_help(app) is None
    show_active(app, 'name "zzz"', "BPM abc")
    missing = start({"beats_folder": str(tmp_path / "gone")})
    missing.name.set("zzz")
    settle(missing)
    assert "was not found" in missing.status.get() and filter_help(missing) is None


def test_hide_button_is_highlighted_while_tags_are_hidden(app):
    tag_beats(app, "sold")
    assert app.hide_button.instate(["!selected"])
    hide(app, 0)
    assert app.hide_button.instate(["selected"])
    hide(app, 0)
    assert app.hide_button.instate(["!selected"])


def shortcut_windows(app):
    return [child for child in app.window.winfo_children() if isinstance(child, tk.Toplevel) and child.title() == "Shortcuts"]


def test_f1_opens_the_shortcuts_once_and_the_music_goes_on(app):
    press(app, "<Home>")
    press(app, "<space>")
    focus(app, app.name_entry)
    app.name_entry.event_generate("<F1>")
    app.window.update()
    window, = shortcut_windows(app)
    app.shortcuts_button.invoke()
    assert shortcut_windows(app) == [window]
    window.focus_force()
    window.update()
    window.event_generate("<Escape>")
    app.window.update()
    assert shortcut_windows(app) == []
    assert app.preview.is_playing and app.preview.played == ["Gameboy 160bpm bmin"]
    assert app.name.get() == ""


def test_header_fits_into_the_smallest_window(app):
    app.scan_status.set("1234 beats loaded · 2 folders could not be read")
    app.unreadable_button.grid()
    app.window.geometry("{}x{}".format(*app.window.minsize()))
    app.window.update()
    header = app.shortcuts_button.master
    assert header.winfo_reqwidth() <= header.winfo_width()
    assert app.shortcuts_button.winfo_x() >= app.unreadable_button.winfo_x() + app.unreadable_button.winfo_width()


RELEASE = Release("9.0.0", "https://github.com/", 100, "")


class Updates:
    """Stands in for GitHub and for the files next to the program."""

    def __init__(self):
        self.found = None
        self.error = None
        self.install_error = None
        self.answer = True
        self.checks = self.questions = 0
        self.installed = []
        self.stoppers = []
        self.waiting = threading.Event()  # a download goes on once this is set
        self.waiting.set()
        self.checking = threading.Event()
        self.checking.set()

    def check(self, path, current, today, stopper):
        assert (path.name, current) == ("update.json", VERSION)
        self.checks += 1
        self.stoppers.append(stopper)
        assert self.checking.wait(5)
        return self.found

    def download(self, release, part, stopper, progress):
        self.stoppers.append(stopper)
        part.write_bytes(b"new")
        progress(50)
        while not self.waiting.wait(0.01) and not stopper.stopped:
            pass
        if stopper.stopped or self.error:
            time.sleep(0.1)  # a stick is slow
            part.unlink()
            raise self.error or UpdateError("stopped")
        progress(100)

    def install(self, version, program, state_path, arguments, name):
        if self.install_error:
            raise self.install_error
        self.installed.append((version, program.name, state_path.name, name))

    def ask(self, parent):
        self.questions += 1
        return self.answer


@pytest.fixture
def updates(monkeypatch):
    updates = Updates()
    for name, stand_in in (
        ("check", updates.check), ("download", updates.download), ("install", updates.install), ("ask_for_updates", updates.ask),
    ):
        monkeypatch.setattr(app_module, name, stand_in)
    yield updates
    updates.waiting.set()
    updates.checking.set()


@pytest.fixture
def launch(tk_root, stick, errors, opened, updates):
    apps = []

    def launch(answered="yes", program="Beatfinder.exe", scan=True):
        config = json.loads((stick / "config.json").read_text(encoding="utf-8"))
        (stick / "config.json").write_text(json.dumps(config | {"check_for_updates": answered}), encoding="utf-8")
        window = tk.Toplevel(tk_root)
        app = App(window, stick, stick / "config.json", SilentPreview(), stick / program if program else None)
        apps.append(app)
        if scan:
            wait(app, lambda: not app.scanning)
            app.window.update()
        return app

    yield launch
    for app in apps:
        if app.window.winfo_exists():
            app.close()


def answer_in(stick):
    return json.loads((stick / "config.json").read_text(encoding="utf-8"))["check_for_updates"]


def is_closed(app):
    try:
        return not app.window.winfo_exists()
    except tk.TclError:
        return True


def wait_closed(app, root):
    end = time.monotonic() + 5
    while not is_closed(app):
        assert time.monotonic() < end, "still open"
        root.update()
        time.sleep(0.005)


def pause(app, seconds=0.1):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.window.update()
        time.sleep(0.005)


def test_an_update_is_installed_and_ends_the_old_version(launch, updates, tk_root, stick):
    updates.found = RELEASE
    app = launch(scan=False)
    wait_closed(app, tk_root)
    assert updates.installed == [("9.0.0", "Beatfinder.exe", "update.json", "Beatfinder")]
    assert app.preview.closed


def test_the_window_shows_the_download(launch, updates):
    updates.found = RELEASE
    updates.waiting.clear()
    app = launch()
    wait(app, lambda: app.update_window and "50 %" in app.update_window.status.get())
    assert not updates.installed


def test_without_an_update_nothing_is_shown(launch, updates):
    app = launch()
    wait(app, lambda: updates.checks == 1)
    pause(app)
    assert not app.update_window and not app.update_button.winfo_ismapped()


def test_a_check_happens_only_once_per_start(launch, updates):
    app = launch()
    rescan(app)
    pause(app)
    assert updates.checks == 1


def test_the_source_version_has_nothing_to_do_with_updates(launch, updates, stick):
    updates.found = RELEASE
    app = launch("", program=None)
    rescan(app)
    pause(app)
    assert updates.checks == updates.questions == 0 and answer_in(stick) == ""
    app.show_shortcuts()
    window = next(child for child in app.window.winfo_children() if child.winfo_class() == "Shortcuts")
    assert not [child for child in window.winfo_children() if child.winfo_class() == "TCheckbutton"]


@pytest.mark.parametrize("answer, saved, checks", [(True, "yes", 1), (False, "no", 0)])
def test_the_question_comes_once_and_before_any_request(launch, updates, stick, answer, saved, checks):
    updates.answer = answer
    app = launch("")
    wait(app, lambda: updates.questions == 1)
    rescan(app)
    pause(app)
    assert (updates.questions, updates.checks, answer_in(stick)) == (1, checks, saved)
    assert app.updates_allowed.get() == answer


def test_no_question_and_no_request_after_no(launch, updates):
    app = launch("no")
    rescan(app)
    pause(app)
    assert updates.checks == updates.questions == 0


def test_the_question_waits_for_the_beat_folder(launch, updates, stick):
    (stick / "Beats").rename(stick / "Other")
    app = launch("")
    pause(app)
    assert updates.questions == updates.checks == 0
    (stick / "Other").rename(stick / "Beats")
    rescan(app)
    wait(app, lambda: updates.questions == 1)


def test_the_question_waits_while_a_beat_plays(launch, updates, stick):
    app = launch("", scan=False)
    app.playing = object()
    app._update_player = lambda: None
    wait(app, lambda: not app.scanning)
    pause(app, 0.05)
    assert updates.questions == 0
    app.playing = None
    rescan(app)
    wait(app, lambda: updates.questions == 1)


def test_closing_beatfinder_during_the_question_is_no_answer(launch, updates, stick, monkeypatch, tk_root):
    app = launch("", scan=False)
    monkeypatch.setattr(app_module, "ask_for_updates", lambda parent: app.close() or False)
    wait_closed(app, tk_root)
    assert answer_in(stick) == ""


def play_first(app):
    app._select(app.tree.get_children()[0])
    app.play()


def found_while_busy(launch, updates, busy):
    updates.found = RELEASE
    updates.checking.clear()
    app = launch()
    undo = busy(app)
    updates.checking.set()
    wait(app, lambda: app.update_button.winfo_ismapped())
    assert not app.update_window and not updates.installed
    assert app.update_button["text"] == "Update to 9.0.0"
    return app, undo


def test_while_a_beat_plays_there_is_only_a_button(launch, updates, tk_root):
    app, _ = found_while_busy(launch, updates, play_first)
    app.update_button.invoke()
    wait_closed(app, tk_root)
    assert updates.installed


def test_while_a_zip_is_saved_the_button_is_greyed_out(launch, updates):
    def save(app):
        app.saving = 2
        app._show_selected_count()

    app, _ = found_while_busy(launch, updates, save)
    assert app.update_button.instate(["disabled"])
    app.start_update()
    assert not app.update_window
    app.saving = 0
    app._show_selected_count()
    assert app.update_button.instate(["!disabled"])


def test_an_open_dialog_is_not_interrupted(launch, updates):
    def open_dialog(app):
        dialog = tk.Toplevel(app.window)
        dialog.update()
        dialog.grab_set()

    found_while_busy(launch, updates, open_dialog)


def test_an_open_windows_dialog_is_not_interrupted(launch, updates):
    """Such as the choice of a folder. Windows disables the window behind it."""
    found_while_busy(launch, updates, lambda app: app.window.attributes("-disabled", True))


def test_a_minimized_beatfinder_does_not_update_unseen(launch, updates):
    def minimize(app):
        app.window.iconify()
        app.window.update()
        return app

    updates.found = RELEASE
    updates.checking.clear()
    app = minimize(launch())
    updates.checking.set()
    wait(app, lambda: app.found_update)
    pause(app)
    assert not app.update_window and not updates.installed


def test_open_shortcuts_do_not_count_as_a_dialog(launch, updates, tk_root):
    updates.found = RELEASE
    updates.checking.clear()
    app = launch()
    app.show_shortcuts()
    updates.checking.set()
    wait_closed(app, tk_root)
    assert updates.installed


def downloading(launch, updates):
    updates.found = RELEASE
    updates.waiting.clear()
    app = launch()
    wait(app, lambda: app.update_window)
    return app


def part_in(stick):
    return stick / "Beatfinder.exe.part"


def test_not_now_stops_the_download(launch, updates, stick):
    app = downloading(launch, updates)
    app.update_window.close()
    wait(app, lambda: not part_in(stick).exists())
    pause(app)
    assert updates.stoppers[-1].stopped
    assert not updates.installed and not app.update_window and not app.update_button.winfo_ismapped()


def test_not_now_in_the_last_moment(launch, updates, stick):
    """The download is complete, but the window did not notice yet."""
    app = downloading(launch, updates)
    updates.waiting.set()
    app.update_thread.join(5)
    app.update_window.close()
    pause(app)
    assert not updates.installed and not part_in(stick).exists()


def test_closing_beatfinder_stops_the_download(launch, updates, stick):
    app = downloading(launch, updates)
    app.close()
    assert updates.stoppers[-1].stopped
    assert not part_in(stick).exists() and not updates.installed


@pytest.mark.parametrize("error, text, link", [
    (UpdateError(), "could not be downloaded", False), (WriteProtected(), "write-protected", True),
])
def test_a_failed_download_is_told(launch, updates, error, text, link):
    updates.found, updates.error = RELEASE, error
    app = launch()
    wait(app, lambda: app.update_window and text in app.update_window.status.get())
    assert app.update_window.link.winfo_ismapped() == link
    assert not updates.installed
    app.update_window.close()
    assert not app.update_window


def test_if_the_new_version_does_not_start_the_old_one_goes_on(launch, updates):
    updates.found, updates.install_error = RELEASE, UpdateError()
    app = launch()
    wait(app, lambda: app.update_window and "could not be started" in app.update_window.status.get())
    app.update_window.close()
    assert not is_closed(app) and not app.preview.closed


def switch_updates(app):
    app.updates_allowed.set(not app.updates_allowed.get())
    app.switch_updates()


def test_the_checkbox_turns_updates_off_and_on(launch, updates, stick):
    app = launch("no")
    switch_updates(app)
    assert answer_in(stick) == "yes"
    rescan(app)
    pause(app)
    assert updates.checks == 0  # only at the next launch
    switch_updates(app)
    assert answer_in(stick) == "no"


def test_turning_updates_off_during_the_check(launch, updates):
    updates.found = RELEASE
    updates.checking.clear()
    app = launch()
    switch_updates(app)
    assert updates.stoppers[-1].stopped
    updates.checking.set()
    pause(app)
    assert not app.update_window and not updates.installed


def test_turning_updates_off_removes_the_button(launch, updates):
    app, _ = found_while_busy(launch, updates, play_first)
    switch_updates(app)
    app.window.update()
    assert not app.update_button.winfo_ismapped()


def test_if_the_setting_cannot_be_saved_the_checkbox_goes_back(launch, updates, stick, errors):
    app = launch("yes")
    (stick / "config.json").write_text("{", encoding="utf-8")
    switch_updates(app)
    assert app.updates_allowed.get() and errors


def test_leftovers_of_an_update_are_deleted_at_the_start(launch, stick):
    old, part = stick / "Beatfinder.old.exe", part_in(stick)
    old.touch()
    part.touch()
    app = launch("no")
    wait(app, lambda: not old.exists())
    assert not part.exists()


def test_declining_on_the_first_start_is_remembered(tk_root, stick, monkeypatch, errors, opened, updates):
    """Without any config.json: choose the beat folder, say No, and start again."""
    config_path = stick / "config.json"
    config_path.unlink()
    updates.answer = False
    monkeypatch.setattr(app_module.filedialog, "askdirectory", lambda **_: str(stick / "Beats"))

    def open_beatfinder():
        app = App(tk.Toplevel(tk_root), None, config_path, SilentPreview(), stick / "Beatfinder.exe")
        wait(app, lambda: not app.scanning)
        return app

    app = open_beatfinder()
    assert updates.questions == 0  # the beat folder comes first
    app.choose_button.invoke()
    wait(app, lambda: updates.questions == 1)
    app.close()
    assert answer_in(stick) == "no"

    app = open_beatfinder()
    pause(app)
    assert app.beats and not app.updates_allowed.get()
    app.close()
    assert (updates.questions, updates.checks) == (1, 0)
