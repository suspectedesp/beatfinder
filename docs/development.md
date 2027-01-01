# Development

Needs Windows and Python 3.11 or newer.

```
setup_windows.bat                                             Create .venv and install what Beatfinder needs
.venv\Scripts\python -m pip install -r requirements-dev.txt   Also install the test and build tools
.venv\Scripts\python -m pytest                                Run the tests, all in one process or the window tests hang
.venv\Scripts\python main.py --root E:\Beats                  Search another folder without changing config.json
build_windows.bat                                             Build dist\Beatfinder.exe
```

## Files in `core`

| File | What it does |
|---|---|
| `app.py` | The main window, and everything that happens in it |
| `config.py` | `config.json` |
| `dialogs.py` | The small windows: new tag, tooltip, shortcuts, updates |
| `files.py` | Writes files safely, and the ZIP |
| `fingerprint.py` | Recognizes a renamed beat by its content |
| `groups.py` | Puts the versions of a beat together, and sorts |
| `location.py` | Finds the beat folder again when the drive has another letter |
| `marks.py` | Stars and tags in `marks.json` |
| `parser.py` | Title, BPM and key from a file name |
| `preview.py` | Plays beats |
| `project.py` | Finds the FL Studio project of a beat |
| `scanner.py` | Finds the beats in a folder |
| `search.py` | The search fields and filters |
| `text.py` | Compares and shortens text |
| `theme.py` | Colours, fonts and icons |
| `update.py` | Looks for a new `.exe`, checks it and replaces the old one |
| `version.py` | The version, also read by `Beatfinder.spec` |
| `waveform.py` | The waveform and the marked part |
| `windows.py` | Calls to Windows: copy, drag, Explorer, only one open window |

## What must never change

- Beatfinder never changes a beat.
- `normalize`, `beat_title`, `parse_name`, `group_key` and the order of `OLD_SPELLINGS` decide the entries in `marks.json`, such as `märchen|140|gmin`. If you change what they return, stars and tags are lost unless you carry the old entries over. `normalize` also decides which folders `exclude_folders` skips.
- Two Beatfinders can run at the same time while the first one still saves a ZIP without its window. Each writes its own unfinished ZIP.

## The updater

- **`curl.exe`, not `urllib`:** `Beatfinder.spec` leaves out `ssl` and `_socket`, so that the `.exe` starts faster. `urllib` works with `main.py`, but not in the `.exe`. `curl.exe` is called with its full path in the system folder, never with `--insecure` or `--location`. The only redirect is checked by hand and may only lead to `*.githubusercontent.com`.
- **No imports after the replacement:** the running program loads its modules from the file under its own name, and that is another file by then. Everything is imported before, and the program ends at once.
- **`PYINSTALLER_RESET_ENVIRONMENT=1`** is set for the new process. Otherwise it may use the temporary folder of the old one, which is about to be deleted.
- **The name is released** before the new version starts. Otherwise it would only bring the old window to the front.

A release is installed only if all of this is true:

- It is the latest one, and neither a draft nor a pre-release
- Its tag looks exactly like `v1.3.0`, is higher than the installed version, and is not the one `update.json` names as installed
- Exactly one file is called `Beatfinder.exe`, is completely uploaded and has at most 100 MB
- Its address is `https://github.com/suspectedesp/beatfinder/releases/download/<tag>/Beatfinder.exe`
- Size and SHA-256 of the download match what GitHub reports

Not tested yet: an update from a FAT32 stick, and pulling out the stick during the download. Use an empty stick for both.

## Release

Once: turn on two-factor login and, under `Settings` → `Releases`, `Enable release immutability`. Do not rename the account or the repository, older versions would keep asking at the old address.

Every time:

1. Raise `VERSION` in `core/version.py`.
2. Wait for the green tests, then run `build_windows.bat`.
3. Start `dist\Beatfinder.exe` and compare the version in the `Shortcuts` window.
4. Create the release as a **draft** with the tag `v` + `VERSION`, such as `v1.3.0`.
5. Attach `dist\Beatfinder.exe` under exactly this name. Without it, nobody gets the update.
6. Check it again, then publish it as the latest release. With immutability on, files cannot be added later.
