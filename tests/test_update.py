import hashlib
import io
import json
import os
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path

import pytest

from core import update
from core.update import (
    Release, Stopper, UpdateError, UpdateState, WriteProtected, check, curl_path, delete_old, delete_part, download,
    find_update, install, load_state, may_check, part_of, running_program, save_state,
)

TODAY = date(2027, 1, 2)
SHA256 = "0123456789abcdef" * 4
URL = "https://github.com/suspectedesp/beatfinder/releases/download/v1.3.0/Beatfinder.exe"
ASSET = {"name": "Beatfinder.exe", "state": "uploaded", "size": 11_000_000, "digest": f"sha256:{SHA256}", "browser_download_url": URL}


def answer(asset=(), **changes):
    release = {"tag_name": "v1.3.0", "draft": False, "prerelease": False, "assets": [ASSET | dict(asset)]}
    return json.dumps(release | changes).encode()


def tagged(tag):
    return answer({"browser_download_url": URL.replace("v1.3.0", tag)}, tag_name=tag)


def without(entry, key):
    return {name: value for name, value in entry.items() if name != key}


def test_a_newer_release_is_an_update():
    assert find_update(answer(), "1.2.1", "") == Release("1.3.0", URL, 11_000_000, SHA256)


def test_other_attached_files_do_not_matter():
    notes = {"name": "notes.txt"}
    assert find_update(answer(assets=[notes, ASSET]), "1.2.1", "")


@pytest.mark.parametrize("tag, current, newer", [
    ("v1.10.0", "1.9.0", True), ("v1.9.0", "1.10.0", False), ("v2.0.0", "1.99.99", True),
    ("v1.3.0", "1.3.0", False), ("v1.2.9", "1.3.0", False),
])
def test_versions_are_compared_as_numbers(tag, current, newer):
    assert bool(find_update(tagged(tag), current, "")) == newer


def test_a_release_that_was_already_installed_is_not_installed_again():
    """Its version number was forgotten, so the program still calls itself 1.2.1."""
    assert find_update(answer(), "1.2.1", "1.3.0") is None
    assert find_update(answer(), "1.2.1", "1.2.5")


@pytest.mark.parametrize("tag", [
    "1.3.0", "V1.3.0", "v1.3", "v1.3.0.1", "v1.3.0-beta", "v1.3.0\n", " v1.3.0", "v1.03.0", "v1.3.٣", "v1.-3.0", "", None, 13, ["v1.3.0"],
])
def test_other_tags_are_refused(tag):
    assert find_update(tagged(tag) if isinstance(tag, str) else answer(tag_name=tag), "1.2.1", "") is None


@pytest.mark.parametrize("changes", [
    {"draft": True}, {"prerelease": True}, {"draft": None}, {"prerelease": 0}, {"assets": []}, {"assets": None},
    {"assets": [ASSET, ASSET]}, {"assets": ["Beatfinder.exe"]},
])
def test_other_releases_are_refused(changes):
    assert find_update(answer(**changes), "1.2.1", "") is None


@pytest.mark.parametrize("asset", [
    {"name": "beatfinder.exe"}, {"name": "Beatfinder.zip"}, {"state": "starter"},
    {"size": 0}, {"size": -1}, {"size": 100 * 1024 * 1024 + 1}, {"size": "11000000"}, {"size": 1.5}, {"size": True},
    {"digest": None}, {"digest": SHA256}, {"digest": f"md5:{SHA256}"}, {"digest": f"sha256:{SHA256[1:]}"},
    {"digest": f"sha256:{SHA256}0"}, {"digest": f"sha256:{'g' * 64}"}, {"digest": f"sha256:{SHA256}\n"},
    {"browser_download_url": URL.replace("https", "http")}, {"browser_download_url": URL.replace("github.com", "github.com.evil.com")},
    {"browser_download_url": URL.replace("suspectedesp", "someone")}, {"browser_download_url": URL.replace("v1.3.0", "v1.2.0")},
    {"browser_download_url": f"{URL}?x"}, {"browser_download_url": None},
])
def test_other_files_are_refused(asset):
    assert find_update(answer(asset), "1.2.1", "") is None


