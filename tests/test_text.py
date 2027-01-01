import unicodedata

import pytest

from core.text import Fitter, normalize


@pytest.mark.parametrize("name", ["FL25 Beats", "FL 25 Beats", "fl25beats", "FL_25-BEATS", "Fl 25  beats"])
def test_spelling_variants_are_equal(name):
    assert normalize(name) == "fl25beats"


def test_fl_25_2_is_a_different_folder():
    assert normalize("FL 25.2 Beats") != normalize("FL25 Beats")


def test_leading_symbols_are_ignored():
    assert normalize(".SCRAPBOOK") == normalize("scrapbook")
    assert normalize("!STEMS") == normalize("Stems")


def test_decomposed_umlaut_equals_composed():
    assert normalize(unicodedata.normalize("NFD", "märchen")) == "märchen"


@pytest.mark.parametrize("text, width, expected", [
    ("abcdef", 60, "abcdef"),
    ("abcdef", 40, "abc…"),
    ("ab cd", 40, "ab…"),
    ("abc", 5, "…"),
    ("", 40, ""),
    ("", -8, ""),
])
def test_text_that_does_not_fit_ends_with_dots(text, width, expected):
    assert Fitter(lambda char: 10).fit(text, width) == expected


def test_wide_characters_need_more_room():
    fitter = Fitter({"i": 5, "m": 15, "…": 10}.get)
    assert fitter.fit("iiii", 20) == "iiii"
    assert fitter.fit("mmmm", 40) == "mm…"


def test_every_character_is_measured_only_once():
    measured = []
    fitter = Fitter(lambda char: measured.append(char) or 10)
    for _ in range(2):
        assert fitter.fit("aabb", 40) == "aabb"
    assert measured == ["a", "b"]
