import os
import re
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from core.config import Config
from core.parser import parse_beat
from core.text import normalize

SYSTEM_FOLDERS = ["$RECYCLE.BIN", "System Volume Information"]
SAME_EXPORT = 10 * 60  # seconds, FL Studio can write the mp3 and wav of one export a little apart
SHORT = re.compile(r"(?<![A-Za-z])SHORT([ _]?[0-9]{1,2})?$")  # at the end, up to two digits are a version and not a BPM
END = r"[\W\d_]*(?:v\d+)?[\W\d_]*"  # nothing, or a number, a date or "v2"
# "audio" has to be the whole name, as the last word it would hit titles such as "3D Audio".
SIDE_FOLDER = re.compile(rf"(?:.*[\W\d_])?(?:backups?|stems?){END}|[\W\d_]*audio{END}", re.IGNORECASE)
STEM_FILE = re.compile(rf"(?:.*[\W\d_])?stems?{END}", re.IGNORECASE)


class ScanError(Exception):
    pass


@dataclass(frozen=True)
class Beat:
    path: Path
    name: str
    folder: str
    bpm: int | None
    key: str | None
    modified: float = 0.0
    size: int = 0


@dataclass(frozen=True)
class ScanResult:
    beats: list[Beat]
    missing_folders: list[str]
    unreadable_folders: list[Path]
    projects: dict[Path, list[str]]  # the names of the FL Studio projects in each folder that has some
    found: list[Beat]  # with the duplicates that are missing in beats


def scan(root: Path, config: Config) -> ScanResult:
    found = []
    missing_folders = []
    projects = {}
    errors: list[OSError] = []
    exclude_folders = [*SYSTEM_FOLDERS, *config.exclude_folders]
    for search_folder in config.search_folders or [""]:
        start = root / search_folder
        if not start.is_dir():
            missing_folders.append(search_folder)
            continue
        if not start.is_relative_to(root):
            raise ScanError(f'"{search_folder}" in search_folders is not inside the beat folder.')
        for current, dirnames, filenames in os.walk(start, onerror=errors.append):
            dirnames[:] = [
                name for name in dirnames if not is_excluded(name, exclude_folders) and not is_side_folder(name)
            ]
            folder = Path(current)
            shown_folder = "" if folder == root else folder.relative_to(root).as_posix()
            if names := [filename for filename in filenames if is_project(filename)]:
                projects[folder] = names
            for filename in filenames:
                if is_mac_file(filename):
                    continue
                path = folder / filename
                skipped = is_short(path.stem) or is_stem_file(path.stem)
                if path.suffix[1:].lower() in config.extensions and not skipped:
                    bpm, key = parse_beat(path.stem, folder.name)
                    found.append(Beat(path, path.stem, shown_folder, bpm, key, *_date_and_size(path)))
    beats = remove_duplicates(found, config.extensions)
    unreadable = dict.fromkeys(Path(error.filename) for error in errors if not _is_locked_link(error))
    beats.sort(key=lambda beat: beat.name.casefold())
    return ScanResult(beats, missing_folders, list(unreadable), projects, found)


def _is_locked_link(error: OSError) -> bool:
    """Windows keeps links such as Documents\\My Music for old programs and lets nobody list them. No beats are missing there."""
    if sys.platform != "win32" or not isinstance(error, PermissionError):
        return False
    try:
        return os.lstat(error.filename).st_reparse_tag == stat.IO_REPARSE_TAG_MOUNT_POINT
    except OSError:
        return False


def _date_and_size(path: Path) -> tuple[float, int]:
    try:
        details = path.stat()
    except OSError:
        return 0.0, 0
    return details.st_mtime, details.st_size


def is_excluded(name: str, patterns: list[str]) -> bool:
    folder = normalize(name)
    for pattern in patterns:
        wanted = normalize(pattern)
        if not wanted:
            continue
        if folder == wanted or (pattern.rstrip().endswith("*") and folder.startswith(wanted)):
            return True
    return False


def is_project(filename: str) -> bool:
    return filename.lower().endswith(".flp") and not is_mac_file(filename)


def is_mac_file(filename: str) -> bool:
    """macOS can put such a small hidden file next to every file on a stick. It has the same ending, but no sound or project."""
    return filename.startswith("._")


def is_short(stem: str) -> bool:
    return SHORT.search(stem) is not None


def is_side_folder(name: str) -> bool:
    """Exported tracks and old versions. A number, date or "v2" at the end does not matter."""
    return SIDE_FOLDER.fullmatch(name) is not None


def is_stem_file(stem: str) -> bool:
    return STEM_FILE.fullmatch(stem) is not None


def remove_duplicates(beats: list[Beat], extensions: list[str]) -> list[Beat]:
    def rank(beat: Beat) -> tuple[int, float, str]:
        return extensions.index(beat.path.suffix[1:].lower()), -beat.modified, str(beat.path).casefold()

    same_name: dict[str, list[Beat]] = {}
    for beat in beats:
        same_name.setdefault(beat.name.casefold(), []).append(beat)
    unique = []
    for found in same_name.values():
        newest = max(beat.modified for beat in found)
        unique.append(min((beat for beat in found if newest - beat.modified <= SAME_EXPORT), key=rank))
    return unique
