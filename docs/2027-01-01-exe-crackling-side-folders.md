# Zombie .exe, Crackling and Side Folders – Implementation Plan

> **For Claude Code:** Work through the tasks in order and tick off the steps (`- [ ]`), with `superpowers:executing-plans`. Write the tests of a task first, see them fail, then write the code. Commit after each task. Work on a new branch `fix/three-annoyances`.

**Status on 2027-01-01:** checked against the code and the stick, in progress on `fix/three-annoyances`.

**Goal:** fix three things that are annoying when Beatfinder is used from the USB stick.

**Based on:** the project folder on 2027-01-01, version 1.3.0, last commit `5a36611`.

**Tech stack:** as before, no new dependency.

## Overview

| Task | What annoys | Cause | How sure? | Size |
|---|---|---|---|---|
| 1 | Files in `Audio`, `Backup` and stem folders are listed as beats, and so are single stem files | Every new `Beatfinder.exe` writes its own `config.json`, and the default list has no `Audio`. `Backups` and `Drum Stems` are missed too, and nothing looks for stems in file names | Certain, tried with today's code and on the stick | Small |
| 2 | Crackling from the stick, mostly when jumping with `R` | The sound thread reads the beat from the stick while another thread reads the same whole file for the waveform | Possible. The code does this, but reading at the same time slowed the stick only a little | Medium |
| 3 | A deleted `.exe` comes back broken until a restart | Windows has marked it as deleted, but some program still has it open. Which one is unknown | The mechanism is certain, the program has to be found | Small, maybe no code |

The tasks are independent. Step A of task 3 comes first, because an `.exe` is stuck on the stick right now and a restart would destroy the evidence. Then task 1, which is certain. Tasks 2 and 3 both start with a check on the real stick, and the result decides what is built.

## Checked on the stick on 2027-01-01

Only by reading, nothing was changed.

- **Task 1:** with the default config, 1,530 of 2,591 files found are in `Audio` folders. With my own config the list has 404 beats, with and without the new rule.
- **Task 2:** small reads, as the player needs them, 480 for each way. Alone the slowest took 10 ms, during the waveform of the same beat 13 ms, and while the beat before was still being read 17 ms. Only 1, 2 and 3 of them took more than 10 ms. That alone hardly explains a lot of crackling.
- **Task 2:** the first 1 MB took 66 to 94 ms, and a whole MP3 of 6.6 MB 0.2 s.
- **Task 3:** `F:\test\Beatfinder.exe` is stuck. Windows answers `STATUS_DELETE_PENDING` when it is opened, so it is deleted, but still open somewhere. No `Beatfinder.exe` is running, and `PcaSvc` is running as usual.
- **Task 3:** McAfee (`mc-fw-host.exe`) kept the stick from being ejected five times on this day, twice of them since the restart at 20:27, and no other program did. So it has something open on the stick. Very likely it is the cause, but Windows only names the program and not the file.
- **Task 3:** Process Explorer found nothing for `Beatfinder.exe`, but nothing for `McAfee` either, although a running program had a file of McAfee loaded. The search did not work, so this result does not count.
- McAfee is the only virus scanner that is switched on. Windows still lists ReasonLabs too, but that is an old entry from 2024, it is not installed.

## Rules

- Beatfinder never changes a beat.
- Do not change `normalize`, `beat_title` or what `parse_name` returns. Stars and tags in `marks.json` depend on them.
- Ask me before anything is copied to, renamed on or deleted from the stick.
- Run `test_app`, `test_dialogs`, `test_single`, `test_tooltip`, `test_shortcuts` and `test_update_window` in one process, they hang otherwise. Run all tests once before you start, to know what is red already.
- Do not push, merge or release without asking me.

## Review focus

- A beat in its own folder called `Backup Plan 140bpm gmin` or `Audio Dope 140bpm` stays in the list. (Task 1)
- Someone whose beats really are in `Audio` can still get them, and no stars are lost. (Task 1)
- Selecting a beat and pressing play right away still shows its waveform. (Task 2)
- Holding `R` down: no frozen window, and only the last beat is read to its end. (Task 2)
- The stick is pulled out while a beat is read: the same message as today, no crash. (Task 2)

---

### Task 1: Always skip audio, backup and stem folders, and stem files

**Files:** modify `core/scanner.py`, `tests/test_scanner.py`, `README.md`

**Produces:** `is_side_folder(name: str) -> bool` and `is_stem_file(stem: str) -> bool` in `core/scanner.py`

**Why not just add `Audio` to the defaults?** That only helps a new `config.json`. Everyone who already has one would keep the old list. The rule is therefore built in, and `exclude_folders` comes on top as before. `DEFAULT_CONFIG` stays as it is.

