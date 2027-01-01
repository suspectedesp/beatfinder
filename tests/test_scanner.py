import os
import sys

import pytest

from core.config import Config
from core.scanner import Beat, ScanError, is_excluded, is_short, is_side_folder, is_stem_file, scan

NOW = 1798455600
MINUTE = 60
DAY = 24 * 60 * MINUTE


def make_config(folders=("Beats",), exclude=(), extensions=("mp3", "wav", "flac", "ogg")):
    return Config(search_folders=list(folders), exclude_folders=list(exclude), extensions=list(extensions))


def touch(root, *paths):
    for path in paths:
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.touch()


def touch_at(root, modified, *paths):
    touch(root, *paths)
    for path in paths:
        os.utime(root / path, (modified, modified))


def listed(root, **config):
    return [beat.path.relative_to(root).as_posix() for beat in scan(root, make_config(**config)).beats]


def names(result):
    return [beat.name for beat in result.beats]


def test_beat_fields(tmp_path):
    path = "Beats/FL 25.2 Beats/perimeter 93bpm emin/rappen auf perimeter.mp3"
    touch(tmp_path, path)
    os.utime(tmp_path / path, (1000, 1000))
    assert scan(tmp_path, make_config()).beats == [Beat(
        path=tmp_path / "Beats/FL 25.2 Beats/perimeter 93bpm emin/rappen auf perimeter.mp3",
        name="rappen auf perimeter",
        folder="Beats/FL 25.2 Beats/perimeter 93bpm emin",
        bpm=93,
        key="emin",
        modified=1000.0,
    )]


def test_beat_knows_its_file_size(tmp_path):
    touch(tmp_path, "Beats/x.mp3")
    (tmp_path / "Beats/x.mp3").write_bytes(b"12345")
    assert scan(tmp_path, make_config()).beats[0].size == 5


def test_excludes_folder_at_any_depth(tmp_path):
    touch(tmp_path, "Beats/a/b/.SCRAPBOOK/x 90bpm emin.mp3", "Beats/a/b/y.mp3")
    assert names(scan(tmp_path, make_config(exclude=[".scrapbook"]))) == ["y"]


def test_fl_25_excluded_but_fl_25_2_found(tmp_path):
    touch(tmp_path, "Beats/FL 25 Beats/old.mp3", "Beats/FL 25.2 Beats/new.mp3")
    assert names(scan(tmp_path, make_config(exclude=["FL25 Beats"]))) == ["new"]


def test_search_folder_itself_is_never_excluded(tmp_path):
    touch(tmp_path, "Audio/x.mp3")
    assert names(scan(tmp_path, make_config(["Audio"], ["Audio"]))) == ["x"]


def test_only_audio_files(tmp_path):
    touch(tmp_path, "Beats/a.flp", "Beats/b.txt", "Beats/c.MP3", "Beats/mp3")
    assert names(scan(tmp_path, make_config())) == ["c"]


def test_folder_named_like_audio_file_is_not_a_beat(tmp_path):
    (tmp_path / "Beats/bittersweet.wav").mkdir(parents=True)
    assert scan(tmp_path, make_config()).beats == []


def test_missing_search_folder_is_reported(tmp_path):
    touch(tmp_path, "Beats/x.mp3")
    result = scan(tmp_path, make_config(["Beats", "Collabs"]))
    assert result.missing_folders == ["Collabs"]
    assert names(result) == ["x"]


def test_search_folder_outside_the_beat_folder_is_an_error(tmp_path):
    touch(tmp_path, "stick/Beats/x.mp3", "other/y.mp3")
    outside = (tmp_path / "other").as_posix()
    with pytest.raises(ScanError) as error:
        scan(tmp_path / "stick", make_config(["Beats", outside]))
    assert str(error.value) == f'"{outside}" in search_folders is not inside the beat folder.'


def test_full_path_inside_the_beat_folder_is_searched(tmp_path):
    touch(tmp_path, "Beats/x.mp3")
    assert listed(tmp_path, folders=[(tmp_path / "Beats").as_posix()]) == ["Beats/x.mp3"]


