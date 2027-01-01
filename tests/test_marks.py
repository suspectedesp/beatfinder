import json

import pytest

from core.marks import Mark, Marks, MarksError
from tests.test_groups import make

BEAT = make("x 90bpm emin")


@pytest.fixture
def marks(tmp_path):
    return Marks(tmp_path / "marks.json")


def reload(marks):
    fresh = Marks(marks.path)
    fresh.load()
    return fresh


def test_missing_file_means_no_marks_and_creates_nothing(marks):
    marks.load()
    assert marks.get(BEAT) == Mark(False, ())
    assert not marks.path.exists()


def test_marks_survive_a_restart_and_belong_to_every_version(marks):
    marks.set_favourite([BEAT], True)
    marks.set_tag([BEAT], "für Juli", True)
    assert reload(marks).get(make("x 90bpm emin_2", folder="Other")) == Mark(True, ("für Juli",))
    assert "für Juli" in marks.path.read_text(encoding="utf-8")


def test_removing_everything_removes_the_entry(marks):
    for wanted in (True, False):
        marks.set_favourite([BEAT], wanted)
        marks.set_tag([BEAT], "sad", wanted)
    assert json.loads(marks.path.read_text(encoding="utf-8")) == {}
    assert marks.tags() == []


def test_tags_keep_their_first_spelling(marks):
    marks.set_tag([BEAT], "Sad", True)
    marks.set_tag([make("y 90bpm emin")], "  sad ", True)
    marks.set_tag([BEAT], "   ", True)
    assert marks.tags() == ["Sad"]
    assert marks.get(BEAT).tags == marks.get(make("y 90bpm emin")).tags == ("Sad",)


@pytest.mark.parametrize("content, message", [
    ("{", "marks.json has a mistake in line 1, column 2."),
    ("[]", "marks.json is not in the expected format."),
    ('{"x|90|emin": 5}', "marks.json is not in the expected format."),
    ('{"x|90|emin": {"tags": 5}}', "marks.json is not in the expected format."),
    ('{"x|90|emin": {"favourite": "no"}}', "marks.json is not in the expected format."),
])
def test_broken_file_is_never_overwritten(marks, content, message):
    marks.path.write_text(content, encoding="utf-8")
    with pytest.raises(MarksError) as error:
        marks.load()
    assert str(error.value) == message
    with pytest.raises(MarksError):
        marks.set_favourite([BEAT], True)
    assert marks.path.read_text(encoding="utf-8") == content


def test_unreadable_marks_are_not_replaced(marks):
    """Such as on a broken stick. Only a missing file means no marks yet."""
    marks.path.mkdir()
    with pytest.raises(MarksError, match="marks.json cannot be read"):
        marks.load()
    with pytest.raises(MarksError, match="marks.json cannot be read"):
        marks.set_favourite([BEAT], True)


def test_repaired_file_can_be_used_again(marks):
    marks.path.write_text("{", encoding="utf-8")
    with pytest.raises(MarksError):
        marks.load()
    marks.path.write_text("{}", encoding="utf-8-sig")
    marks.load()
    marks.set_favourite([BEAT], True)
    assert reload(marks).get(BEAT).favourite is True