def test_the_largest_allowed_file():
    assert find_update(answer({"size": 100 * 1024 * 1024}), "1.2.1", "")


@pytest.mark.parametrize("key", ["tag_name", "draft", "prerelease", "assets"])
def test_a_missing_field_of_the_release_is_refused(key):
    assert find_update(json.dumps(without(json.loads(answer()), key)), "1.2.1", "") is None


@pytest.mark.parametrize("key", list(ASSET))
def test_a_missing_field_of_the_file_is_refused(key):
    assert find_update(answer(assets=[without(ASSET, key)]), "1.2.1", "") is None


@pytest.mark.parametrize("text", [b"", b"{", b"[]", b"null", b"\xff\xfe", b"<html>", b"[" * 100_000])
def test_broken_answers_are_refused(text):
    assert find_update(text, "1.2.1", "") is None


@pytest.mark.parametrize("last_check, allowed", [("", True), ("2027-01-01", True), ("2027-01-02", False), ("2027-01-03", True)])
def test_one_check_per_day(tmp_path, last_check, allowed):
    path = tmp_path / "update.json"
    save_state(path, UpdateState(last_check, "1.2.1"))
    assert may_check(path, TODAY) == allowed
    assert load_state(path) == UpdateState("2027-01-02", "1.2.1")


@pytest.mark.parametrize("content", [None, "", "{", "[]", '{"last_check": 5}', '{"installed": null}', "\u00ff"])
def test_a_missing_or_broken_file_counts_as_never_checked(tmp_path, content):
    path = tmp_path / "update.json"
    if content is not None:
        path.write_text(content, encoding="latin-1")
    assert load_state(path) == UpdateState()
    assert may_check(path, TODAY)
    assert not may_check(path, TODAY)


def test_no_check_if_the_date_cannot_be_saved(tmp_path):
    assert not may_check(tmp_path / "missing" / "update.json", TODAY)


def test_an_unfinished_save_keeps_the_old_state(tmp_path, monkeypatch):
    path = tmp_path / "update.json"
    save_state(path, UpdateState("2027-01-01", "1.2.1"))

    def fail(*_):
        raise OSError

    monkeypatch.setattr(update.os, "replace", fail)
    assert not may_check(path, TODAY)
    assert load_state(path) == UpdateState("2027-01-01", "1.2.1")


CONTENT = b"MZ new program" * 10_000
RELEASE = Release("1.3.0", URL, len(CONTENT), hashlib.sha256(CONTENT).hexdigest())
STORED = "https://release-assets.githubusercontent.com/github-production-release-asset/1/2?sig=a%2Fb&x=[1]"


class FakeCurl:
    """Stands in for subprocess.Popen, so that no test ever uses the internet."""

    def __init__(self):
        self.answers = []  # bytes, or an exit code with bytes
        self.calls = []
        self.killed = 0

    def __call__(self, arguments, **options):
        self.calls.append((arguments, options))
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        code, content = answer if isinstance(answer, tuple) else (0, answer)
        process = type("Process", (), {})()
        process.stdout = io.BufferedReader(io.BytesIO(content))
        process.wait = lambda: code
        process.kill = lambda: setattr(self, "killed", self.killed + 1)
        return process

    @property
    def urls(self):
        return [arguments[arguments.index("--url") + 1] for arguments, _ in self.calls]


@pytest.fixture
def curl(monkeypatch):
    fake = FakeCurl()
    monkeypatch.setattr(update.subprocess, "Popen", fake)
    return fake


def redirect(url=STORED, status=302):
    return f"{status} {url}".encode()


def test_curl_comes_from_the_windows_folder():
    path = Path(curl_path())
    assert path.is_absolute() and path.name == "curl.exe" and path.parent.name.lower() == "system32"