def before_listing(monkeypatch, folder, action):
    """Runs the action right before the scan lists this folder."""
    scandir = os.scandir

    def list_folder(path):
        if os.fspath(path) == str(folder):
            action()
        return scandir(path)

    monkeypatch.setattr(os, "scandir", list_folder)


def deny(monkeypatch, folder):
    def refuse():
        raise PermissionError(13, "Access is denied", str(folder))

    before_listing(monkeypatch, folder, refuse)


def test_unreadable_folder_is_reported_and_the_other_beats_are_listed(tmp_path, monkeypatch):
    touch(tmp_path, "Beats/a/a.mp3", "Beats/b/b.mp3", "Beats/c/c.mp3")
    deny(monkeypatch, tmp_path / "Beats/b")
    result = scan(tmp_path, make_config())
    assert result.unreadable_folders == [tmp_path / "Beats/b"]
    assert names(result) == ["a", "c"]


def test_folder_that_disappears_during_the_scan_is_reported(tmp_path, monkeypatch):
    touch(tmp_path, "Beats/a/a.mp3", "Beats/b/b.mp3")
    before_listing(monkeypatch, tmp_path / "Beats/b", lambda: (tmp_path / "Beats/b").rename(tmp_path / "gone"))
    result = scan(tmp_path, make_config())
    assert result.unreadable_folders == [tmp_path / "Beats/b"]
    assert names(result) == ["a"]


def test_unreadable_folder_inside_two_search_folders_is_reported_once(tmp_path, monkeypatch):
    touch(tmp_path, "Beats/Trap/b/b.mp3")
    deny(monkeypatch, tmp_path / "Beats/Trap/b")
    assert scan(tmp_path, make_config(["Beats", "Beats/Trap"])).unreadable_folders == [tmp_path / "Beats/Trap/b"]


def test_excluded_folder_is_not_reported_as_unreadable(tmp_path, monkeypatch):
    touch(tmp_path, "Beats/x.mp3", "Beats/Backup/old.mp3")
    deny(monkeypatch, tmp_path / "Beats/Backup")
    assert scan(tmp_path, make_config(exclude=["Backup"])).unreadable_folders == []


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has these links")
def test_locked_windows_link_is_not_reported_as_unreadable(tmp_path, monkeypatch):
    import _winapi

    touch(tmp_path, "Documents/x.mp3", "Music/y.mp3")
    link = tmp_path / "Documents/My Music"
    _winapi.CreateJunction(str(tmp_path / "Music"), str(link))
    deny(monkeypatch, link)
    result = scan(tmp_path, make_config(["Documents"]))
    assert result.unreadable_folders == []
    assert names(result) == ["x"]


def test_no_search_folders_means_everything(tmp_path):
    touch(tmp_path, "top.mp3", "Trap/x.mp3", "Trap/Backup/old.mp3")
    result = scan(tmp_path, make_config([], ["Backup"]))
    assert [(beat.name, beat.folder) for beat in result.beats] == [("top", ""), ("x", "Trap")]
    assert result.missing_folders == []


def test_windows_folders_on_a_drive_are_always_skipped(tmp_path):
    touch(tmp_path, "$RECYCLE.BIN/S-1-5/$R1.mp3", "System Volume Information/x.mp3", "y.mp3")
    assert names(scan(tmp_path, make_config([]))) == ["y"]


def test_sorted_by_name_ignoring_case(tmp_path):
    touch(tmp_path, "Beats/b.mp3", "Beats/C.mp3", "Beats/z/A.mp3")
    assert names(scan(tmp_path, make_config())) == ["A", "b", "C"]


@pytest.mark.parametrize("name, patterns, expected", [
    ("!STEMS LONG GONE", ["Stem*"], True),
    ("!STEM", ["Stem*"], True),
    ("stems", ["Stem*"], True),
    ("Vocal Stems", ["Stem*"], False),
    ("FL 25.2 Beats", ["FL25 Beats"], False),
    ("Beats", ["*", "!!!", ""], False),
    ("...", ["!!!"], False),
])
def test_is_excluded(name, patterns, expected):
    assert is_excluded(name, patterns) is expected


def test_excluded_folders_still_tell_umlauts_apart():
    assert is_excluded("Märchen", ["märchen"])
    assert not is_excluded("Märchen", ["Marchen"])


