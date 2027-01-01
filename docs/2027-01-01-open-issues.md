# Open Issues – Implementation Plan

> **For Claude Code:** Work through the tasks in order and tick off the steps (`- [ ]`), with `superpowers:executing-plans`. Write the tests of a task first, see them fail, then write the code. Commit after each task and name the issue in the message. Work on a new branch `fix/open-issues`.

**Status on 2027-01-01:** all code is done, and all issues on GitHub are closed. The fix for #29 is in `main`, the ones for #27, #28 and #30 are in [PR #33](https://github.com/suspectedesp/beatfinder/pull/33), which is not merged yet. What is left is in task 8.

**Goal:** fix the open bugs #27 to #30. Mac support (#31) is not planned.

**Based on:** `main` at commit `0198392`, version 1.2.1. GitHub before the start: 5 open issues, 1 open pull request. If `main` is further by now, check first that the places named below still look the same.

**Specs:** the issues themselves. Where this plan differs from an issue, it says so.

**Tech stack:** as before, no new dependency.

## Overview

| Order | Issue | What goes wrong today | Reproduced? | Size |
|---|---|---|---|---|
| 1 | [#29](https://github.com/suspectedesp/beatfinder/issues/29) | `3 AM 140bpm` gets the key `amin` | yes | small, [PR #32](https://github.com/suspectedesp/beatfinder/pull/32) is waiting |
| 2 | [#27](https://github.com/suspectedesp/beatfinder/issues/27) | `Open FL project` opens the project of another beat | cause confirmed in the code | small |
| 3 | [#28](https://github.com/suspectedesp/beatfinder/issues/28) | An interrupted save empties `config.json` | yes, 0 bytes | small |
| 4 | [#30](https://github.com/suspectedesp/beatfinder/issues/30), part 3 | `._night 140bpm.mp3` is listed as a beat | yes | very small |
| 5 | #30, part 4 | `track 02.140bpm` gets 2 BPM | yes | medium, `marks.json` depends on it |
| 6 | #30, part 1 | A new start does nothing while a ZIP is saved | only read, needs Windows | small |
| 7 | #30, part 2 | Dialogs open on the wrong screen | only read, needs two screens | very small |
| 8 | – | Check by hand, update the docs | – | – |

Task 1 has to come before task 5, because both change the same lines in `core/parser.py`. All others are independent.

"Reproduced" means on Linux, without the window. The code ideas for tasks 2 to 5 were tried there on a throwaway copy of `main` without PR #32: the tests that need no window passed. Tasks 6 and 7 have not been run anywhere yet.

## Rules

- Beatfinder never changes a beat.
- Never change what `normalize`, `beat_title` or `parse_name` return without carrying over the old entries. Only tasks 1 and 5 touch `parse_name`, and both add to the **end** of `OLD_SPELLINGS`.
- Messages stay as they are.
- Run all tests once before you start, to know what is red already. Run `test_app`, `test_dialogs`, `test_single`, `test_tooltip` and `test_shortcuts` in one process, they hang otherwise.
- Do not push, merge, close issues or release without asking me.

## Review focus

- Stars and tags of `track 02.140bpm gmin` and `3 AM 140bpm` are still there after the update. (Tasks 1 and 5)
- `92.5bpm`, `92,5bpm`, `128.000bpm` and `128.125bpm` keep the BPM they have today. (Task 5)
- The mp3 and wav of one beat in the same folder still count as alone. (Task 2)
- A full stick while saving `config.json`: the old settings are still there, and saving works again once there is space. (Task 3)
- `._night.flp` is never opened as a project. (Task 4)

---

### Task 1: `3 AM` is not a key (#29)

**[PR #32](https://github.com/suspectedesp/beatfinder/pull/32) by 4onv already does this. Recommendation: take it instead of building it again.**

It was only read for this plan, not run. It looks complete:
- `am` after a number and before the BPM is no key, `night am 140bpm` stays `amin`, and `em` is left alone. That is what the issue suggests.
- The old spelling is added to the end of `OLD_SPELLINGS`, with a test for stars and tags.
- The README is updated, and only `core/parser.py`, `README.md` and two test files change.

Known and accepted: `night 2 am 140bpm` has no key any more either. The issue decides it this way, because the time and the key cannot be told apart there.

- [x] **You:** the tests on GitHub are waiting for your approval, because it is the first contribution of 4onv. Read the changes, then click `Approve and run workflows`
- [x] **You:** if they are green, merge it. This closes #29
- [x] Create `fix/open-issues` from the new `main`

If you do not want to merge it, build the same on the branch. The four points under "Done when" in #29 are the spec.

### Task 2: Do not open the project of another beat (#27)

**Files:** modify `core/scanner.py`, `core/app.py`, `tests/test_scanner.py`, `tests/test_app.py`

**Produces:** a new field `ScanResult.found: list[Beat]`, all beats **with** the duplicates that `beats` leaves out

**How:**
- `scan` keeps the list from before `remove_duplicates` as `found`.
- `App._collect_scan` builds `beats_in` from `result.found` instead of `self.beats`. `_is_alone` stays as it is.
- Hand over the beats, not finished group keys: `core/groups.py` imports `core/scanner.py`, so the other way round would be a circular import.

- [x] Tests:
  - scanner: `alpha 140bpm gmin.mp3` and `bravo 90bpm amin.mp3` in `X`, a newer `alpha 140bpm gmin.mp3` in `Y`: `beats` has one file in `X`, `found` has two
  - app, same files with both projects in `X`, `alpha 140bpm gmin.flp` is the newest: the button opens `bravo 90bpm amin.flp` for `bravo`
  - app, only the project of `alpha` in `X`: the button is greyed out for `bravo`
  - app, `night 140bpm gmin` as mp3 and wav alone in a folder with `whatever.flp`: the button opens it
  - the existing project tests pass unchanged, including `test_versions_in_one_folder_share_every_project_there`
- [x] See them fail (the mp3 and wav test is green from the start), implement, see them pass, commit

### Task 3: Keep `config.json` complete (#28)

**Files:** create `core/files.py`, `tests/test_files.py`; modify `core/config.py`, `core/marks.py`, `core/update.py`, `.gitignore`, `tests/test_config.py`, `tests/test_marks.py`, `tests/test_app.py`

**Produces:** `replace_text(path: Path, text: str) -> None` in `core/files.py`: writes `<name>.tmp`, then `flush`, `os.fsync`, `os.replace`. Raises `OSError`.

**How:**
- The same lines already exist in `marks._write` and `update.save_state`. Use the function in all three places instead of copying them a third time. What is written stays exactly the same.
- `config._write` catches the `OSError` as today, so the message does not change.
- A leftover `config.json.tmp` is never read, and the next save overwrites it.
- Five tests replace `core.marks.os.replace`, three in `test_marks.py` and two in `test_app.py`. They become `core.files.os.replace`.

- [x] Tests:
  - `replace_text` creates a new file, replaces an old one and leaves no `.tmp` behind
  - `os.fsync` fails with `OSError(28, "No space left on device")` during `remember_beats_folder`: `ConfigError` with `Move Beatfinder`, and `config.json` has the same bytes as before
  - after that, with the `.tmp` still there, saving and loading work again
  - the same with a failing `os.replace`
  - `test_missing_file_creates_default` stays green unchanged
- [x] Add `config.json.tmp` to `.gitignore`
- [x] See them fail, implement, see them pass, commit

### Task 4: Skip hidden macOS files (#30, part 3)

**Files:** modify `core/scanner.py`, `tests/test_scanner.py`, `tests/test_project.py`

**Produces:** `is_mac_file(filename: str) -> bool`, true if the name starts with `._`

**How:** `scan` skips these files before it reads anything from their name. `is_project` returns `False` for them as well, because macOS also creates `._night.flp`. That goes a little further than the issue, otherwise Beatfinder could open such a file as the newest project.

- [x] Tests:
  - `night 140bpm.mp3` and `._night 140bpm.mp3`: only the first is listed, and `found` from task 2 does not contain the second either
  - `.night 140bpm.mp3` is still listed, only `._` counts
  - `._night 140bpm.flp` is not in `projects`, and `newest_project` ignores it even if it is the newest
- [x] See them fail, implement, see them pass, commit

### Task 5: Read the BPM after a track number (#30, part 4)

**Files:** modify `core/parser.py`, `README.md`, `tests/test_parser.py`, `tests/test_marks.py`

**The suggestion in the issue is not enough.** With only one or two decimals, `track 02.140bpm` has no BPM at all, because a BPM may not start right after a dot. `128.000bpm` would lose its BPM too.

**Rule instead:** two digits from `00` to `59`, then a dot or comma, then **exactly** three digits from `100` to `299`: the three digits are the BPM. Everything else stays as today.

| Name | Today | After |
|---|---|---|
| `track 02.140bpm gmin` | 2 | 140 |
| `mix 12,140bpm gmin` | 12 | 140 |
| `x 92.5bpm`, `x 92,5bpm`, `x 92.50bpm` | 92 | 92 |
| `x 128.000bpm`, `x 128.125bpm` | 128 | 128 |
| `120.140bpm` | 120 | 120 |
| `v1.140bpm` | – | – |
| `track 02.92bpm` | 2 | 2, could also be decimals |

**How:** this pattern gave exactly these results:

```python
TRACK, AFTER_TRACK = r"[0-5]\d[.,]", r"[12]\d\d(?!\d)"
start = rf"(?:(?<![\d.,])|(?<={TRACK})(?={AFTER_TRACK}))"   # instead of (?<![\d.,])
number = rf"(?!{TRACK}{AFTER_TRACK}){NUMBER}"               # instead of NUMBER
```

- `_number_first` gets both as parameters with today's values as the default, because `OLD_SPELLINGS` uses it too and must not change. `_number_last` (`bpm140`) stays as it is.
- Keep the spelling from PR #32 under its own name and add it to the end of `OLD_SPELLINGS`. `recognize_times` has to stay on in both, the old and the new one.
- The issue wants to do this together with #29, so that there is only one new entry. Two entries are safer: whoever starts `main` in between saves marks with the number of the first one.
- The list then shows `track 02.` with the dot. That is fine.

- [x] Tests:
  - every row of the table, in `test_parser.py`
  - the title of `track 02.140bpm gmin` is `track02`
  - `marks.json` with `track|2|gmin` and `"spellings": 3`: star and tags are kept after `carry_over` and after loading again, and the only entry is `track02|140|gmin`
  - `3 AM 140bpm` still has no key, and its marks from before task 1 are kept
- [x] One sentence about the track number in the README, where the BPM spellings are listed
- [x] See them fail, implement, see them pass, commit

### Task 6: Start again while a ZIP is being saved (#30, part 1)

**Files:** modify `core/app.py`, `tests/test_single.py`

**Decision:** Beatfinder opens normally, and the old one finishes its ZIP in the background. The issue also allows a message, but then you would have to wait without knowing how long.

**How:** `run` calls `release(TITLE)` from `core/single.py` right after `window.mainloop()`. After an update, `_start` has already released the name. Doing it twice is harmless.

- [x] **First on Windows:** save a large ZIP, close the window, start Beatfinder again. If it opens already, stop here and write that into the issue
- [x] Test, in a second Python process, because the name belongs to a process: `run` with a fake `App` that starts a non-daemon thread waiting for `stdin` and then destroys the window. While that process is still running, `claim_elsewhere(name)` is `"True"`. Then close its `stdin` and wait for it
- [x] `test_zip_is_finished_even_if_the_window_is_closed` stays green
- [x] See it fail, implement, see it pass, commit

### Task 7: Dialogs on the right screen (#30, part 2)

**Files:** modify `core/dialogs.py`, `tests/test_dialogs.py`

**How:** in `show_centered`, the smallest position is `window.winfo_vrootx()` and `window.winfo_vrooty()` instead of 0, as in `core/tooltip.py`. This covers every dialog that uses `show_centered`: New tag, Shortcuts, the question about updates and the update window.

- [x] Tests, with replaced `winfo_…` methods, because GitHub has only one screen:
  - screens start at -1920, the main window is at -1000/90 with 800×600, the dialog is 200×100: `geometry` gets `+-700+256`
  - screens start at 0, the main window is partly outside at -500/-300, same sizes: `+0+0`
- [x] See the first one fail (the second is green from the start), implement, see them pass, commit

### Task 8: Check and clean up

- [x] Run all tests, then `build_windows.bat`
- [ ] **Ask me to try the new `dist\Beatfinder.exe`:**
  - [ ] #27: the four steps in the issue open the project of `bravo`
  - [ ] #28: choose another beat folder, restart, it is still chosen
  - [ ] #29 and #30: `3 AM 140bpm` and `track 02.140bpm gmin` are shown correctly, and their stars are still there
  - [ ] #30: close the window during a large ZIP and start again. Beatfinder opens, and the ZIP is complete
  - [ ] #30: with a second screen on the left, `F1` opens above the Beatfinder window
  - [ ] the four checks for #15, #16, #17 and #19 that are still open in `docs/open-bugs.md`
- [x] Update `docs/open-bugs.md`. It still says that no bug is open. Write down the results, the date and the commits
- [x] Push the branch. #27, #28, #30 and #31 are closed
- [x] Open a pull request: [PR #33](https://github.com/suspectedesp/beatfinder/pull/33)
- [ ] Merge it after the checks above
- [ ] The release is a separate step, see `docs/auto-update.md`. Some tests with a USB stick are still open there

## Not planned: Mac support (#31)

**Decided on 2027-01-01: no.** A signed app needs the Apple Developer Program, which costs [99 USD a year](https://developer-rno.apple.com/support/enrollment), and Beatfinder should not cost anything. Without signing it would be free, but macOS blocks the app at first, and everyone has to allow it by hand under Privacy & Security → [`Open Anyway`](https://support.apple.com/en-ph/guide/mac-help/mh40617). Almost every part that talks to Windows would need a replacement as well.

- [x] Close #31 as not planned
- [ ] Optional: write this into #31, it has no comment yet
