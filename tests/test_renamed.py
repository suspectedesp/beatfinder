"""Stars and tags follow a beat to its new name, with real files and real scans."""
import json
import os
import shutil

import pytest

from core import fingerprint
from core.config import Config
from core.groups import group_key
from core.marks import Mark, Marks, MarksError
from core.scanner import scan

OLD = "was geht 140bpm gmin"
NEW = "was geht jetzt 140bpm gmin"
SAD = Mark(True, ("sad",))


class Library:
    def __init__(self, root):
        self.root = root
        self.exclude = []
        self.marks = Marks(root / "marks.json")

    def file(self, name, folder="Beats"):
        return self.root / folder / f"{name}.mp3"

    def add(self, name, content=None, folder="Beats"):
        file = self.file(name, folder)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content or name.encode())
        return file

    def rename(self, old, new):
        self.file(old).rename(self.file(new))

    def scan(self, folder=""):
        """What clicking Rescan does."""
        self.marks = Marks(self.marks.path)
        self.marks.load()
        config = Config(search_folders=[], exclude_folders=self.exclude, extensions=["mp3", "wav"])
        self.beats = scan(self.root / folder, config).beats
        check = self.marks.check(self.beats)
        self.marks.carry_over(self.beats, check)
        self.remember()

    def remember(self):
        self.marks.remember(self.marks.read_new_files(self.beats))

    def beat(self, name):
        return next(beat for beat in self.beats if beat.name == name)

    def mark(self, name, tag="sad", wanted=True):
        self.marks.set_favourite([self.beat(name)], wanted)
        self.marks.set_tag([self.beat(name)], tag, wanted)
        self.remember()

    def __getitem__(self, name):
        return self.marks.get(self.beat(name))

    @property
    def saved(self):
        return json.loads(self.marks.path.read_text(encoding="utf-8"))


@pytest.fixture
def library(tmp_path):
    library = Library(tmp_path)
    library.add(OLD)
    library.add("other 90bpm emin")
    library.scan()
    return library


@pytest.fixture
def marked(library):
    library.mark(OLD)
    return library


@pytest.mark.parametrize("new", [
    NEW, "was geht 150bpm gmin", "was geht 140bpm amin", "was geht", "ganz anders 99bpm cmaj",
])
def test_marks_survive_a_new_title_bpm_and_key(marked, new):
    marked.rename(OLD, new)
    marked.scan()
    assert marked[new] == SAD and marked["other 90bpm emin"] == Mark()
    assert list(marked.saved) == [group_key(marked.beat(new))]
    marked.scan()
    assert marked[new] == SAD


def test_marks_follow_several_renames_and_a_move(marked):
    for number in range(3):
        marked.rename(OLD if not number else f"x{number - 1} 90bpm emin", f"x{number} 90bpm emin")
        marked.scan()
    marked.file("moved").parent.joinpath("sub").mkdir()
    marked.file("x2 90bpm emin").rename(marked.file("y 91bpm emin", "Beats/sub"))
    marked.scan()
    assert marked["y 91bpm emin"] == SAD and len(marked.saved) == 1


def test_marks_follow_when_the_folder_that_names_bpm_and_key_is_renamed(library):
    library.add("night", folder="Beats/night 140bpm gmin")
    library.scan()
    library.mark("night")
    library.file("night", "Beats/night 140bpm gmin").parent.rename(library.root / "Beats/night 150bpm gmin")
    library.scan()
    assert library.beat("night").bpm == 150 and library["night"] == SAD


def test_marks_from_before_this_feature_load_and_follow_after_one_scan(library):
    entry = {"favourite": True, "tags": ["sad"], "up_to_date": True}
    library.marks.path.write_text(json.dumps({"wasgeht|140|gmin": entry, "gone|1|": entry}), encoding="utf-8")
    library.scan()
    assert library[OLD] == SAD
    library.rename(OLD, NEW)
    library.scan()
    assert library[NEW] == SAD
    assert set(library.saved) == {"wasgehtjetzt|140|gmin", "gone|1|"}


