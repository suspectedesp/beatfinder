"""Finds a newer Beatfinder.exe on GitHub, downloads it and restarts in it. Only the .exe updates itself.

All imports are at the top: once the .exe is replaced, the running program can no longer load modules from it.
See docs/development.md for the rules.
"""
import ctypes
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from contextlib import suppress
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path

from core import windows
from core.files import replace_text

PROJECT = "https://github.com/suspectedesp/beatfinder"
LATEST_RELEASE = "https://api.github.com/repos/suspectedesp/beatfinder/releases/latest"
PROGRAM = "Beatfinder.exe"  # how the file is called on GitHub, on the PC it can have another name
LARGEST = 100 * 1024 * 1024  # bytes
LARGEST_ANSWER = 5_000_000
CHECK_SECONDS, DOWNLOAD_SECONDS = 10, 10 * 60
CHUNK = 64 * 1024
DELETE_AGAIN_SECONDS = 0.2
MOST_PATH = 260  # characters
VERSION_NUMBER = re.compile("(0|[1-9][0-9]{0,5})[.](0|[1-9][0-9]{0,5})[.](0|[1-9][0-9]{0,5})")
STORAGE = re.compile(rb"30[1278] (https://(?:[a-z0-9-]+[.])+githubusercontent[.]com/[!-~]*)")  # where GitHub keeps the files


class UpdateError(Exception):
    pass


class WriteProtected(UpdateError):
    pass


@dataclass(frozen=True)
class Release:
    version: str
    url: str
    size: int
    sha256: str


@dataclass(frozen=True)
class UpdateState:
    last_check: str = ""
    installed: str = ""  # by an update, so that a release with a forgotten version number is not installed every day


def load_state(path: Path) -> UpdateState:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        state = UpdateState(data.get("last_check", ""), data.get("installed", ""))
    except (OSError, ValueError, AttributeError, RecursionError):
        return UpdateState()
    return state if isinstance(state.last_check, str) and isinstance(state.installed, str) else UpdateState()


def save_state(path: Path, state: UpdateState) -> None:
    replace_text(path, json.dumps(asdict(state)) + "\n")


def may_check(path: Path, today: date) -> bool:
    """Once a day. The date is saved first, so a failed check counts too."""
    state = load_state(path)
    if state.last_check == today.isoformat():
        return False
    try:
        save_state(path, UpdateState(today.isoformat(), state.installed))
    except OSError:
        return False
    return True


def find_update(answer: str | bytes, current: str, installed: str) -> Release | None:
    """Only a complete official release that is newer. Nothing in the answer is trusted before it is checked."""
    try:
        release = json.loads(answer)
        tag = release["tag_name"]
        if release["draft"] is not False or release["prerelease"] is not False or not isinstance(tag, str):
            return None
        version = tag.removeprefix("v")
        if tag != f"v{version}" or not _is_newer(version, current) or version == installed:
            return None
        file, = (asset for asset in release["assets"] if asset["name"] == PROGRAM)
        size, digest = file["size"], file["digest"]
        if file["state"] != "uploaded" or type(size) is not int or not 0 < size <= LARGEST:
            return None
        sha256 = re.fullmatch("sha256:([0-9a-f]{64})", digest)
        url = f"{PROJECT}/releases/download/{tag}/{PROGRAM}"
        if not sha256 or file["browser_download_url"] != url:
            return None
    except (ValueError, TypeError, KeyError, RecursionError):
        return None
    return Release(version, url, size, sha256[1])


def _is_newer(version: str, current: str) -> bool:
    new, old = VERSION_NUMBER.fullmatch(version), VERSION_NUMBER.fullmatch(current)
    return bool(new and old) and [int(part) for part in new.groups()] > [int(part) for part in old.groups()]


class Stopper:
    """Ends a check or a download from another thread, even while it waits for an answer."""

    def __init__(self) -> None:
        self.stopped = False
        self._process: subprocess.Popen | None = None
        self._lock = threading.Lock()

    def start(self, arguments: list[str]) -> subprocess.Popen:
        with self._lock:
            if self.stopped:
                raise UpdateError("stopped")
            self._process = subprocess.Popen(
                arguments, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW)
            return self._process

    def stop(self) -> None:
        with self._lock:
            self.stopped = True
            if self._process:
                self._process.kill()


def check(path: Path, current: str, today: date, stopper: Stopper) -> Release | None:
    """Whatever goes wrong, there is just no update."""
    if not may_check(path, today):
        return None
    answer = bytearray()
    try:
        _load(LATEST_RELEASE, CHECK_SECONDS, LARGEST_ANSWER, stopper, answer.extend)
    except (UpdateError, OSError):
        return None
    return find_update(bytes(answer), current, load_state(path).installed)