@pytest.mark.parametrize("stem, expected", [
    ("Destiny_SHORT", True),
    ("Destiny SHORT 2", True),
    ("Destiny_SHORT_2", True),
    ("SHORT TEMPER 140bpm", False),
    ("LIFE IS SHORT 140bpm gmin", False),
    ("LIFE IS SHORT 140", False),
    ("Destiny_SHORT 140bpm gmin", False),
    ("short story 90bpm", False),
    ("Short 90bpm", False),
    ("SHORTY 90bpm", False),
])
def test_is_short(stem, expected):
    assert is_short(stem) is expected


def test_shorts_are_skipped(tmp_path):
    touch(tmp_path, "Beats/Destiny_SHORT.mp3", "Beats/Destiny.mp3")
    assert names(scan(tmp_path, make_config())) == ["Destiny"]


@pytest.mark.parametrize("name, expected", [
    ("Audio", True),
    ("audio_2", True),
    ("!Audio", True),
    ("Backup", True),
    ("Backups", True),
    ("_Backup", True),
    ("Backup v2", True),
    ("Backup 2026-12-29", True),
    ("night Backup", True),
    ("Stems", True),
    ("STEM", True),
    ("Drum Stems", True),
    ("night_drive_stems", True),
    ("Vocal Stems 2", True),
    ("Audio Dope 140bpm", False),
    ("3D Audio", False),
    ("Audiomack", False),
    ("Audio Files", False),
    ("Backup Plan 140bpm gmin", False),
    ("Backup 140bpm gmin", False),
    ("Systems", False),
    ("Brainstem", False),
    ("DrumStems", False),
])
def test_is_side_folder(name, expected):
    assert is_side_folder(name) is expected


@pytest.mark.parametrize("stem, expected", [
    ("night 140bpm stems", True),
    ("night 140bpm gmin_STEMS", True),
    ("night 140bpm gmin (Stems)", True),
    ("night 140bpm stem 3", True),
    ("night 140bpm stems v2", True),
    ("stems", True),
    ("night 140bpm gmin", False),
    ("Stem Player 140bpm gmin", False),
    ("stems 140bpm gmin", False),
    ("Brainstem", False),
    ("night audio", False),
    ("night backup", False),
])
def test_is_stem_file(stem, expected):
    assert is_stem_file(stem) is expected


def test_side_folders_are_skipped_without_any_setting(tmp_path):
    touch(tmp_path, "Beats/x.mp3", "Beats/a/Audio/kick.wav", "Beats/a/Backups/old.mp3", "Beats/a/Drum Stems/hat.wav")
    result = scan(tmp_path, make_config(exclude=[]))
    assert names(result) == [beat.name for beat in result.found] == ["x"]


def test_beats_in_folders_named_like_a_title_are_listed(tmp_path):
    touch(tmp_path, "Beats/Backup Plan 140bpm gmin/a.mp3", "Beats/Audio Dope 140bpm/b.mp3")
    assert names(scan(tmp_path, make_config())) == ["a", "b"]


def test_stem_files_do_not_count_as_beats(tmp_path):
    touch(tmp_path, "Beats/night 140bpm gmin.mp3", "Beats/night 140bpm gmin stems.wav")
    result = scan(tmp_path, make_config())
    assert names(result) == [beat.name for beat in result.found] == ["night 140bpm gmin"]


def test_side_folder_can_be_a_search_folder(tmp_path):
    touch(tmp_path, "Audio/x.mp3", "Audio/Backup/old.mp3")
    assert listed(tmp_path, folders=["Audio"]) == ["Audio/x.mp3"]


def test_side_folder_can_be_the_beat_folder(tmp_path):
    touch(tmp_path, "Audio/x.mp3", "Audio/Backup/old.mp3")
    assert listed(tmp_path / "Audio", folders=[]) == ["x.mp3"]


def test_projects_in_side_folders_are_skipped(tmp_path):
    touch(tmp_path, "Beats/a/x.flp", "Beats/a/Backups/old.flp")
    assert scan(tmp_path, make_config()).projects == {tmp_path / "Beats/a": ["x.flp"]}


