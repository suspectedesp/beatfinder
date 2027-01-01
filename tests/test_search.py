import unicodedata
from pathlib import Path

import pytest

from core.marks import Marks
from core.parser import parse_name
from core.scanner import Beat
from core.search import Query, parse_bpm_input, parse_bpm_range, search


def make_beats(*stems):
    return [Beat(Path(f"{stem}.mp3"), stem, "Beats", *parse_name(stem)) for stem in stems]


def found(beats, name="", bpm=None, key=None):
    return [beat.name for beat in search(beats, Query(name, bpm, key), Marks(Path("none")))]


@pytest.mark.parametrize("text, expected", [
    ("", None), ("  ", None), ("140", (140, 140)), (" 140 ", (140, 140)), ("130-150", (130, 150)),
    ("130 – 150", (130, 150)), ("150-130", (130, 150)),
])
def test_parse_bpm_input(text, expected):
    assert parse_bpm_input(text) == expected


@pytest.mark.parametrize("text", ["abc", "130-", "-", "1-2-3"])
def test_invalid_bpm_input(text):
    with pytest.raises(ValueError):
        parse_bpm_input(text)


@pytest.mark.parametrize("first, last, expected", [
    ("", "", None), ("140", "", (140, 140)), ("130", "150", (130, 150)), ("150", " 130 ", (130, 150)),
    ("", "150", (0, 150)), ("130-150", "", (130, 150)),
])
def test_parse_bpm_range(first, last, expected):
    assert parse_bpm_range(first, last) == expected


@pytest.mark.parametrize("first, last", [("130", "abc"), ("x", "150"), ("130-140", "150"), ("130", "140-150")])
def test_invalid_bpm_range(first, last):
    with pytest.raises(ValueError):
        parse_bpm_range(first, last)


@pytest.mark.parametrize("first, last, expected", [
    ("92.5", "", (92, 92)), ("92,5", "", (92, 92)), ("", "92.5", (0, 92)), ("", "92,5", (0, 92)),
    ("92.5", "100", (92, 100)), ("90", "92,5", (90, 92)), ("92.5-100", "", (92, 100)),
])
def test_decimals_are_accepted(first, last, expected):
    assert parse_bpm_range(first, last) == expected


@pytest.mark.parametrize("text", ["92.", ".5", "92.5.1", "92,", ","])
def test_incomplete_decimals_are_invalid(text):
    with pytest.raises(ValueError):
        parse_bpm_input(text)


def test_beat_with_decimal_bpm_is_found_with_and_without_decimals():
    beats = make_beats("x 92.5bpm gmin", "y 93bpm gmin")
    for text in ("92", "92.5", "92,5"):
        assert found(beats, bpm=parse_bpm_input(text)) == ["x 92.5bpm gmin"]


@pytest.mark.parametrize("name", ["was", "WAS", "wasgeht", "geht was"])
def test_name_search(name):
    beats = make_beats("was geht 140bpm gmin", "Gameboy 160bpm bmin")
    assert found(beats, name) == ["was geht 140bpm gmin"]


def test_every_word_must_match():
    assert found(make_beats("was geht 140bpm gmin"), "was gameboy") == []


def test_name_search_ignores_apostrophe():
    beats = make_beats("pi'erre type beat 165bpm fmin")
    assert found(beats, "pierre") == ["pi'erre type beat 165bpm fmin"]


@pytest.mark.parametrize("name, words", [
    ("Märchen 140bpm gmin", ["märchen", "marchen", "maerchen", "MÄRCHEN"]),
    ("Marchen 140bpm", ["märchen"]),
    ("Maerchen 140bpm", ["märchen"]),
    ("Schöne Übung 90bpm", ["schone ubung", "schoene uebung", "schöne", "schoneubung"]),
    ("Café 100bpm", ["cafe", "café"]),
    ("Straße 90bpm", ["strasse", "straße"]),
    (unicodedata.normalize("NFD", "Märchen 140bpm"), ["marchen", "maerchen", "märchen"]),
])
def test_names_are_found_without_umlauts_and_accents(name, words):
    for word in words:
        assert found(make_beats(name, "Gameboy 160bpm bmin"), word) == [name]


def test_bpm_range_includes_both_ends():
    beats = make_beats("a 129bpm", "b 130bpm", "c 150bpm", "d 151bpm")
    assert found(beats, bpm=(130, 150)) == ["b 130bpm", "c 150bpm"]


def test_bpm_and_key_must_both_match():
    beats = make_beats("a 140bpm gmin", "b 140bpm fmin", "c 90bpm gmin")
    assert found(beats, bpm=(140, 140), key="gmin") == ["a 140bpm gmin"]


def test_beat_without_values_only_matches_by_name():
    beats = make_beats("Euro Million")
    assert found(beats, "euro") == ["Euro Million"]
    assert found(beats, "euro", bpm=(1, 999)) == []
    assert found(beats, "euro", key="gmin") == []


@pytest.mark.parametrize("name", ["", "  ", "!!!"])
def test_empty_query_finds_everything(name):
    assert Query(name, None, None).is_empty is True
    assert found(make_beats("a 140bpm gmin"), name) == ["a 140bpm gmin"]


def test_symbols_beside_other_filters_are_ignored():
    assert Query("!!!", (140, 140), None).is_empty is False
    assert found(make_beats("a 140bpm gmin"), "!!!", bpm=(140, 140)) == ["a 140bpm gmin"]


@pytest.fixture
def tagged(tmp_path):
    marks = Marks(tmp_path / "marks.json")
    beats = make_beats("free 90bpm", "gone 100bpm", "for juli 110bpm", "gone juli 120bpm")
    for beat, tags in zip(beats, ((), ("used", "sad"), ("for Juli",), ("Used", "for Juli"))):
        for tag in tags:
            marks.set_tag([beat], tag, True)
    return lambda tag="", hidden=(): [
        beat.name for beat in search(beats, Query("", None, None, tag=tag, hidden=frozenset(hidden)), marks)]


def test_one_hidden_tag_is_enough_to_hide_a_beat(tagged):
    assert tagged(hidden=["used"]) == ["free 90bpm", "for juli 110bpm"]
    assert tagged(hidden=["used", "for juli"]) == ["free 90bpm"]


def test_upper_and_lower_case_do_not_matter_for_hidden_tags(tmp_path):
    marks = Marks(tmp_path / "marks.json")
    beats = make_beats("x 90bpm")
    marks.set_tag([beats[0]], "USED", True)
    assert search(beats, Query("", None, None, hidden=frozenset({"used"})), marks) == []


def test_chosen_tag_wins_over_hiding_the_same_tag(tagged):
    assert tagged("USED", ["used"]) == ["gone 100bpm", "gone juli 120bpm"]


def test_other_hidden_tags_still_apply_to_the_chosen_tag(tagged):
    assert tagged("for Juli", ["used"]) == ["for juli 110bpm"]


def test_query_with_only_hidden_tags_is_not_empty():
    assert Query("", None, None, hidden=frozenset({"used"})).is_empty is False
