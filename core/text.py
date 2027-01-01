import unicodedata
from collections.abc import Callable

UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue"})

DOTS = "…"


def normalize(text: str) -> str:
    folded = unicodedata.normalize("NFC", text).casefold()
    return "".join(char for char in folded if char.isalnum())


def search_forms(text: str) -> tuple[str, str]:
    """How a name can be typed: "Märchen" as "marchen" or "maerchen". Only for the search, marks.json needs normalize."""
    name = normalize(text)
    return _without_accents(name), _without_accents(name.translate(UMLAUTS))


def _without_accents(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFD", text) if char.isalnum())


class _Widths(dict[str, int]):
    """The width of every character that was asked for, measured only once."""

    def __init__(self, measure: Callable[[str], int]) -> None:
        super().__init__()
        self.measure = measure

    def __missing__(self, char: str) -> int:
        self[char] = width = self.measure(char)
        return width


class Fitter:
    """Shortens text to a width in pixels. Asking Tk for whole texts is far too slow for a long list."""

    def __init__(self, measure: Callable[[str], int]) -> None:
        self.widths = _Widths(measure)

    def fit(self, text: str, width: int) -> str:
        if sum(map(self.widths.__getitem__, text)) <= width:
            return text
        room = width - self.widths[DOTS]
        for index, char in enumerate(text):
            room -= self.widths[char]
            if room < 0:
                return text[:index].rstrip() + DOTS
        return text
