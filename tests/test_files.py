import pytest

from core.files import replace_text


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