def test_check_asks_github_once_and_finds_the_release(curl, tmp_path):
    curl.answers = [answer()]
    path = tmp_path / "update.json"
    assert check(path, "1.2.1", TODAY, Stopper()) == Release("1.3.0", URL, 11_000_000, SHA256)
    assert curl.urls == ["https://api.github.com/repos/suspectedesp/beatfinder/releases/latest"]
    assert check(path, "1.2.1", TODAY, Stopper()) is None
    assert len(curl.calls) == 1


def test_curl_is_called_safely(curl, tmp_path):
    curl.answers = [answer(), redirect(), CONTENT]
    check(tmp_path / "update.json", "1.2.1", TODAY, Stopper())
    download(RELEASE, tmp_path / "new.part", Stopper())
    for arguments, options in curl.calls:
        assert arguments[:2] == [curl_path(), "--disable"]
        assert {"--silent", "--fail", "--tlsv1.2", "--globoff", "--max-time", "--max-filesize"} <= set(arguments)
        assert arguments[arguments.index("--proto") + 1] == "=https"
        assert arguments[arguments.index("--user-agent") + 1] == "Beatfinder"
        assert not {"--insecure", "-k", "--ssl-no-revoke", "--location", "-L"} & set(arguments)
        assert not any("1.2.1" in argument for argument in arguments)  # the installed version is not sent
        assert not options.get("shell")
        assert options["creationflags"] == subprocess.CREATE_NO_WINDOW


def test_the_date_is_saved_before_the_request(curl, tmp_path, monkeypatch):
    path = tmp_path / "update.json"
    seen = []

    def ask(arguments, **options):
        seen.append(load_state(path).last_check)
        raise FileNotFoundError

    monkeypatch.setattr(update.subprocess, "Popen", ask)
    assert check(path, "1.2.1", TODAY, Stopper()) is None
    assert seen == ["2027-01-02"]


def test_no_request_if_the_date_cannot_be_saved(curl, tmp_path):
    assert check(tmp_path / "missing" / "update.json", "1.2.1", TODAY, Stopper()) is None
    assert not curl.calls


@pytest.mark.parametrize("answers", [
    (6, b""), (22, b""), (28, answer()[:50]), (28, answer()), b"", b"x" * 6_000_000, FileNotFoundError(), PermissionError(),
])
def test_a_failed_check_finds_nothing(curl, tmp_path, answers):
    """No internet, an error page, a timeout, too much text, no curl.exe or a blocked one."""
    curl.answers = [answers]
    assert check(tmp_path / "update.json", "1.2.1", TODAY, Stopper()) is None


def test_a_stopped_check_asks_nobody(curl, tmp_path):
    stopper = Stopper()
    stopper.stop()
    assert check(tmp_path / "update.json", "1.2.1", TODAY, stopper) is None
    assert not curl.calls


def test_download(curl, tmp_path):
    curl.answers = [redirect(), CONTENT]
    part, seen = tmp_path / "Beatfinder.exe.part", []
    download(RELEASE, part, Stopper(), seen.append)
    assert part.read_bytes() == CONTENT
    assert curl.urls == [URL, STORED]
    assert seen == sorted(seen) and seen[-1] == len(CONTENT) and len(seen) > 1


@pytest.mark.parametrize("answers", [
    [redirect("https://evil.com/Beatfinder.exe")],
    [redirect("http://release-assets.githubusercontent.com/x")],
    [redirect("https://githubusercontent.com.evil.com/x")],
    [redirect("https://x.githubusercontent.com.evil.com/x")],
    [redirect("https://x.githubusercontent.com@evil.com/x")],
    [redirect("https://evil.com/x.githubusercontent.com/")],
    [redirect("https://evilgithubusercontent.com/x")],
    [redirect("https://x.githubusercontent.com:8080/x")],
    [redirect("https://x.githubusercontent.com/x y")],
    [redirect(status=200)],
    [redirect("", 200)],
    [b""],
    [(22, b"404 ")],
    [redirect(), CONTENT[:-1]],
    [redirect(), CONTENT + b"x"],
    [redirect(), b"X" + CONTENT[1:]],
    [redirect(), b""],
    [redirect(), (28, CONTENT[:1000])],
    [redirect(), (56, CONTENT)],
    [FileNotFoundError()],
    [redirect(), PermissionError()],
])
def test_after_a_failed_download_nothing_is_left(curl, tmp_path, answers):
    curl.answers = list(answers)
    with pytest.raises(UpdateError):
        download(RELEASE, tmp_path / "Beatfinder.exe.part", Stopper())
    assert not curl.answers
    assert not list(tmp_path.iterdir())