def download(release: Release, part: Path, stopper: Stopper, progress: Callable[[int], None] = lambda _: None) -> None:
    """Afterwards, part is exactly the file that GitHub announced, or it does not exist."""
    try:
        storage = _find_storage(release.url, stopper)
        try:
            file = part.open("wb")
        except PermissionError as error:
            raise WriteProtected(str(error)) from error
        with file:
            def save(chunk: bytes) -> None:
                file.write(chunk)
                progress(file.tell())

            _load(storage, DOWNLOAD_SECONDS, release.size, stopper, save)
            file.flush()
            os.fsync(file.fileno())
        if part.stat().st_size != release.size or _sha256(part) != release.sha256:
            raise UpdateError("not the announced file")
        if stopper.stopped:
            raise UpdateError("stopped")
    except BaseException as error:
        with suppress(OSError):  # the stick may be gone
            part.unlink(missing_ok=True)
        if isinstance(error, OSError):
            raise UpdateError(str(error)) from error
        raise


def _find_storage(url: str, stopper: Stopper) -> str:
    """Follows the only redirect by hand, because curl would follow it to any address."""
    answer = bytearray()
    _load(url, CHECK_SECONDS, LARGEST_ANSWER, stopper, answer.extend,
          "--output", "NUL", "--write-out", "%{http_code} %{redirect_url}")
    storage = STORAGE.fullmatch(answer)
    if not storage:
        raise UpdateError("unexpected address")
    return storage[1].decode("ascii")


def _load(url: str, seconds: int, most: int, stopper: Stopper, take: Callable[[bytes], None], *options: str) -> None:
    """Uses the curl of Windows, because the .exe leaves out ssl to start faster."""
    process = stopper.start([
        curl_path(), "--disable",  # has to come first, ignores a .curlrc
        "--silent", "--fail", "--globoff", "--proto", "=https", "--tlsv1.2", "--user-agent", "Beatfinder",
        "--max-time", str(seconds), "--max-filesize", str(most), *options, "--url", url,
    ])
    received = 0
    try:
        with process.stdout as output:
            while chunk := output.read1(CHUNK):
                received += len(chunk)
                if received > most:
                    raise UpdateError("too large")
                take(chunk)
        if process.wait() != 0:
            raise UpdateError("no connection")
    finally:
        process.kill()  # does nothing if it has already ended
        process.wait()


def curl_path() -> str:
    """The full path, so that no other curl.exe on the stick is started."""
    folder = ctypes.create_unicode_buffer(MOST_PATH)
    ctypes.windll.kernel32.GetSystemDirectoryW(folder, MOST_PATH)
    return str(Path(folder.value) / "curl.exe")


def _sha256(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def running_program() -> Path | None:
    """The .exe, which may have been renamed. None if Beatfinder was started with main.py."""
    return Path(sys.executable).resolve() if getattr(sys, "frozen", False) else None


def part_of(program: Path) -> Path:
    return program.with_name(f"{program.name}.part")


def _old(program: Path) -> Path:
    return program.with_name(f"{program.stem}.old.exe")


def install(version: str, program: Path, state_path: Path, arguments: list[str], name: str) -> None:
    """Replaces the running program and starts the new one, or leaves everything as it was. Afterwards, end at once."""
    state = load_state(state_path)
    try:
        _replace(program)
        try:
            save_state(state_path, UpdateState(state.last_check, version))
            _start(program, arguments, name)
        except OSError:
            os.replace(_old(program), program)
            with suppress(OSError):
                save_state(state_path, state)
            raise
    except OSError as error:
        delete_part(program)
        raise UpdateError(str(error)) from error


def _replace(program: Path) -> None:
    """Windows does not overwrite a running program, but it can be renamed."""
    os.replace(program, _old(program))
    try:
        os.replace(part_of(program), program)
    except OSError:
        os.replace(_old(program), program)
        raise


def _start(program: Path, arguments: list[str], name: str) -> None:
    windows.release(name)  # otherwise the new one would only bring this window to the front
    try:
        # Without the variable, the new program would use the temporary folder of this one, which is about to be deleted.
        subprocess.Popen([str(program), *arguments], env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
    except OSError:
        windows.claim(name)
        raise


def delete_part(program: Path) -> None:
    with suppress(OSError):
        part_of(program).unlink(missing_ok=True)


def delete_old(program: Path, seconds: float = 10) -> None:
    """The version before an update, which may still be closing. If it takes too long, the next start tries again."""
    end = time.monotonic() + seconds
    while True:
        try:
            _old(program).unlink(missing_ok=True)
            return
        except OSError:
            if time.monotonic() > end:
                return
            time.sleep(DELETE_AGAIN_SECONDS)
