import os
import time
from contextlib import suppress
from pathlib import Path

EARLIEST, LATEST = (1980, 1, 1, 0, 0, 0), (2107, 12, 31, 23, 59, 59)  # that a ZIP can store
CHUNK = 1024 * 1024  # bytes


def replace_text(path: Path, text: str) -> None:
    """If this is interrupted, the old file is still there and complete."""
    unfinished = path.with_name(path.name + ".tmp")
    with unfinished.open("w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())  # the stick may be pulled out right after
    os.replace(unfinished, path)


def save_package(target: Path, files: list[Path]) -> None:
    """Writes the files into a ZIP without their folders. An existing one is only replaced once the new one is complete."""
    import shutil  # not at the top, both would delay the window on every program start
    import zipfile

    # With its own number, because another Beatfinder may still be saving the same ZIP after its window was closed.
    unfinished = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    try:
        with zipfile.ZipFile(unfinished, "w", zipfile.ZIP_STORED) as package:  # audio hardly gets smaller
            for file in files:
                details = file.stat()
                entry = zipfile.ZipInfo(file.name, _date(details.st_mtime))  # package.write fails for some dates
                entry.file_size = details.st_size
                entry.external_attr = (details.st_mode & 0xFFFF) << 16
                with file.open("rb") as source, package.open(entry, "w") as copy:
                    shutil.copyfileobj(source, copy, CHUNK)
        os.replace(unfinished, target)
    except BaseException:
        with suppress(OSError):  # the stick may be gone, and the first error says more
            unfinished.unlink(missing_ok=True)
        raise


def _date(modified: float) -> tuple[int, ...]:
    """A broken stick can report any date. Windows cannot convert all of them, before 1970 it depends on the Python version."""
    try:
        date = time.localtime(modified)[:6]
    except OSError:
        date = EARLIEST if modified < 0 else LATEST
    return min(max(date, EARLIEST), LATEST)
