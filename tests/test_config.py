import json

import pytest

from core.config import ConfigError, load_config, remember_beats_folder, remember_updates

DEFAULTS = {
    "beats_folder": "",
    "beats_drive": "",
    "check_for_updates": "",
    "search_folders": [],
    "exclude_folders": ["Backup", "Samples", "Stem*", "Vocal Stems", "Recorded"],
    "extensions": ["mp3", "wav", "flac", "ogg"],
}


def test_accepts_utf8_bom(tmp_path):
    path = tmp_path / "config.json"
    path.write_text(json.dumps({"search_folders": ["Größe"]}), encoding="utf-8-sig")
    assert load_config(path).search_folders == ["Größe"]


def test_missing_file_creates_default(tmp_path):
    path = tmp_path / "config.json"
    config = load_config(path)
    assert json.loads(path.read_text(encoding="utf-8")) == DEFAULTS
    assert config.exclude_folders == DEFAULTS["exclude_folders"]


def test_broken_json_names_line_and_keeps_file(tmp_path):
    path = tmp_path / "config.json"
    broken = '{\n  "search_folders": ["Beats"],\n  "extensions" ["mp3"]\n}\n'
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(ConfigError, match="line 3"):
        load_config(path)
    assert path.read_text(encoding="utf-8") == broken


def test_missing_key_uses_default(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"search_folders": ["Loops"]}', encoding="utf-8")
    config = load_config(path)
    assert config.search_folders == ["Loops"]
    assert config.exclude_folders == DEFAULTS["exclude_folders"]
    assert config.extensions == DEFAULTS["extensions"]


@pytest.mark.parametrize("content", ['["Beats"]', '{"search_folders": "Beats"}', '{"extensions": [1]}', '{"beats_folder": ["F:/"]}'])
def test_wrong_structure_is_a_config_error(tmp_path, content):
    path = tmp_path / "config.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)


def test_non_utf8_file_is_a_config_error(tmp_path):
    path = tmp_path / "config.json"
    path.write_bytes('{"search_folders": ["Größe"]}'.encode("latin-1"))
    with pytest.raises(ConfigError):
        load_config(path)


def test_extensions_accept_dot_and_uppercase(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"extensions": [".MP3", "wav"]}', encoding="utf-8")
    assert load_config(path).extensions == ["mp3", "wav"]


def test_remembering_the_folder_keeps_the_other_settings(tmp_path):
    path = tmp_path / "config.json"
    path.write_text('{"search_folders": ["Größe"], "note": "mine"}', encoding="utf-8")
    remember_beats_folder(path, tmp_path / "Beats", "1234-ABCD")
    config = load_config(path)
    assert (config.beats_folder, config.beats_drive) == ((tmp_path / "Beats").as_posix(), "1234-ABCD")
    assert config.search_folders == ["Größe"]
    assert json.loads(path.read_text(encoding="utf-8"))["note"] == "mine"


def test_remembering_the_folder_never_overwrites_a_broken_file(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ConfigError):
        remember_beats_folder(path, tmp_path, "")
    assert path.read_text(encoding="utf-8") == "{"


def test_folder_without_write_access_is_a_config_error(tmp_path):
    with pytest.raises(ConfigError, match="Move Beatfinder"):
        load_config(tmp_path / "missing" / "config.json")


@pytest.mark.parametrize("content, expected", [
    ("{}", ""), ('{"check_for_updates": "yes"}', "yes"), ('{"check_for_updates": "no"}', "no"),
    ('{"check_for_updates": ""}', ""), ('{"check_for_updates": "always"}', "no"), ('{"check_for_updates": "YES"}', "no"),
])
def test_only_a_clear_yes_allows_updates(tmp_path, content, expected):
    path = tmp_path / "config.json"
    path.write_text(content, encoding="utf-8")
    assert load_config(path).check_for_updates == expected


@pytest.mark.parametrize("allowed, expected", [(True, "yes"), (False, "no")])
def test_remembering_the_answer_keeps_the_other_settings(tmp_path, allowed, expected):
    path = tmp_path / "config.json"
    path.write_text('{"beats_folder": "F:/Beats", "note": "mine"}', encoding="utf-8")
    remember_updates(path, allowed)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert (data["check_for_updates"], data["beats_folder"], data["note"]) == (expected, "F:/Beats", "mine")


@pytest.mark.parametrize("step", ["fsync", "replace"])
def test_interrupted_save_keeps_the_old_file_and_the_next_one_works(tmp_path, monkeypatch, step):
    def fail(*_):
        raise OSError(28, "No space left on device")

    path = tmp_path / "config.json"
    remember_beats_folder(path, tmp_path / "Old", "1234-ABCD")
    before = path.read_bytes()
    with monkeypatch.context() as patch:
        patch.setattr(f"os.{step}", fail)
        with pytest.raises(ConfigError, match="Move Beatfinder"):
            remember_beats_folder(path, tmp_path / "New", "")
    assert path.read_bytes() == before
    assert (tmp_path / "config.json.tmp").exists()
    assert load_config(path).beats_folder == (tmp_path / "Old").as_posix()
    remember_beats_folder(path, tmp_path / "New", "")
    assert load_config(path).beats_folder == (tmp_path / "New").as_posix()
    assert not (tmp_path / "config.json.tmp").exists()
