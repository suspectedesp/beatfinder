import json
from dataclasses import asdict, dataclass
from pathlib import Path

from core.files import replace_text


class ConfigError(Exception):
    pass


@dataclass(frozen=True, kw_only=True)
class Config:
    beats_folder: str = ""
    beats_drive: str = ""
    check_for_updates: str = ""  # not asked yet, otherwise "yes" or "no"
    search_folders: list[str]
    exclude_folders: list[str]
    extensions: list[str]


DEFAULT_CONFIG = Config(
    search_folders=[],
    exclude_folders=["Backup", "Samples", "Stem*", "Vocal Stems", "Recorded"],
    extensions=["mp3", "wav", "flac", "ogg"],
)


def load_config(path: Path) -> Config:
    if not path.exists():
        _write(path, asdict(DEFAULT_CONFIG))
        return DEFAULT_CONFIG
    data = _read(path)
    values = {}
    for key, default in asdict(DEFAULT_CONFIG).items():
        value = data.get(key, default)
        if isinstance(default, str):
            if not isinstance(value, str):
                raise ConfigError(f'"{key}" in config.json must be a text in quotes.')
        elif not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ConfigError(f'"{key}" in config.json must be a list of texts.')
        values[key] = value
    values["extensions"] = [extension.strip().lstrip(".").lower() for extension in values["extensions"]]
    if values["check_for_updates"] not in ("", "yes"):
        values["check_for_updates"] = "no"
    return Config(**values)


def remember_beats_folder(path: Path, folder: Path, drive: str) -> None:
    _remember(path, beats_folder=folder.as_posix(), beats_drive=drive)


def remember_updates(path: Path, allowed: bool) -> None:
    _remember(path, check_for_updates="yes" if allowed else "no")


def _remember(path: Path, **changes: str) -> None:
    data = _read(path) if path.exists() else {}
    _write(path, asdict(DEFAULT_CONFIG) | data | changes)


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise ConfigError(f"config.json has a mistake in line {error.lineno}, column {error.colno}.") from error
    except UnicodeDecodeError as error:
        raise ConfigError("config.json must be saved as UTF-8.") from error
    except OSError as error:
        raise ConfigError(f"config.json cannot be read: {error.strerror}") from error
    if not isinstance(data, dict):
        raise ConfigError("config.json must start with { and end with }.")
    return data


def _write(path: Path, data: dict) -> None:
    try:
        replace_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    except OSError as error:
        raise ConfigError(
            f"config.json cannot be saved in this folder:\n{path.parent}\n\n"
            "Move Beatfinder to a folder you can write to, such as Documents or your USB stick."
        ) from error
