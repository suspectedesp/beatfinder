# Beatfinder

Finds beats in a folder or on a USB stick by name, BPM and key, plays them and shows them in Explorer. You can mark beats with a star and tags. The program only reads your beats, it never changes them.

![Beatfinder main window with the beat list, search and player](docs/previews_github/preview_beatfinder_v.1.2.0.png)

Everything it can do is in the [guide](docs/guide.md).

## Development

Needs Python 3.11 or newer.

```
setup_windows.bat                                             Create .venv and install what Beatfinder needs
.venv\Scripts\python -m pip install -r requirements-dev.txt   Also install the test and build tools
.venv\Scripts\python -m pytest                                Run the tests
.venv\Scripts\python main.py --root E:\Beats                  Search another folder without changing config.json
build_windows.bat                                             Build dist\Beatfinder.exe
```