def test_unplugged_stick_changes_nothing(marked, monkeypatch):
    before = marked.saved
    (marked.root / "Beats").rename(marked.root / "unplugged")
    copy = marked.add(NEW, OLD.encode(), "Desktop")
    monkeypatch.setattr(fingerprint, "drive_id", lambda _: "ANOTHER-DRIVE")
    marked.scan("Desktop")
    assert copy.exists() and marked[NEW] == Mark() and marked.saved == before


def test_copy_changes_nothing(marked):
    before = marked.saved
    shutil.copy2(marked.file(OLD), marked.file(NEW))
    marked.scan()
    assert marked[OLD] == SAD and marked[NEW] == Mark() and marked.saved == before


def test_copy_of_a_beat_that_was_moved_before_changes_nothing(marked):
    (marked.root / "Beats/sub").mkdir()
    marked.file(OLD).rename(marked.file(OLD, "Beats/sub"))
    marked.scan()
    shutil.copy2(marked.file(OLD, "Beats/sub"), marked.file(NEW))
    marked.scan()
    assert marked[OLD] == SAD and marked[NEW] == Mark()


def test_copy_changes_nothing_while_another_beat_of_the_same_size_is_gone(marked):
    marked.add("gone 90bpm emin", OLD.encode()[::-1])
    marked.scan()
    marked.mark("gone 90bpm emin", "dark")
    marked.file("gone 90bpm emin").unlink()
    shutil.copy2(marked.file(OLD), marked.file(NEW))
    marked.scan()
    assert marked[OLD] == SAD and marked[NEW] == Mark()


def test_beat_renamed_over_another_marked_beat_adds_no_marks_to_it(marked):
    marked.mark("other 90bpm emin", "dark")
    before = marked.saved["wasgeht|140|gmin"]
    marked.file(OLD).replace(marked.file("other 90bpm emin"))
    marked.scan()
    assert marked["other 90bpm emin"] == Mark(True, ("dark",)) and marked.saved["wasgeht|140|gmin"] == before


def test_new_version_under_the_old_name_keeps_the_marks_too(marked):
    marked.rename(OLD, NEW)
    marked.add(f"{OLD}_2")
    marked.scan()
    assert marked[NEW] == marked[f"{OLD}_2"] == SAD


def test_copy_changes_nothing_while_the_old_folder_is_excluded(marked):
    before = marked.saved
    marked.add(NEW, OLD.encode(), "Desktop")
    marked.exclude = ["Beats"]
    marked.scan()
    assert marked[NEW] == Mark() and marked.saved == before
    marked.exclude = []
    marked.scan()
    assert marked[OLD] == SAD


def test_copy_changes_nothing_while_the_old_folder_cannot_be_read(marked, monkeypatch):
    before = marked.saved
    marked.add(NEW, OLD.encode(), "Desktop")
    beats, stat = str(marked.root / "Beats"), os.stat

    def denied(path, *args, **kwargs):
        if str(path).startswith(beats):
            raise PermissionError(13, "Access is denied", str(path))
        return stat(path, *args, **kwargs)

    marked.exclude = ["Beats"]
    monkeypatch.setattr(fingerprint.os, "stat", denied)
    marked.scan()
    assert marked[NEW] == Mark() and marked.saved == before


def test_deleted_beat_keeps_its_entry(marked):
    before = marked.saved
    marked.file(OLD).unlink()
    marked.scan()
    assert marked.saved == before


def test_several_possible_matches_change_nothing(marked):
    before = marked.saved
    marked.rename(OLD, NEW)
    marked.add("was geht nicht 140bpm gmin", OLD.encode())
    marked.scan()
    assert marked[NEW] == marked["was geht nicht 140bpm gmin"] == Mark() and marked.saved == before


def test_two_marked_beats_with_the_same_content_change_nothing(library):
    library.add("copy 90bpm emin", OLD.encode())
    library.scan()
    library.mark(OLD)
    library.mark("copy 90bpm emin", "dark")
    before = library.saved
    library.file("copy 90bpm emin").unlink()
    library.rename(OLD, NEW)
    library.scan()
    assert library[NEW] == Mark() and library.saved == before


def test_other_beat_of_the_same_size_gets_no_marks(marked):
    before = marked.saved
    marked.file(OLD).unlink()
    marked.add(NEW, OLD.encode()[::-1])
    marked.scan()
    assert marked[NEW] == Mark() and marked.saved == before