def test_a_file_that_is_too_large_is_stopped_at_once(curl, tmp_path):
    curl.answers = [redirect(), CONTENT * 50]
    seen = []
    with pytest.raises(UpdateError):
        download(RELEASE, tmp_path / "new.part", Stopper(), seen.append)
    assert curl.killed and seen[-1] <= len(CONTENT)


def test_a_drive_that_saves_something_else_is_noticed(curl, tmp_path, monkeypatch):
    curl.answers = [redirect(), CONTENT]

    def damage(file):
        os.lseek(file, 0, os.SEEK_SET)
        os.write(file, b"broken")

    monkeypatch.setattr(update.os, "fsync", damage)
    with pytest.raises(UpdateError):
        download(RELEASE, tmp_path / "new.part", Stopper())
    assert not list(tmp_path.iterdir())


def test_a_write_protected_folder_is_named(curl, tmp_path):
    curl.answers = [redirect(), CONTENT]
    (tmp_path / "new.part").mkdir()  # Windows refuses to open a folder for writing, as in a protected one
    with pytest.raises(WriteProtected):
        download(RELEASE, tmp_path / "new.part", Stopper())


def test_stopping_ends_a_download_that_hangs(monkeypatch, tmp_path):
    """With a real process, because reading from it blocks."""
    real, started = subprocess.Popen, []

    def hang(arguments, **options):
        code = f"import sys, time; sys.stdout.write({redirect().decode()!r})" if not started else (
            "import sys, time; sys.stdout.write('MZ'); sys.stdout.flush(); time.sleep(60)")
        started.append(real([sys.executable, "-c", code], **options))
        return started[-1]

    monkeypatch.setattr(update.subprocess, "Popen", hang)
    stopper, errors = Stopper(), []

    def run():
        try:
            download(RELEASE, tmp_path / "new.part", stopper)
        except UpdateError as error:
            errors.append(error)

    thread = threading.Thread(target=run)
    thread.start()
    end = time.monotonic() + 10
    while not (tmp_path / "new.part").exists():
        assert time.monotonic() < end
        time.sleep(0.01)
    stopper.stop()
    thread.join(5)
    assert not thread.is_alive() and errors
    assert started[-1].poll() is not None
    assert not (tmp_path / "new.part").exists()


@pytest.fixture(params=["Beatfinder.exe", "Beatfinder (1).exe"])
def program(request, tmp_path):
    """The folder of an installed Beatfinder with a finished download."""
    program = tmp_path / request.param
    program.write_bytes(b"old")
    part_of(program).write_bytes(b"new")
    (tmp_path / "config.json").write_bytes(b'{"note": "mine"}\r\n')
    (tmp_path / "marks.json").write_bytes(b'{"x|140|gmin": {}}')
    save_state(tmp_path / "update.json", UpdateState("2027-01-02", "1.2.0"))
    return program


@pytest.fixture
def lock(monkeypatch):
    calls = []
    monkeypatch.setattr(update.windows, "release", lambda name: calls.append(("release", name)))
    monkeypatch.setattr(update.windows, "claim", lambda name: calls.append(("claim", name)))
    return calls


@pytest.fixture
def started(monkeypatch, lock):
    calls = []

    def start(arguments, **options):
        lock.append("start")
        calls.append((arguments, options, Path(arguments[0]).read_bytes()))

    monkeypatch.setattr(update.subprocess, "Popen", start)
    return calls


