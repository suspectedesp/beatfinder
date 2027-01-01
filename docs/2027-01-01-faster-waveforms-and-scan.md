# Faster Waveforms and Scan – Implementation Plan

> **For Claude Code:** Work through the tasks in order and tick off the steps (`- [ ]`), with `superpowers:executing-plans`. Write the tests of a task first, then the code. Commit after each task. Work on a new branch `feature/faster-waveforms`.

**Goal:** no late waveforms, no frozen window, faster scans of a full USB stick. Then a few small updates around the project.

**Based on:** v1.2.0, commit `9dbc316`. If `main` is further by now, check first that the places named below still look the same.

**Tech stack:** as before. No new dependency, `pygame-ce` 2.5.9 is current.

## What is slow today

Measured on Linux from a fast disk, with MP3s of 3:20 at 320 kbit/s. A USB stick is probably slower.

| Problem | Today | Prototype | Task |
|---|---|---|---|
| Stepping through 9 beats, 5 per second: the last waveform is late, because all 9 are decoded one after another | 1.7 s | 0.5 s, like a single beat | 1 |
| Closing the window right after that | 1.7 s | 0.3 s | 1 |
| Marking a part of an MP3 freezes the window, because the beat is decoded again | 0.26 s | 0.001 s after a drag of 0.4 s | 2 |
| The scan asks Windows for date and size of every file separately | not measured | not tried | 3 |

After tasks 1 and 2, measured on 2026-12-31 on Windows with nine MP3s of about 7 MB from the stick, read before so that only the decoding counts:

| | Before | After |
|---|---|---|
| Last waveform after stepping through 9 beats | 1.6 to 1.7 s | 0.5 to 0.9 s |
| Closing the window right after that | 2.3 to 2.8 s | 0.03 to 0.6 s |
| Repeating a part after a drag of 0.6 s | 0.15 s | 0.001 s |

Not worth changing: the search. A full refresh of the list takes 0.05 s with 1,000 beats and 0.25 s with 5,000.

## Rules

- Beatfinder never changes a beat.
- Do not change `normalize`, `beat_title` or what `parse_name` returns. Stars and tags in `marks.json` depend on them.
- Nothing looks or behaves differently, except for the version number in task 4.
- Existing tests stay green. Only the fakes change: `SilentPreview.waveform` and `slow` in `test_late_waveform_of_another_beat_is_not_shown` get the new parameter, and `SilentPreview` gets a `prepare`.
- Run `test_app`, `test_dialogs`, `test_single`, `test_tooltip` and `test_shortcuts` in one process, they hang otherwise.
- `test_autoplay_skips_the_versions_of_a_closed_group` can fail depending on the keyboard focus, see `docs/open-bugs.md`. Run all tests once before you start, to know what is red already. On 2026-12-31 all 817 passed.

## Review focus

- A → B → A quickly: the waveform of A appears, and an old request never clears or replaces it. (Task 1)
- A beat that was exported again under the same name gets a new waveform after `Rescan`. (Task 1)
- The stick is pulled out during a right-drag: an error is shown and the beat that is playing goes on. (Task 2)
- Marked beats are not read again on every scan because their dates differ slightly. (Task 3)

---

### Task 1: Only decode what is still wanted

**Files:** modify `core/preview.py`, `core/app.py`, `tests/test_preview.py`, `tests/test_app.py`

**Produces:** `Preview.waveform(path: Path, wanted: Callable[[], bool] = lambda: True) -> Waveform | None`

**How:**
- `waveform` calls `wanted()` once it has the `_measuring` lock, and returns `None` without decoding if nobody needs the result any more.
- `close` sets `_closed` **before** it waits for the lock, so that waiting threads give up at once. The one that is decoding still finishes.
- In `App._load_waveform`, every request gets its own identity (a `threading.Event` is enough). `wanted` means "this is still the newest request". Comparing beats is not enough for A → B → A.
- A waveform that arrives late is remembered too, and shown if its beat is in the player again. Otherwise A → B → A would decode A twice and show it later than today. The newer request is then no longer wanted.
- `App` remembers finished waveforms by `Beat`, at most 200, and drops the oldest. `Beat` contains date and size, so a changed file counts as a new one. A known waveform appears at once, without `WAVEFORM_DELAY_MS`.
- Do not remember `None`, the stick may be back later.

- [x] Tests:
  - `wanted` returns `False`: result is `None` and `pygame.mixer.Sound` is never called
  - several threads wait while one is decoding, then `close()`: no other beat is decoded
  - going back to a beat shows its waveform at once, and `preview.asked` contains it only once
  - the same path with another date is asked again
  - A → B → A while the first A is still loading: the waveform of A is shown as soon as the first request has it, stays, and A is not decoded again
  - a beat without a waveform is asked again the next time
- [x] See them fail, implement, see them pass, commit

### Task 2: Decode during the right-drag

**Files:** modify `core/preview.py`, `core/app.py`, `tests/test_preview.py`, `tests/test_app.py`

**Produces:** `Preview.prepare(path: Path) -> None`: starts loading the beat into memory in a thread. Never raises, never touches what is playing. Does nothing if the beat is already loaded or being prepared.