**Rule for folders:** upper and lower case do not matter, and a number, date or `v2` at the end is ignored.

- The **last word** is `backup`, `backups`, `stem` or `stems`
- Or the **whole name** is `audio`. As a last word it would hit titles such as `3D Audio`.

| Skipped | Still searched |
|---|---|
| `Audio`, `audio_2`, `!Audio` | `Audio Dope 140bpm`, `3D Audio`, `Audiomack`, `Audio Files` |
| `Backup`, `Backups`, `_Backup`, `Backup v2`, `Backup 2026-12-29`, `night Backup` | `Backup Plan 140bpm gmin`, `Backup 140bpm gmin` |
| `Stems`, `STEM`, `Drum Stems`, `night_drive_stems`, `Vocal Stems 2` | `Systems`, `Brainstem`, `DrumStems` |

The table is only about the new rule for folders. `Stem*` in `exclude_folders` still skips everything that starts with `stem`.

**Rule for files** (decided on 2027-01-01): a file is skipped if the **last word** of its name is `stem` or `stems`. A number or `v2` at the end is ignored here too.

| Skipped | Still listed |
|---|---|
| `night 140bpm stems.wav`, `night 140bpm gmin_STEMS.wav`, `night 140bpm gmin (Stems).mp3` | `night 140bpm gmin.wav` |
| `night 140bpm stem 3.wav`, `night 140bpm stems v2.wav`, `stems.wav` | `Stem Player 140bpm gmin.mp3`, `stems 140bpm gmin.mp3`, `Brainstem.mp3` |

`audio` and `backup` do not count in file names, only in folder names.

**How:** these patterns gave exactly the results of both tables with `fullmatch`:

```python
END = r"[\W\d_]*(?:v\d+)?[\W\d_]*"
SIDE_FOLDER = re.compile(rf"(?:.*[\W\d_])?(?:backups?|stems?){END}|[\W\d_]*audio{END}", re.IGNORECASE)
STEM_FILE = re.compile(rf"(?:.*[\W\d_])?stems?{END}", re.IGNORECASE)  # without the ending, like SHORT
```

- `scan` leaves out a folder if `is_excluded` **or** `is_side_folder` says so, in the same line that fills `dirnames`.
- `scan` leaves out a file if `is_stem_file(path.stem)` says so, next to `is_short`. It is then missing in `found` too, so a stem file no longer counts as another beat when `Open FL project` looks for the right project.
- The beat folder itself and everything in `search_folders` are never skipped, as today. That is the way out for someone with beats in `Audio`: add it to `search_folders`, or choose it as the beat folder. No new setting.
- Stars and tags of beats that disappear from the list stay in `marks.json`.

- [x] Tests:
  - every name of the table, as a parametrized `test_is_side_folder`
  - every name of the second table, as a parametrized `test_is_stem_file`
  - `night 140bpm gmin.mp3` next to `night 140bpm gmin stems.wav`: only the first is in `beats` and in `found`
  - `Beats/x.mp3`, `Beats/a/Audio/kick.wav`, `Beats/a/Backups/old.mp3` and `Beats/a/Drum Stems/hat.wav` with an **empty** `exclude_folders`: only `x` is listed, and `found` has no other beat either
  - `Audio` in `search_folders`: its beats are listed, but not those in `Audio/Backup`
  - a `.flp` in `Backups` is not in `projects`
  - the existing scanner and config tests stay green unchanged
- [x] See them fail, implement, see them pass
- [x] README: name the built-in folders and the way out under `What is not shown`, and mention them in the row of `exclude_folders`. Name the stem files there too, with an example
- [ ] Ask me, then add `Renders` to `exclude_folders` in my own `config.json`, the one in the project and the one in `dist`. Today no listed beat is in such a folder
- [x] Commit: `always skip audio and backup folders and stems`

**Not built in:** `Renders`. I have no finished beats in there, but other people who use Beatfinder may. That is why it only goes into my own `config.json`.

**Not recognized:** single tracks without the word, such as `night 140bpm_Kick.wav`, and names with something after it, such as `night stems 140bpm gmin.wav`.

---

### Task 2: No crackling from the stick

#### What happens today

1. `Preview.play` opens the file with `mixer.music.load(path)`. The sound thread then reads it piece by piece **while it plays**. A trace on Linux showed this for MP3 and WAV.
2. 150 ms later, `App._load_waveform` starts `Preview.waveform`, which reads and decodes the **whole** file, about 8 MB for an MP3 of 3:20 at 320 kbit/s. Both now wait for the same stick.
3. Windows wants new sound about every 10 ms. If the stick answers later, there is a gap, and that is the crackling.
4. Each `R` starts this again with a file Windows has not read yet. A waveform that has already started is read to its end, even if nobody needs it any more.