def files(program):
    return {path.name: path.read_bytes() for path in program.parent.iterdir()}


def run_install(program):
    install("1.3.0", program, program.with_name("update.json"), ["--root", "E:/My Beats"], "Beatfinder")


def test_install_replaces_the_program_and_starts_it(program, started, lock):
    before = files(program)
    run_install(program)
    old = f"{program.stem}.old.exe"
    assert files(program) == {
        program.name: b"new", old: b"old", "config.json": before["config.json"], "marks.json": before["marks.json"],
        "update.json": files(program)["update.json"],
    }
    assert load_state(program.with_name("update.json")) == UpdateState("2027-01-02", "1.3.0")
    (arguments, options, content), = started
    assert arguments == [str(program), "--root", "E:/My Beats"] and content == b"new"
    assert options["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1" and options["env"]["PATH"] == os.environ["PATH"]
    assert lock == [("release", "Beatfinder"), "start"]  # otherwise the new one would think it is already open


def without_download(content, program):
    return {name: data for name, data in content.items() if name != part_of(program).name}


@pytest.mark.parametrize("failing", [1, 2])
def test_if_renaming_fails_everything_is_as_before(program, started, lock, monkeypatch, failing):
    before, real, calls = files(program), os.replace, []

    def replace(source, target):
        calls.append(source)
        if len(calls) == failing:
            raise PermissionError
        real(source, target)

    monkeypatch.setattr(update.os, "replace", replace)
    with pytest.raises(UpdateError):
        run_install(program)
    assert files(program) == without_download(before, program)
    assert not started and not lock


def test_if_the_state_cannot_be_saved_everything_is_as_before(program, started, lock, monkeypatch):
    before = files(program)

    def fail(*_):
        raise OSError

    monkeypatch.setattr(update, "save_state", fail)
    with pytest.raises(UpdateError):
        run_install(program)
    assert files(program) == without_download(before, program)
    assert not started


@pytest.mark.parametrize("quarantined", [False, True])
def test_if_the_new_program_does_not_start_everything_is_as_before(program, lock, monkeypatch, quarantined):
    before = files(program)

    def block(arguments, **_):
        if quarantined:
            program.unlink()  # the virus scanner has moved it away
        raise OSError(225, "virus")

    monkeypatch.setattr(update.subprocess, "Popen", block)
    with pytest.raises(UpdateError):
        run_install(program)
    assert files(program) == without_download(before, program)
    assert lock == [("release", "Beatfinder"), ("claim", "Beatfinder")]


def test_an_old_leftover_is_replaced(program, started, lock):
    program.with_name(f"{program.stem}.old.exe").write_bytes(b"older")
    run_install(program)
    assert files(program)[f"{program.stem}.old.exe"] == b"old"


def test_leftovers_are_deleted(program):
    old, other = program.with_name(f"{program.stem}.old.exe"), program.with_name("Other.old.exe")
    old.touch()
    other.touch()
    delete_part(program)
    delete_old(program)
    assert not old.exists() and not part_of(program).exists()
    assert other.exists() and program.exists()
    delete_part(program)  # nothing there is no error
    delete_old(program)


def test_an_old_program_that_is_still_closing_is_deleted_a_little_later(program):
    old = program.with_name(f"{program.stem}.old.exe")
    old.touch()
    file = old.open()  # Windows does not delete open files
    threading.Timer(0.3, file.close).start()
    delete_old(program, seconds=5)
    assert not old.exists()


def test_a_locked_leftover_is_not_an_error(program):
    old, part = program.with_name(f"{program.stem}.old.exe"), part_of(program)
    with old.open("w"), part.open():
        delete_part(program)
        delete_old(program, seconds=0.2)
        assert old.exists() and part.exists()


def test_only_the_exe_updates_itself(monkeypatch, tmp_path):
    assert running_program() is None
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Beatfinder (1).exe"))
    assert running_program() == tmp_path / "Beatfinder (1).exe"
