import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

from core.files import replace_text, save_package


def test_a_new_file_is_created(tmp_path):
    replace_text(tmp_path / "x.json", "Größe\n")
    assert (tmp_path / "x.json").read_text(encoding="utf-8") == "Größe\n"
    assert [file.name for file in tmp_path.iterdir()] == ["x.json"]


def test_an_old_file_is_replaced(tmp_path):
    (tmp_path / "x.json").write_text("a longer old text", encoding="utf-8")
    replace_text(tmp_path / "x.json", "new")
    assert (tmp_path / "x.json").read_text(encoding="utf-8") == "new"
    assert [file.name for file in tmp_path.iterdir()] == ["x.json"]


def test_a_failed_save_is_an_os_error(tmp_path):
    with pytest.raises(OSError):
        replace_text(tmp_path / "missing" / "x.json", "new")


@pytest.fixture
def beats(tmp_path):
    files = [tmp_path / "one/night 140bpm.mp3", tmp_path / "two/deeper/Märchen f♯min.wav"]
    for file in files:
        file.parent.mkdir(parents=True)
        file.write_bytes(file.name.encode() * 1000)
    return files


def contents(target):
    with zipfile.ZipFile(target) as package:
        assert package.testzip() is None
        return {name: package.read(name) for name in package.namelist()}


def test_contains_exactly_the_files_without_folders(tmp_path, beats):
    (tmp_path / "one/night 140bpm.flp").touch()
    save_package(tmp_path / "Beats.zip", beats)
    assert contents(tmp_path / "Beats.zip") == {file.name: file.read_bytes() for file in beats}
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.parametrize("modified, stored", [(0, 1980), (-1e9, 1980), (1e10, 2107), (1e11, 2107)])  # 1970, 1938, 2286, 5138
def test_dates_a_zip_cannot_store_do_not_matter(tmp_path, beats, modified, stored):
    os.utime(beats[0], (modified, modified))
    save_package(tmp_path / "Beats.zip", beats)
    assert contents(tmp_path / "Beats.zip") == {file.name: file.read_bytes() for file in beats}
    with zipfile.ZipFile(tmp_path / "Beats.zip") as package:
        assert package.infolist()[0].date_time[0] == stored


def test_keeps_the_date_of_a_beat(tmp_path, beats):
    os.utime(beats[0], (1e9, 1e9))
    save_package(tmp_path / "Beats.zip", beats)
    with zipfile.ZipFile(tmp_path / "Beats.zip") as package:
        assert package.infolist()[0].date_time == time.localtime(1e9)[:6]


def test_error_leaves_no_unfinished_file_and_keeps_the_old_zip(tmp_path, beats):
    target = tmp_path / "Beats.zip"
    target.write_bytes(b"old")
    with pytest.raises(FileNotFoundError):
        save_package(target, [*beats, tmp_path / "missing.mp3"])
    assert target.read_bytes() == b"old"
    assert not list(tmp_path.glob("*.tmp"))


def test_existing_zip_is_replaced(tmp_path, beats):
    target = tmp_path / "Beats.zip"
    target.write_bytes(b"old")
    save_package(target, beats[:1])
    assert list(contents(target)) == ["night 140bpm.mp3"]


def test_two_programs_can_save_the_same_zip_at_once(tmp_path, beats, monkeypatch):
    """Beatfinder can be started again while it still saves one without its window, and it suggests the same name."""
    target, copy, others = tmp_path / "Beats.zip", shutil.copyfileobj, []
    code = "import sys; from pathlib import Path; from core.files import save_package; save_package(Path(sys.argv[1]), [Path(sys.argv[2])])"

    def copy_while_another_one_saves(source, package, chunk):
        copy(source, package, chunk)
        if not others:
            others.append(subprocess.run([sys.executable, "-c", code, target, beats[1]], cwd=Path(__file__).parents[1]).returncode)
            others.append(list(contents(target)))

    monkeypatch.setattr(shutil, "copyfileobj", copy_while_another_one_saves)
    save_package(target, beats)
    assert others == [0, [beats[1].name]]
    assert contents(target) == {file.name: file.read_bytes() for file in beats}
    assert not list(tmp_path.glob("*.tmp"))