This also fits if the crackling stops after a few seconds: by then the whole file is in the memory of Windows.

**A larger buffer alone is not the fix.** With the normal Windows sound output (WASAPI), SDL keeps only the short buffer of the device, whatever `mixer.init(buffer=…)` says.

**Do not play from `BytesIO` either.** pygame needs the Python lock for every read from it, so a busy window could make the sound crackle instead.

#### Step A: Check the cause

- [ ] Write a throwaway script outside the project that plays 20 random beats from the stick, 2 seconds each, in these four ways. Use other beats for each way, because Windows remembers files it has read. Ask me to listen and count:

| | Way | If it stays clean |
|---|---|---|
| A | As today, with the waveform thread | The crackling only happens in the app. Look at the window next |
| B | Without the waveform | Reading at the same time is the cause → step B |
| C | Read the whole file, then play it, with the waveform | Reading from the stick is the cause → step B |
| D | As A, with `SDL_AUDIODRIVER=directsound` and `mixer.init(buffer=4096)` | The buffer is too short → step C helps too |

- [ ] Write the numbers into this file
- [ ] **Stop and talk to me** if C crackles as much as A. Then the stick is not the cause, and step B would not help.

Also note **when** it happens. One short click exactly at the jump is something else: the old beat is cut off in the middle of a wave. See step D.

#### Step B: Read ahead, one reader at a time

**Files:** modify `core/preview.py`, `tests/test_preview.py`

**Produces:** `read_through(path: Path, wanted: Callable[[], bool] = lambda: True, most: int | None = None) -> bool` in `core/preview.py`. It reads the file in pieces of 256 KB and throws them away, so that Windows has them in memory. `False` if `wanted` became false in between. Raises `OSError`.

**How:**
- `play` reads the first 256 KB before `music.load`. That is about 6 seconds of MP3 or 1.5 seconds of WAV. 1 MB would hold up the window for 66 to 94 ms on the real stick.
- Then a thread reads the rest. It ends as soon as another beat is played or `stop` is called.
- `stop` waits until that thread has closed the file, at most 0.5 s. Windows does not delete a file that Python has open, and a stick that was pulled out must not freeze the window.
- `waveform` calls `read_through` before it decodes, with `wanted` and not `_closed`. So a beat that was only passed is dropped after one piece, not after the whole file.
- A new lock `_reading` lets only one of these two threads read at a time. The first 256 KB in `play` do not wait for it, otherwise the window could freeze.
- `play` must **not** cancel a waveform itself. The app already does that through `wanted`. Otherwise playing the selected beat would lose its waveform.
- An error while reading ahead is ignored. An error in the first 256 KB becomes the same `PreviewError` as today.

A quick version of this was tried on Linux: `test_preview.py` had the same results before and after, and with a simulated stick of 25 MB/s every beat started after 0.04 s. Whether it removes the crackling can only be heard on Windows.

- [ ] Tests:
  - `read_through` stops after the piece in which `wanted` turns false, and after `most` bytes
  - `play` has read the first 256 KB before `music.load` is called
  - `play(a)`, then `play(b)` while `a` is still being read: `a` is not read to its end, `b` is
  - `stop` ends the reading, and the file can be deleted right afterwards, 20 times in a row
  - `waveform` whose `wanted` turns false while reading returns `None`, and `mixer.Sound` is never called
  - `waveform(a)` is being read and `play(a)` is called: the waveform still arrives
  - `close` while a file is being read does not wait for the rest of it
  - file gone before `play`: `PreviewError` with the same text. File gone while reading ahead: nothing is raised
- [ ] See them fail, implement, see them pass
- [ ] Commit: `read beats ahead so that the stick does not interrupt the sound`

#### Step C: Longer buffer, only if it still crackles

- [ ] Repeat way A with the new code. If it is clean, skip this step
- [ ] On Windows, set `SDL_AUDIODRIVER` to `directsound` with `os.environ.setdefault`, so that the tests can still use `dummy`, and open the mixer with `buffer=4096`. With DirectSound the buffer does help. Sound then starts about 0.1 s later
- [ ] Check by ear that `Loop`, a marked part and jumping in the waveform still feel right
- [ ] Commit: `use a longer sound buffer`

#### Step D: Click at the jump, only if step A shows one

- [ ] In `stop`, call `mixer.music.fadeout(30)` and wait about 30 ms before the music is stopped. Do the same for the channel of a `LoadedBeat`
- [ ] Do not fade in, that would soften the first kick
- [ ] Test: after `stop`, nothing plays and the file can be deleted
- [ ] Commit: `fade out a beat before the next one`