**How:**
- `App._drag_section` calls `prepare(self.shown.path)` once the drag is longer than `CLICK_PIXELS`. A right click loads nothing.
- The thread uses the `_measuring` lock, so that the mixer is not closed meanwhile.
- `_load` takes the prepared beat if the path is the same, and waits for it if it is being decoded. If its thread still waits for the lock, for example behind the waveform of the same beat, `_load` decodes the beat itself, as today. If preparing failed, it loads as today, so the error message stays the same.
- Drop the prepared beat on `stop`, `close` and when another beat is prepared. It takes about 10 MB per minute of music.

A very quick drag still waits for the rest. That is fine, it is never longer than today.

- [x] Tests:
  - `prepare`, then `loop`: the file is decoded once, and the section is the same as without `prepare`
  - `loop` right after `prepare` waits and then plays
  - `prepare` with a file that is gone raises nothing; `loop` then raises `PreviewError`, and the playing beat goes on
  - `prepare` while another beat plays: it keeps playing, `position` moves on
  - `prepare(a)`, then `loop(b)` plays `b`
  - `loop` does not wait for a waveform that is still being measured
  - right-drag calls `prepare` once, a right click never
- [x] See them fail, implement, see them pass, commit

### Task 3: Read dates and sizes with the folder

**Skipped on 2026-12-31:** reading the dates took 0.03 s of a scan of 0.74 s, so there is too little to gain. Not measured right after plugging the stick in.

**Files:** modify `core/scanner.py`, `tests/test_scanner.py`

**Measure first**, on the real stick. Unplug it and plug it in again before each run, otherwise Windows answers from memory. Time these two for all beats:
- today: `path.stat()` for each file
- new: `os.scandir(folder)` once per folder, then `entry.stat()`

Also compare the results: `st_mtime` and `st_size` must be **exactly** equal. `Marks.read_new_files` compares them with `os.fstat`, and a tiny difference would mean that all marked beats are read again on every scan.

First look on 2026-12-31, without unplugging the stick (FAT32), so Windows may have answered from memory: 403 listed beats in 336 folders, `path.stat()` 0.033 s, `os.scandir` 0.023 s, the whole scan 0.74 s. All dates and sizes were equal. With about one beat per folder there is little to gain.

- [ ] Write both times and the number of beats into this file
- [ ] **Stop here and skip the rest of this task** if the new way saves less than about 20 % or if the values differ

**How:** keep `os.walk`, it already handles links, excluded and unreadable folders. For each folder that contains beats, list it once more with `os.scandir` and take date and size from the entries. If the listing or an entry fails, use `path.stat()` as today. Folders without beats are not listed twice.

- [ ] Tests:
  - date and size are the same as from `path.stat()`
  - `path.stat` is not called for ordinary beats
  - if the second listing fails, the beats are still there, with date and size
  - the existing tests for unreadable and disappearing folders stay green unchanged. They replace `os.scandir`, which is now called twice
- [ ] See them fail, implement, see them pass, commit

### Task 4: Version number

**Files:** create `core/version.py`; modify `core/shortcuts.py`, `Beatfinder.spec`, `tests/test_shortcuts.py`, `README.md`

- [x] `VERSION = "1.2.1"` in `core/version.py`, the only place for it
- [x] Show `Beatfinder 1.2.1` in muted text at the bottom of the Shortcuts window. `test_the_window_shows_every_shortcut` compares all texts, so extend it
- [x] Give the `.exe` the same version, visible in Windows under Properties → Details
- [x] One sentence in the README, commit

### Task 5: Tests on GitHub

**Files:** create `.github/workflows/tests.yml`; maybe modify `tests/test_app.py`

- [x] Run `pytest` on `windows-latest` with Python 3.13, which the setup installs, and 3.15, on every push and pull request. The runner has no sound card, so set `SDL_AUDIODRIVER=dummy`
- [x] Make `test_autoplay_skips_the_versions_of_a_closed_group` independent of the focus, then remove its note from `docs/open-bugs.md`
- [ ] It only runs after a push, so ask me before pushing the branch
- [ ] If tests that need the focus or real sound cannot run there, skip them only on GitHub and list them here. Do not spend long on this
- [ ] Commit

### Task 6: Check and clean up

- [x] Run all tests, then `build_windows.bat`
- [ ] **Ask me to try the new `dist\Beatfinder.exe`:**
  - [ ] hold the down arrow, stop: the waveform appears quickly
  - [ ] mark the hook of an MP3 with the right mouse button: no freeze
  - [x] the four checks for #15, #16, #17 and #19 in `docs/open-bugs.md`
- [ ] Update `docs/open-bugs.md` with the results, the date and the commit
- [ ] **Ask me before deleting anything:**
  - the folder `Claude outputs` (`beatfinder-preview.png`, `notes-1.2.0.md`), no Markdown file links to it
  - these branches on GitHub, all fully merged into `main`: `feature/beatfinder`, `feature/easier-setup`, `feature/hide-tags-multi-select-fl-project`, `feature/loop`, `feature/organize-beats`, `feature/readable-ui`, `ignore-shortcuts-with-ctrl-or-alt`, `keep-hidden-beat-in-player`
- [ ] Do not push, merge or release without asking me