@pytest.mark.parametrize("extensions, winner", [(["mp3", "wav"], ".mp3"), (["wav", "mp3"], ".wav")])
def test_first_configured_format_wins(tmp_path, extensions, winner):
    touch(tmp_path, "Beats/x 90bpm.mp3", "Beats/X 90bpm.wav")
    assert [beat.path.suffix for beat in scan(tmp_path, make_config(extensions=extensions)).beats] == [winner]


def test_same_name_and_date_in_two_folders_lists_the_first_path(tmp_path):
    touch_at(tmp_path, NOW, "Beats/b/x.mp3", "Beats/a/x.mp3", "Beats/b/x_2.mp3")
    assert listed(tmp_path) == ["Beats/a/x.mp3", "Beats/b/x_2.mp3"]


@pytest.mark.parametrize("age", [30 * DAY, 5 * MINUTE])
def test_same_name_in_two_folders_lists_the_newest(tmp_path, age):
    touch_at(tmp_path, NOW - age, "Beats/x 140bpm gmin/x 140bpm gmin.mp3")
    touch_at(tmp_path, NOW, "Collabs/x 140bpm gmin.mp3")
    beats = scan(tmp_path, make_config(["Beats", "Collabs"])).beats
    assert [(beat.folder, beat.modified) for beat in beats] == [("Collabs", NOW)]


def test_found_still_has_the_beats_that_are_hidden_as_duplicates(tmp_path):
    touch_at(tmp_path, NOW - DAY, "Beats/X/alpha 140bpm gmin.mp3", "Beats/X/bravo 90bpm amin.mp3")
    touch_at(tmp_path, NOW, "Beats/Y/alpha 140bpm gmin.mp3")
    result = scan(tmp_path, make_config())
    in_x = [[beat.name for beat in beats if beat.path.parent.name == "X"] for beats in (result.beats, result.found)]
    assert in_x[0] == ["bravo 90bpm amin"]
    assert sorted(in_x[1]) == ["alpha 140bpm gmin", "bravo 90bpm amin"]


@pytest.mark.parametrize("mp3_age, winner", [
    (30 * DAY, "wav"),
    (11 * MINUTE, "wav"),
    (10 * MINUTE, "mp3"),
    (-10 * MINUTE, "mp3"),
])
def test_mp3_wins_over_wav_unless_it_is_clearly_older(tmp_path, mp3_age, winner):
    touch_at(tmp_path, NOW - mp3_age, "Beats/y 140bpm gmin.mp3")
    touch_at(tmp_path, NOW, "Beats/y 140bpm gmin.wav")
    assert listed(tmp_path) == [f"Beats/y 140bpm gmin.{winner}"]


def test_new_export_as_mp3_and_wav_wins_over_an_old_mp3(tmp_path):
    touch_at(tmp_path, NOW - 30 * DAY, "Beats/x.mp3")
    touch_at(tmp_path, NOW - MINUTE, "Collabs/x.mp3")
    touch_at(tmp_path, NOW, "Collabs/x.wav")
    assert listed(tmp_path, folders=["Beats", "Collabs"]) == ["Collabs/x.mp3"]


def test_hidden_macos_files_are_skipped(tmp_path):
    touch(tmp_path, "Beats/night 140bpm.mp3", "Beats/._night 140bpm.mp3", "Beats/night 140bpm.flp", "Beats/._night 140bpm.flp")
    result = scan(tmp_path, make_config())
    assert names(result) == [beat.name for beat in result.found] == ["night 140bpm"]
    assert result.projects == {tmp_path / "Beats": ["night 140bpm.flp"]}


def test_other_files_that_start_with_a_dot_are_listed(tmp_path):
    touch(tmp_path, "Beats/.night 140bpm.mp3")
    assert names(scan(tmp_path, make_config())) == [".night 140bpm"]


def test_projects_are_listed_per_folder(tmp_path):
    touch(tmp_path, "Beats/a/x 90bpm.mp3", "Beats/a/x.flp", "Beats/a/y.FLP", "Beats/a/z.flp.txt", "Beats/b/z.mp3",
          "Beats/Backup/old.flp")
    assert scan(tmp_path, make_config(exclude=["Backup"])).projects == {tmp_path / "Beats/a": ["x.flp", "y.FLP"]}
