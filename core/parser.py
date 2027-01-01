import re
from dataclasses import dataclass, replace
from functools import cache

from core.text import normalize

NOTES = ["c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b"]
KEYS = [f"{note}min" for note in NOTES] + [f"{note}maj" for note in NOTES]

VERSION = re.compile(r"(?:_\d{1,2}|[\s_]+v\d{1,2}|\s*\(\d{1,2}\))+$", re.IGNORECASE)

ENHARMONIC = {
    "db": "c#", "eb": "d#", "gb": "f#", "ab": "g#", "bb": "a#",
    "cb": "b", "fb": "e", "e#": "f", "b#": "c",
}

SIGNS = str.maketrans("♯♭", "#b")
MODES = {"min": "min", "maj": "maj", "mol": "min", "dur": "maj"}

NUMBER = r"(\d{2,3})(?:[.,]\d+)?"
NUMBER_START = r"(?<![\d.,])"
# The BPM of "track 02.140bpm" is 140. Only 00 to 59 count as a track number, so "128.125bpm" still has decimals.
TRACK, AFTER_TRACK = r"(?<!\d)[0-5]\d[.,]", r"[12]\d\d(?!\d)"
NUMBER_OR_TRACK_START = rf"(?:{NUMBER_START}|(?<={TRACK})(?={AFTER_TRACK}))"
NUMBER_BUT_NO_TRACK = rf"(?!{TRACK}{AFTER_TRACK}){NUMBER}"
BETWEEN = r"(?:\s*|[_-])"
SEPARATORS = " _-,;|"
BRACKETS = {"(": ")", "[": "]"}
NOT_I_AM = r"(?<!^i[\s_](?=am))(?<![\W_]i[\s_](?=am))"


@dataclass(frozen=True)
class KeySpelling:
    """The ways to write a key: with its mode, the same outside of a title, and short like "f#m"."""

    full: str
    not_in_title: str
    short: str


def _key_spelling(signs: str, modes: str, not_a_key: str = "") -> KeySpelling:
    note = rf"(?<![a-z0-9{signs.replace('b', '')}]){not_a_key}(?P<note>[a-g][{signs}]?)"
    full = rf"{note}[\s_-]?(?P<mode>{modes})(?![a-z])"
    not_a_major_city = rf"(?!a[\s_](?:{modes})[\s_-]+[a-z])"
    return KeySpelling(full, not_a_major_city + full, note + r"m(?![a-z])")


ENGLISH_MODES = "minor|major|min|maj"
GERMAN_MODES = r"(?:moll|dur)(?![^\W\d_])"  # no letter may follow, not even "é" as in "durée"
# In German, B is the English bb. Until it is decided how to read "b moll", it is not a key.
NOT_A_GERMAN_B = r"(?!b[\s_-]?(?:moll|dur))"

KEY_SPELLING = _key_spelling("#b♯♭", f"{ENGLISH_MODES}|{GERMAN_MODES}", NOT_A_GERMAN_B)
OLD_KEY_SPELLING = _key_spelling("#b", ENGLISH_MODES)


@dataclass(frozen=True)
class Spelling:
    """One way to write the BPM, with the places next to it where a key can stand."""

    bpm: re.Pattern
    key_places: tuple[re.Pattern, ...]
    recognize_times: bool = False


def _spelling(bpm: str, before_key: str, after_key: str, key: KeySpelling) -> Spelling:
    before_key, after_key = before_key + r"[\W_]+", r"[\W_]+" + after_key
    # The most reliable place comes first, because titles can contain words that look like keys.
    places = (
        before_key + key.full,
        key.full + after_key,
        key.not_in_title,
        before_key + key.short,
        NOT_I_AM + key.short + after_key,
    )
    return Spelling(re.compile(bpm, re.IGNORECASE), tuple(re.compile(place, re.IGNORECASE) for place in places))


def _number_first(between: str, key: KeySpelling, start: str = NUMBER_START, number: str = NUMBER) -> Spelling:
    bpm = number + between + "b+pm"
    return _spelling(start + bpm, "b+pm+", bpm, key)


def _number_last(between: str, key: KeySpelling) -> Spelling:
    bpm = r"(?<![a-z])b+pm+" + between + NUMBER + r"(?!\d)"
    return _spelling(bpm, bpm, bpm, key)


Spellings = tuple[Spelling, ...]

