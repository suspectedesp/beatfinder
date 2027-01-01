import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from core.files import replace_text
from core.fingerprint import KnownFile, Place, drive_name, is_gone, path_on_drive, read_file
from core.groups import group_key, old_group_keys
from core.parser import OLD_SPELLINGS
from core.scanner import Beat

WRONG_FORMAT = "marks.json is not in the expected format."
CURRENT_SPELLINGS = len(OLD_SPELLINGS)


class MarksError(Exception):
    pass


@dataclass(frozen=True)
class Mark:
    favourite: bool = False
    tags: tuple[str, ...] = ()
    # Which spellings Beatfinder knew when this was saved, as an index of OLD_SPELLINGS.
    # Entries from before CURRENT_SPELLINGS can still belong to a beat with another key now.
    spellings: int = field(default=0, compare=False)
    # The files of the beat when they were last seen, to recognize them under a new name.
    files: tuple[KnownFile, ...] = field(default=(), compare=False)


@dataclass(frozen=True)
class FileCheck:
    """What the drive says about files of marked beats that are no longer where they were."""

    gone: frozenset[Place] = frozenset()
    candidates: dict[Beat, KnownFile] = field(default_factory=dict)  # new files that could be one of them


class Marks:
    """Stars and tags. They belong to a beat with all its versions, not to a file."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._marks: dict[str, Mark] = {}
        self._problem = ""

    def load(self) -> None:
        try:
            self._marks = _read(self.path)
        except MarksError as error:
            self._problem = str(error)
            raise
        self._problem = ""

    def check(self, beats: list[Beat]) -> FileCheck:
        """Looks for renamed files. Reads from the drive, so it runs in the background and changes nothing."""
        marks = self._marks
        places = _places(beats)
        listed = set(places.values())
        drives = {drive: beat.path.anchor for beat, (drive, _) in places.items()}
        known = [file for mark in marks.values() for file in mark.files]
        gone = frozenset(file.place for file in known if file.place not in listed and is_gone(file, drives))
        sizes = {size for mark in marks.values() for size, _ in _lost(mark, gone)}
        known_places = {file.place for file in known}
        candidates = {}
        for beat in beats:
            if beat.size in sizes and places[beat] not in known_places and (file := read_file(beat.path)):
                candidates[beat] = file
        return FileCheck(gone, candidates)

    def carry_over(self, beats: list[Beat], check: FileCheck = FileCheck()) -> None:
        """Moves marks to the new key of beats that were renamed or whose BPM or key was not recognized before."""
        if self._problem:
            return
        in_use = {group_key(beat) for beat in beats}
        marks = _follow_files(_follow_spellings(self._marks, beats, in_use), in_use, check)
        if marks is self._marks:
            return
        self._marks = marks  # even if saving fails, the marks are shown and the next scan tries again
        _write(self.path, marks)

    def read_new_files(self, beats: list[Beat]) -> dict[Beat, KnownFile]:
        """Reads files of marked beats that are new or were changed. Runs in the background and changes nothing."""
        marks = self._marks
        marked = [beat for beat in beats if group_key(beat) in marks]
        found = {}
        for beat, place in _places(marked).items():
            known = next((file for file in marks[group_key(beat)].files if file.place == place), None)
            if known and (known.size, known.modified) == (beat.size, beat.modified):
                continue
            if file := read_file(beat.path):
                found[beat] = file
        return found

    def remember(self, files: dict[Beat, KnownFile]) -> None:
        files = {beat: file for beat, file in files.items() if group_key(beat) in self._marks}
        if self._problem or not files:
            return
        places = {file.place for file in files.values()}
        marks = {
            key: replace(mark, files=tuple(file for file in mark.files if file.place not in places))
            for key, mark in self._marks.items()
        }
        for beat, file in files.items():
            marks[group_key(beat)] = _add_file(marks[group_key(beat)], file)
        self._marks = marks
        try:
            _write(self.path, marks)
        except MarksError:
            pass  # no star or tag is lost, and the next scan tries again

    def get(self, beat: Beat) -> Mark:
        return self._marks.get(group_key(beat), Mark())

    def tags(self) -> list[str]:
        spellings: dict[str, str] = {}
        for mark in self._marks.values():
            for tag in mark.tags:
                spellings.setdefault(tag.casefold(), tag)
        return [spellings[tag] for tag in sorted(spellings)]

    def toggle_favourite(self, beat: Beat) -> None:
        self.set_favourite([beat], not self.get(beat).favourite)

    def set_favourite(self, beats: list[Beat], favourite: bool) -> None:
        self._change(beats, lambda mark: replace(mark, favourite=favourite))

    def add_tag(self, beat: Beat, tag: str) -> None:
        self.set_tag([beat], tag, True)

    def toggle_tag(self, beat: Beat, tag: str) -> None:
        self.set_tag([beat], tag, not self.has_tag(beat, tag))

    def has_tag(self, beat: Beat, tag: str) -> bool:
        return " ".join(tag.split()).casefold() in (known.casefold() for known in self.get(beat).tags)

    def set_tag(self, beats: list[Beat], tag: str, wanted: bool) -> None:
        tag = " ".join(tag.split())
        if not tag:
            return
        tag = next((known for known in self.tags() if known.casefold() == tag.casefold()), tag)

        def change(mark: Mark) -> Mark:
            tags = [known for known in mark.tags if known.casefold() != tag.casefold()]
            if wanted:
                if len(tags) < len(mark.tags):
                    return mark  # it keeps the spelling it has
                tags.append(tag)
            return replace(mark, tags=tuple(sorted(tags, key=str.casefold)))

        self._change(beats, change)

    def _change(self, beats: list[Beat], change: Callable[[Mark], Mark]) -> None:
        """Saves everything at once, so that either all beats are changed or none."""
        marks, changed = dict(self._marks), False
        for key, before in {group_key(beat): self.get(beat) for beat in beats}.items():
            mark = change(before)
            if mark == before:
                continue
            changed = True
            marks[key] = replace(mark, spellings=CURRENT_SPELLINGS)
            if mark == Mark():
                del marks[key]
        if not changed:
            return
        if self._problem:
            raise MarksError(self._problem)  # saving would destroy what is still in the file
        _write(self.path, marks)
        self._marks = marks


def _follow_spellings(before: dict[str, Mark], beats: list[Beat], in_use: set[str]) -> dict[str, Mark]:
    marks = dict(before)
    moved = set()
    for beat in beats:
        new = group_key(beat)
        for spellings, old in enumerate(old_group_keys(beat)):
            mark = before.get(old)
            # Older entries count too: they stay as they are while they still fit a beat.
            if mark and mark.spellings <= spellings and old != new:
                marks[new] = _merge(marks.get(new, Mark()), mark)
                moved.add(old)
    for old in moved:
        if old in in_use:
            marks[old] = replace(marks[old], spellings=CURRENT_SPELLINGS)
        else:
            del marks[old]
    return marks if moved else before


def _follow_files(before: dict[str, Mark], in_use: set[str], check: FileCheck) -> dict[str, Mark]:
    marks = dict(before)
    found: dict[tuple[int, str], list[Beat]] = {}
    for beat, file in check.candidates.items():
        found.setdefault(file.content, []).append(beat)
    moved = set()
    for content, beats in found.items():
        owners = [key for key, mark in before.items() if any(file.content == content for file in mark.files)]
        new_keys = {group_key(beat) for beat in beats}
        if len(owners) != 1 or len(new_keys) != 1:
            continue  # it is not clear which beat is which
        old, new = owners[0], new_keys.pop()
        if old == new or content not in _lost(before[old], check.gone):
            continue  # only moved or copied
        mark = _merge(marks.get(new, Mark()), before[old])
        for beat in beats:
            mark = _add_file(mark, check.candidates[beat])
        marks[new] = mark
        left = (file for file in marks[old].files if file.content != content or file.place not in check.gone)
        marks[old] = replace(marks[old], files=tuple(left))
        moved.add(old)
    for old in moved - in_use:
        if all(file.place in check.gone for file in marks[old].files):
            del marks[old]
    return marks if moved else before


def _places(beats: list[Beat]) -> dict[Beat, Place]:
    drives = {anchor: drive_name(Path(anchor)) for anchor in {beat.path.anchor for beat in beats}}
    return {beat: (drives[beat.path.anchor], path_on_drive(beat.path).casefold()) for beat in beats}


def _lost(mark: Mark, gone: frozenset[Place]) -> set[tuple[int, str]]:
    """Contents that are gone from a drive. If the same drive still has one, other files with it are copies."""
    there = {(file.drive, file.content) for file in mark.files if file.place not in gone}
    return {file.content for file in mark.files if file.place in gone and (file.drive, file.content) not in there}


def _add_file(mark: Mark, file: KnownFile) -> Mark:
    others = (known for known in mark.files if known.place != file.place)
    return replace(mark, files=tuple(sorted((*others, file), key=lambda known: known.place)))


def _merge(mark: Mark, other: Mark) -> Mark:
    tags = {tag.casefold(): tag for tag in (*other.tags, *mark.tags)}
    favourite = mark.favourite or other.favourite
    return Mark(favourite, tuple(tags[tag] for tag in sorted(tags)), CURRENT_SPELLINGS, mark.files)


def _read(path: Path) -> dict[str, Mark]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except json.JSONDecodeError as error:
        raise MarksError(f"marks.json has a mistake in line {error.lineno}, column {error.colno}.") from error
    except UnicodeDecodeError as error:
        raise MarksError("marks.json must be saved as UTF-8.") from error
    except OSError as error:
        raise MarksError(f"marks.json cannot be read: {error.strerror}") from error
    if not isinstance(data, dict):
        raise MarksError(WRONG_FORMAT)
    return {key: _parse(entry) for key, entry in data.items()}


def _parse(entry: object) -> Mark:
    if not isinstance(entry, dict):
        raise MarksError(WRONG_FORMAT)
    favourite, tags = entry.get("favourite", False), entry.get("tags", [])
    # Before there was a number, "up_to_date" said whether the first change of the spellings was known.
    spellings, files = entry.get("spellings", int(entry.get("up_to_date") is True)), entry.get("files", [])
    if not isinstance(favourite, bool) or not isinstance(spellings, int):
        raise MarksError(WRONG_FORMAT)
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        raise MarksError(WRONG_FORMAT)
    if not isinstance(files, list):
        raise MarksError(WRONG_FORMAT)
    return Mark(favourite, tuple(tags), spellings, tuple(_parse_file(file) for file in files))


def _parse_file(entry: object) -> KnownFile:
    types = {"drive": str, "path": str, "size": int, "modified": (int, float), "hash": str}
    if not isinstance(entry, dict) or not all(isinstance(entry.get(name), kind) for name, kind in types.items()):
        raise MarksError(WRONG_FORMAT)
    return KnownFile(**{name: entry[name] for name in types})


def _write(path: Path, marks: dict[str, Mark]) -> None:
    text = json.dumps({key: asdict(marks[key]) for key in sorted(marks)}, indent=2, ensure_ascii=False)
    try:
        replace_text(path, text + "\n")
    except OSError as error:
        raise MarksError(f"marks.json cannot be saved in this folder:\n{path.parent}") from error
