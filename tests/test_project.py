import os
from pathlib import Path

import pytest

from core.parser import parse_name
from core.project import belonging, newest_project
from core.scanner import Beat

NOW = 1798455600


def make(folder, stem):
    return Beat(folder / f"{stem}.mp3", stem, "Beats", *parse_name(stem))


def save(folder, *names):
    """Every file is one minute newer than the one before."""
    for minute, name in enumerate(names):
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).touch()
        os.utime(folder / name, (NOW + minute * 60,) * 2)


def newest(folder, stem, alone):
    found = newest_project(make(folder, stem), alone)
    return found and found.name


def test_only_beat_in_the_folder_gets_the_newest_project_whatever_its_name(tmp_path):
    save(tmp_path, "night 140bpm gmin.flp", "something else.flp")
    assert newest(tmp_path, "night 140bpm gmin", alone=True) == "something else.flp"


def test_between_other_beats_only_matching_names_count_newest_first(tmp_path):
    save(tmp_path, "night 140bpm gmin.flp", "night_2.flp", "day 90bpm.flp")
    assert newest(tmp_path, "night 140bpm gmin", alone=False) == "night_2.flp"


def test_between_other_beats_without_a_matching_name_there_is_no_project(tmp_path):
    save(tmp_path, "day 90bpm.flp")
    assert newest(tmp_path, "night 140bpm gmin", alone=False) is None


@pytest.mark.parametrize("project, stem, expected", [
    ("Gameboy_2.flp", "Gameboy 160bpm bmin", True),
    ("Gameboy 160bpm.flp", "Gameboy 160bpm bmin_3", True),
    ("gameboy bmin.flp", "Gameboy 160bpm bmin", True),
    ("night 150bpm.flp", "night 140bpm gmin", False),
    ("night 140bpm fmin.flp", "night 140bpm gmin", False),
    ("night drive 140bpm gmin.flp", "night 140bpm gmin", False),
])
def test_which_project_belongs_to_a_beat_between_others(project, stem, expected):
    assert belonging([project], make(Path("x"), stem), alone=False) == ([project] if expected else [])


def test_bpm_and_key_from_the_folder_name_count_for_the_beat():
    beat = Beat(Path("night 140bpm gmin/night.mp3"), "night", "night 140bpm gmin", 140, "gmin")
    assert belonging(["night 140bpm.flp", "night 150bpm.flp"], beat, alone=False) == ["night 140bpm.flp"]


def test_extension_in_capitals_counts(tmp_path):
    save(tmp_path, "night.FLP")
    assert newest(tmp_path, "night 140bpm gmin", alone=True) == "night.FLP"


@pytest.mark.parametrize("alone", [True, False])
def test_hidden_macos_file_is_never_the_newest_project(tmp_path, alone):
    save(tmp_path, "night 140bpm.flp", "._night 140bpm.flp")
    assert newest(tmp_path, "night 140bpm gmin", alone) == "night 140bpm.flp"


def test_only_projects_directly_in_the_folder_count(tmp_path):
    save(tmp_path, "Backup/night 140bpm gmin.flp", "night.flp.zip")
    (tmp_path / "folder.flp").mkdir()
    assert newest(tmp_path, "night 140bpm gmin", alone=True) is None


def test_folder_that_is_gone_has_no_project(tmp_path):
    assert newest(tmp_path / "gone", "night 140bpm gmin", alone=True) is None


def test_project_that_cannot_be_read_is_skipped(tmp_path, monkeypatch):
    save(tmp_path, "readable.flp", "damaged.flp")
    stat = Path.stat

    def failing(path, **options):
        if path.name == "damaged.flp":
            raise OSError(1392, "The file is damaged")
        return stat(path, **options)

    monkeypatch.setattr(Path, "stat", failing)
    assert newest(tmp_path, "night 140bpm gmin", alone=True) == "readable.flp"