def test_failed_save_changes_nothing(marks, monkeypatch):
    marks.set_favourite([BEAT], True)
    monkeypatch.setattr("core.files.os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("locked")))
    with pytest.raises(MarksError, match="cannot be saved"):
        marks.set_tag([BEAT], "sad", True)
    assert marks.get(BEAT) == Mark(True, ())
    assert reload(marks).get(BEAT) == Mark(True, ())


def test_adding_a_tag_twice_keeps_it(marks):
    marks.set_tag([BEAT], "sad", True)
    marks.set_tag([BEAT], " SAD ", True)
    marks.set_tag([BEAT], " ", True)
    assert marks.get(BEAT).tags == ("sad",)


SAD = {"favourite": True, "tags": ["sad"]}


def store(marks, entries):
    marks.path.write_text(json.dumps(entries), encoding="utf-8")
    marks.load()


@pytest.mark.parametrize("old_entry, beat", [
    ("xbpm140||gmin", make("x BPM 140 gmin")),
    ("xbpm140||gmin", make("x bpm140 gmin")),
    ("x140bpm||gmin", make("x 140-bpm gmin")),
    ("x140bpm||gmin", make("x 140_bpm gmin")),
    ("x||gmin", make("x gmin bpm140")),
    ("x bpm140 gm", make("x bpm140 gm")),
    ("x_2", make("x_2", folder="x bpm140 gmin")),
])
def test_marks_from_before_a_bpm_spelling_was_known_are_kept(marks, old_entry, beat):
    store(marks, {old_entry: SAD})
    marks.carry_over([beat])
    assert marks.get(beat) == reload(marks).get(beat) == Mark(True, ("sad",))
    assert list(json.loads(marks.path.read_text(encoding="utf-8"))) == ["x|140|gmin"]


@pytest.mark.parametrize("old_entry, beat", [
    ("x|140|", make("x 140bpm g#moll")),
    ("x|140|", make("x bpm140 g#moll")),
    ("x|140|", make("x 140bpm g♯min")),
    ("xgmoll|140|", make("x g#moll 140bpm")),
    ("x|140|", make("x_2", folder="x 140bpm g#moll")),
])
@pytest.mark.parametrize("bpm_spellings_known", [{}, {"up_to_date": False}, {"up_to_date": True}])
def test_marks_from_before_a_key_spelling_was_known_are_kept(marks, old_entry, beat, bpm_spellings_known):
    store(marks, {old_entry: SAD | bpm_spellings_known})
    marks.carry_over([beat])
    assert marks.get(beat) == reload(marks).get(beat) == Mark(True, ("sad",))
    assert list(json.loads(marks.path.read_text(encoding="utf-8"))) == ["x|140|g#min"]


@pytest.mark.parametrize("name", ["3 AM 140bpm", "3 AM bpm140"])
def test_marks_saved_when_am_in_a_time_was_a_key_are_kept(marks, name):
    beat = make(name)
    store(marks, {"3|140|amin": SAD | {"spellings": 2}})
    marks.carry_over([beat])
    assert marks.get(beat) == reload(marks).get(beat) == Mark(True, ("sad",))
    assert list(json.loads(marks.path.read_text(encoding="utf-8"))) == ["3am|140|"]


def test_marks_saved_when_a_track_number_was_the_bpm_are_kept(marks):
    beat = make("track 02.140bpm gmin")
    store(marks, {"track|2|gmin": SAD | {"spellings": 3}})
    marks.carry_over([beat])
    assert marks.get(beat) == reload(marks).get(beat) == Mark(True, ("sad",))
    assert list(json.loads(marks.path.read_text(encoding="utf-8"))) == ["track02|140|gmin"]


def test_marks_from_before_both_spellings_were_known_are_kept(marks):
    beat = make("x bpm140 g#moll")
    store(marks, {"x bpm140 g#moll": SAD})
    marks.carry_over([beat])
    assert reload(marks).get(beat) == Mark(True, ("sad",))


def test_marks_shared_by_beats_with_unknown_keys_are_kept_once_for_each_of_them(marks):
    plain, minor, major = beats = [make("x 140bpm"), make("x 140bpm g#moll"), make("x 140bpm C-Dur")]
    store(marks, {"x|140|": SAD | {"up_to_date": True}})
    marks.carry_over(beats)
    assert [reload(marks).get(beat) for beat in beats] == [Mark(True, ("sad",))] * 3
    marks.set_favourite([minor], False)
    marks.set_tag([minor], "sad", False)
    again = reload(marks)
    again.carry_over(beats)
    assert again.get(minor) == Mark()
    assert again.get(plain) == again.get(major) == Mark(True, ("sad",))


def test_carried_over_marks_are_added_to_the_ones_already_there(marks):
    store(marks, {"xbpm140||gmin": SAD, "x|140|gmin": {"favourite": False, "tags": ["Sad", "dark"]}})
    marks.carry_over([make("x bpm140 gmin"), make("x bpm140 gmin_2"), make("x 140bpm gmin")])
    assert marks.get(make("x 140bpm gmin")) == Mark(True, ("dark", "Sad"))


def test_an_entry_shared_by_several_beats_is_kept_for_all_of_them(marks):
    beats = [make("x gmin"), make("x gmin bpm140"), make("x gmin bpm150")]
    store(marks, {"x||gmin": SAD})
    marks.carry_over(beats)
    assert [reload(marks).get(beat) for beat in beats] == [Mark(True, ("sad",))] * 3


def test_removed_marks_do_not_come_back_with_the_next_scan(marks):
    plain, spelled = beats = [make("x gmin"), make("x gmin bpm140")]
    store(marks, {"x||gmin": {"favourite": True}})
    marks.carry_over(beats)
    marks.set_favourite([spelled], False)
    again = reload(marks)
    again.carry_over(beats)
    assert again.get(plain).favourite is True and again.get(spelled) == Mark()


def test_new_marks_are_never_carried_over(marks):
    plain, spelled = beats = [make("x gmin"), make("x gmin bpm140")]
    marks.set_favourite([plain], True)
    again = reload(marks)
    again.carry_over(beats)
    assert again.get(plain).favourite is True and again.get(spelled) == Mark()


def test_marks_wait_for_beats_that_are_not_there(marks):
    entries = {"xbpm140||gmin": SAD, "x|90|emin": SAD}
    store(marks, entries)
    marks.carry_over([BEAT])
    assert json.loads(marks.path.read_text(encoding="utf-8")) == entries
    marks.set_favourite([BEAT], False)
    again = reload(marks)
    again.carry_over([make("x bpm140 gmin")])
    assert again.get(make("x bpm140 gmin")) == Mark(True, ("sad",))


def test_carried_over_marks_are_shown_even_if_they_cannot_be_saved(marks, monkeypatch):
    store(marks, {"xbpm140||gmin": SAD})
    monkeypatch.setattr("core.files.os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("locked")))
    with pytest.raises(MarksError, match="cannot be saved"):
        marks.carry_over([make("x bpm140 gmin")])
    assert marks.get(make("x bpm140 gmin")) == Mark(True, ("sad",))
    assert "xbpm140||gmin" in marks.path.read_text(encoding="utf-8")


def test_broken_file_is_not_touched_by_carrying_over(marks):
    marks.path.write_text("{", encoding="utf-8")
    with pytest.raises(MarksError):
        marks.load()
    marks.carry_over([make("x bpm140 gmin")])
    assert marks.path.read_text(encoding="utf-8") == "{"


def test_marks_of_a_beat_with_a_decimal_bpm_keep_their_entry(marks):
    beat = make("x 92.5bpm gmin")
    store(marks, {"x|92|gmin": SAD})
    marks.carry_over([beat])
    assert marks.get(beat) == Mark(True, ("sad",))
    assert list(json.loads(marks.path.read_text(encoding="utf-8"))) == ["x|92|gmin"]


def test_marks_of_a_beat_with_an_umlaut_keep_their_entry(marks):
    beat = make("Märchen 140bpm gmin")
    store(marks, {"märchen|140|gmin": SAD})
    marks.carry_over([beat])
    assert marks.get(beat) == Mark(True, ("sad",))
    assert list(json.loads(marks.path.read_text(encoding="utf-8"))) == ["märchen|140|gmin"]


OTHER = make("y 100bpm gmin")
THIRD = make("z 110bpm amin")


@pytest.fixture
def writes(monkeypatch):
    """How often marks.json was written."""
    from core import marks as marks_module

    done, write = [], marks_module._write
    monkeypatch.setattr(marks_module, "_write", lambda path, marks: (done.append(1), write(path, marks)))
    return done


def test_a_star_for_several_beats_is_set_and_removed_in_one_write(marks, writes):
    beats = [BEAT, OTHER, THIRD]
    marks.set_favourite([OTHER], True)
    writes.clear()
    marks.set_favourite(beats, True)
    assert [reload(marks).get(beat).favourite for beat in beats] == [True] * 3 and len(writes) == 1
    marks.set_favourite(beats, False)
    assert json.loads(marks.path.read_text(encoding="utf-8")) == {} and len(writes) == 2


def test_two_versions_of_one_beat_count_once(marks):
    versions = [BEAT, make("x 90bpm emin_2")]
    marks.set_tag(versions, "sad", True)
    marks.set_favourite(versions, True)
    assert marks.get(BEAT) == Mark(True, ("sad",))


def test_a_tag_for_several_beats_keeps_other_tags_and_its_spelling(marks, writes):
    marks.set_tag([BEAT], "Sad", True)
    marks.set_tag([OTHER], "dark", True)
    writes.clear()
    marks.set_tag([BEAT, OTHER], " sad ", True)
    assert [marks.get(beat).tags for beat in (BEAT, OTHER)] == [("Sad",), ("dark", "Sad")]
    marks.set_tag([BEAT, OTHER], "SAD", False)
    assert [marks.get(beat).tags for beat in (BEAT, OTHER)] == [(), ("dark",)]
    assert len(writes) == 2


def test_nothing_to_change_writes_nothing(marks, writes):
    marks.set_favourite([BEAT], False)
    marks.set_tag([BEAT], "sad", False)
    marks.set_tag([BEAT], "  ", True)
    assert writes == []


def test_failed_save_changes_none_of_several_beats(marks, monkeypatch):
    marks.set_tag([BEAT], "sad", True)
    monkeypatch.setattr("core.files.os.replace", lambda *_: (_ for _ in ()).throw(PermissionError("locked")))
    for change in (lambda: marks.set_favourite([BEAT, OTHER], True), lambda: marks.set_tag([BEAT, OTHER], "new", True)):
        with pytest.raises(MarksError, match="cannot be saved"):
            change()
    assert [marks.get(beat) for beat in (BEAT, OTHER)] == [Mark(False, ("sad",)), Mark()]