# The first one found in a name counts, so "140bpm 808" stays 140.
SPELLINGS_BEFORE_AM_FIX: Spellings = (_number_first(BETWEEN, KEY_SPELLING), _number_last(BETWEEN, KEY_SPELLING))
SPELLINGS_BEFORE_TRACK_FIX: Spellings = tuple(replace(spelling, recognize_times=True) for spelling in SPELLINGS_BEFORE_AM_FIX)
SPELLINGS: Spellings = tuple(replace(spelling, recognize_times=True) for spelling in (
    _number_first(BETWEEN, KEY_SPELLING, NUMBER_OR_TRACK_START, NUMBER_BUT_NO_TRACK),
    _number_last(BETWEEN, KEY_SPELLING),
))
# What Beatfinder understood before, oldest first. Only needed to find stars and tags saved back then.
# marks.json stores how many of these were already outdated, so only ever add to the end.
OLD_SPELLINGS: tuple[Spellings, ...] = (
    (_number_first(r"\s*", OLD_KEY_SPELLING),),
    (_number_first(BETWEEN, OLD_KEY_SPELLING), _number_last(BETWEEN, OLD_KEY_SPELLING)),
    SPELLINGS_BEFORE_AM_FIX,
    SPELLINGS_BEFORE_TRACK_FIX,
)


def parse_name(stem: str, spellings: Spellings = SPELLINGS) -> tuple[int | None, str | None]:
    bpm, key = _find_details(stem, spellings)
    return int(bpm[1]) if bpm else None, _key_name(key) if key else None


def parse_beat(stem: str, folder_name: str, spellings: Spellings = SPELLINGS) -> tuple[int | None, str | None]:
    bpm, key = parse_name(stem, spellings)
    if bpm is not None and key is not None:
        return bpm, key
    title = normalize(_before_details(folder_name, spellings))
    if not title or title not in normalize(stem):
        return bpm, key
    folder_bpm, folder_key = parse_name(folder_name, spellings)
    return bpm if bpm is not None else folder_bpm, key or folder_key


def _find_details(text: str, spellings: Spellings) -> tuple[re.Match | None, re.Match | None]:
    used = next((spelling for spelling in spellings if spelling.bpm.search(text)), spellings[0])
    bpm = used.bpm.search(text)
    key = next((match for place in used.key_places if (match := place.search(text))), None)
    # Only the short "am" before the BPM can be a time. Keep "3 amin" and "140bpm am".
    if (used.recognize_times and bpm and key and key.start("note") < bpm.start()
            and "mode" not in key.groupdict() and key["note"].lower() == "a"
            and re.search(r"(?:^|[\W_])\d+[\s_-]+$", text[:key.start("note")])):
        key = None
    return bpm, key


def _key_name(match: re.Match) -> str:
    note = match["note"].lower().translate(SIGNS)
    mode = match.groupdict().get("mode") or "min"
    return ENHARMONIC.get(note, note) + MODES[mode[:3].lower()]


def beat_title(stem: str, spellings: Spellings = SPELLINGS) -> str:
    """The name without BPM, key and version, the same for every version of a beat."""
    return _without_version(_before_details(stem, spellings)) or _without_version(stem)


@cache  # the list is built again for every letter in the search
def shown_name(name: str) -> str:
    """The name for the list, without the BPM and key that have their own columns."""
    bpm, key = _find_details(name, SPELLINGS)
    cuts = []
    if bpm and not re.search("[.,]", bpm[0]):  # the column only shows whole numbers
        cuts.append(bpm.span())
    if key:
        cuts.append((key.start("note"), key.end("mode") if "mode" in key.groupdict() else key.end("note") + 1))
    cuts.sort()
    # Searching behind the details keeps the number in "bpm_90" from counting as a version.
    version = VERSION.search(name, max((end for _, end in cuts), default=0))
    starts = [0, *(end for _, end in cuts)]
    ends = [*(start for start, _ in cuts), version.start() if version else len(name)]
    title = " ".join(filter(None, (_trim(name[start:end]) for start, end in zip(starts, ends))))
    return title + (version[0] if version else "") if cuts and title else name


def _trim(text: str) -> str:
    """Brackets around a detail are left over without it, but those of "[FREE] night drive" belong together."""
    opening, closing = tuple(BRACKETS), tuple(BRACKETS.values())
    while text:
        first, last = text[0], text[-1]
        if first in SEPARATORS or first in closing or first in opening and BRACKETS[first] not in text:
            text = text[1:]
        elif last in SEPARATORS or last in opening or last in closing and opening[closing.index(last)] not in text:
            text = text[:-1]
        else:
            break
    return text


@cache
def shown_folder(folder: str, name: str) -> str:
    """The folder for the list, without the last one if it is only there for this beat."""
    parent, _, last = folder.rpartition("/")
    return parent if beat_title(last) == beat_title(name) else folder


def _without_version(text: str) -> str:
    return normalize(VERSION.sub("", text.rstrip(" _-")))


def _before_details(text: str, spellings: Spellings) -> str:
    bpm, key = _find_details(text, spellings)
    starts = [bpm.start()] if bpm else []
    if key:
        starts.append(key.start("note"))
    return text[:min(starts, default=len(text))]
