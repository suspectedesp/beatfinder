import os
from pathlib import Path


def replace_text(path: Path, text: str) -> None:
    """If this is interrupted, the old file is still there and complete."""
    unfinished = path.with_name(path.name + ".tmp")
    with unfinished.open("w", encoding="utf-8") as file:
        file.write(text)
        file.flush()
        os.fsync(file.fileno())  # the stick may be pulled out right after
    os.replace(unfinished, path)