def test_empty_files_never_share_marks(library):
    library.file(OLD).write_bytes(b"")
    library.scan()
    library.mark(OLD)
    library.rename(OLD, NEW)
    library.scan()
    assert library[NEW] == Mark()


def test_renaming_one_version_marks_both_beats(library):
    library.add(f"{OLD}_2")
    library.scan()
    library.mark(OLD)
    library.rename(f"{OLD}_2", NEW)
    library.scan()
    assert library[OLD] == library[NEW] == SAD


def test_marks_removed_after_a_rename_do_not_come_back(library):
    library.add(f"{OLD}_2")
    library.scan()
    library.mark(OLD)
    library.rename(f"{OLD}_2", NEW)
    library.scan()
    library.mark(NEW, wanted=False)
    library.scan()
    assert library[OLD] == SAD and library[NEW] == Mark()


def test_renaming_every_version_moves_the_entry(library):
    library.add(f"{OLD}_2")
    library.scan()
    library.mark(OLD)
    library.rename(OLD, NEW)
    library.rename(f"{OLD}_2", f"{NEW}_2")
    library.scan()
    assert library[NEW] == library[f"{NEW}_2"] == SAD and list(library.saved) == ["wasgehtjetzt|140|gmin"]


def test_entry_stays_while_an_excluded_version_still_belongs_to_it(library):
    library.add(f"{OLD}_2", folder="Archive")
    library.scan()
    library.mark(OLD)
    library.exclude = ["Archive"]
    library.rename(OLD, NEW)
    library.scan()
    assert library[NEW] == SAD
    library.exclude = []
    library.scan()
    assert library[f"{OLD}_2"] == SAD


def test_marks_are_combined_if_the_new_name_is_already_marked(marked):
    marked.marks.set_tag([marked.beat("other 90bpm emin")], "dark", True)
    marked.remember()
    marked.rename(OLD, "other 90bpm emin_2")
    marked.scan()
    assert marked["other 90bpm emin"] == Mark(True, ("dark", "sad")) and len(marked.saved) == 1


def test_a_new_export_under_the_same_name_is_followed_too(marked):
    marked.add(OLD, b"a longer second export")
    marked.scan()
    marked.rename(OLD, NEW)
    marked.scan()
    assert marked[NEW] == SAD


def test_files_are_only_read_when_needed(marked, monkeypatch):
    read, read_file = [], fingerprint.read_file
    monkeypatch.setattr("core.marks.read_file", lambda path: read.append(path.stem) or read_file(path))
    shutil.copy2(marked.file(OLD), marked.file("copy 90bpm emin"))
    marked.scan()
    assert read == []
    marked.file("copy 90bpm emin").unlink()
    marked.rename(OLD, NEW)
    marked.scan()
    assert read == [NEW]
    marked.scan()
    assert read == [NEW]


def test_beats_are_never_changed(marked):
    def files():
        return {file.name: (file.read_bytes(), file.stat().st_mtime_ns) for file in marked.root.rglob("*.mp3")}

    marked.rename(OLD, NEW)
    before = files()
    marked.scan()
    assert files() == before


def test_moved_marks_are_shown_even_if_they_cannot_be_saved(marked, monkeypatch):
    before = marked.saved
    marked.rename(OLD, NEW)
    with monkeypatch.context() as patch:
        patch.setattr("core.files.os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("locked")))
        with pytest.raises(MarksError, match="cannot be saved"):
            marked.scan()
        assert marked[NEW] == SAD and marked.saved == before
    marked.scan()
    assert marked[NEW] == SAD and len(marked.saved) == 1


def test_fingerprints_that_cannot_be_saved_are_no_error(library, monkeypatch):
    library.marks.set_favourite([library.beat(OLD)], True)
    before = library.saved
    monkeypatch.setattr("core.files.os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("locked")))
    library.remember()
    assert library.saved == before


@pytest.mark.parametrize("files", [5, [5], [{"drive": "C"}], [
    {"drive": "C", "path": "x", "size": "1", "modified": 1.0, "hash": "a"}]])
def test_broken_file_list_is_reported(library, files):
    library.marks.path.write_text(json.dumps({"x|1|": {"files": files}}), encoding="utf-8")
    with pytest.raises(MarksError, match="not in the expected format"):
        library.marks.load()