---

### Task 3: The .exe that comes back

#### What probably happens

If a program still has a file open, Windows can only mark it as deleted. The name stays visible until the last program closes it. Until then, opening it fails, which looks like a broken `.exe`. A restart closes everything, and the file is gone. Microsoft describes [exactly this](https://devblogs.microsoft.com/oldnewthing/20220125-00/?p=106194).

On an NTFS drive, Windows 10 and 11 can remove the name at once. The stick was FAT32 when it was checked on 2026-12-31, which would explain why it is worse there.

**A running Beatfinder is probably not the reason**, because Windows normally refuses to delete a running `.exe`. Check it anyway. Likely ones are the virus scanner, Explorer, or the Windows service that checks programs for compatibility. Microsoft has documented [that one](https://learn.microsoft.com/en-us/troubleshoot/windows-server/performance/copying-exe-files-sharing-violation-error-folder-in-use) for older Windows versions.

#### Step A: Find the program

Next time it happens, **do not restart yet**:

- [ ] Is Beatfinder still running without a window? In PowerShell: `Get-Process Beatfinder*`
- [ ] Click `Eject` for the stick. If Windows refuses, this often names the program:
  ```powershell
  Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-PnP'; Id=225} -MaxEvents 5 | Format-List TimeCreated, Message
  ```
- [ ] If not, search for `Beatfinder.exe` in [Process Explorer](https://learn.microsoft.com/en-us/sysinternals/downloads/process-explorer) from Microsoft, started as administrator: `Find` → `Find Handle or DLL`
- [ ] Is the compatibility service turned off? `Get-Service PcaSvc`

Do not just pull the stick out. The deletion may not be finished, and the file would be back in full.

Then try to cause it, in a test folder on the stick:

| Test | If the file comes back |
|---|---|
| Copy `Beatfinder.exe` there, do **not** start it, delete it | It is not about running it: virus scanner or Explorer |
| Copy it, start it, close it, delete it | The normal case |
| The same with a copy of `C:\Windows\System32\curl.exe` | It is Windows, not Beatfinder |
| The same with `Beatfinder.exe` on the PC | It is not about the stick |

- [ ] Write the results into this file

#### Step B: Act on the result

| Found | What to do |
|---|---|
| `Beatfinder.exe` is still running | A real bug. Find out what keeps it alive after `App.close` (a thread, `Preview.close` or the ZIP), write a test in a second process like the one in `tests/test_single.py`, fix it |
| `PcaSvc` is disabled | Set it back to its normal start type. Ask me first, it is a Windows setting |
| Explorer | Turn off the preview pane, or close the window of that folder before deleting |
| Virus scanner | Wait for it to finish. Do **not** exclude the stick from scanning |
| Windows does it with every `.exe` | No fix in Beatfinder is possible, use step C |

- [ ] One more suspect, for a **folder** that cannot be deleted: FL Studio started with `Open FL project` may keep the folder of `Beatfinder.exe` as its working folder. Test it: open a project, close Beatfinder, delete the folder. If that is the reason, start projects with the folder of the project as the working folder (`cwd` in `os.startfile`, Python 3.10 or newer)

#### Step C: Avoid it while testing

- [ ] Without copying anything: run the `.exe` from the PC and only read the beats from the stick
  ```
  dist\Beatfinder.exe --root F:\
  ```
  This searches the folders from `dist\config.json`, and stars and tags come from `dist\marks.json`.
- [ ] If it has to be on the stick: rename the `.exe` first, such as to `old.tmp`, then delete it. If it gets stuck, the leftover is not called `Beatfinder.exe`, and a new build can be copied there at once. Try once whether this works on the stick
- [ ] If it does, add both ways to `Development` in the README and commit: `document how to test from the stick`

---

### Task 4: Check and clean up

- [ ] Run all tests, then `build_windows.bat`
- [ ] **Ask me to try the new `dist\Beatfinder.exe` from the stick:**
  - [ ] in a new folder without `config.json`: nothing from `Audio`, `Backup` or stem folders is listed, and no stem file
  - [ ] the number of beats with my normal `config.json` is the same as before, or I know every beat that is missing
  - [ ] press `R` 20 times, quickly and slowly: no crackling, no frozen window
  - [ ] the waveform appears for each beat that I stay on
  - [ ] `Loop`, a marked part and jumping in the waveform work as before
  - [ ] delete the test folder: the `.exe` is gone, or step C of task 3 works
- [ ] Update `docs/open-bugs.md`, which still says that no bug is open
- [ ] For the next release notes: audio, backup and stem folders and stem files are now always skipped, and how to search the folders anyway
