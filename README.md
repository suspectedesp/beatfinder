# Beatfinder

Finds beats in a folder or on a USB stick by name, BPM and key, plays them and shows them in Explorer. You can mark beats with a star and tags. The program only reads your beats, it never changes them.

![Beatfinder main window with the beat list, search and player](docs/previews_github/preview_beatfinder_v.1.2.0.png)

## Getting started

You need Windows 10 or 11.

**With `Beatfinder.exe`:** put it in any folder you like, for example on your USB stick, and double-click it. Nothing has to be installed. Windows may ask once whether you want to run a new `.exe`.

**With the project files:** download the project (on GitHub: `Code` → `Download ZIP`), extract the ZIP and double-click `start_windows.bat`. The first start sets everything up and needs the internet. If Python is missing, it offers to install it.

On the first start, Beatfinder asks where your beats are. Choose a folder or a whole USB stick, and that is all.

Beatfinder remembers the drive itself, not its letter. It finds your stick again even if Windows calls it `E:` today and `G:` tomorrow. If the stick is not plugged in, Beatfinder tells you. Plug it in and click `Rescan`.

To choose another folder later, click `Beat folder…` at the bottom right.

Beatfinder only runs once at a time. If you start it again, the open window comes to the front.

## Browsing

Without a search, Beatfinder shows all beats, the last changed one first. Click `NAME`, `BPM`, `KEY`, `FOLDER` or `DATE` to sort, click again to reverse the order.

BPM and key have their own columns, so `NAME` leaves them out: `night drive 140bpm f#min_2` is listed as `night drive_2`. `FOLDER` leaves out the last folder if it is only the beat's own. The player at the bottom shows the full name.

Text that does not fit ends with `…`. Rest the mouse on a name to see the whole file name, or on a folder or cut tags to see all of them.

**Versions** of a beat share one row, led by the newest. `+2` means there are two more: click it to open or close the group. Files belong together if title, BPM and key are the same, such as `night drive 140bpm f#min`, `night drive 140bpm f#min_2` and `night drive v3 140bpm f#min`. Files with neither BPM nor key are never grouped.

`Random beat` plays any beat from the current list. Beats with a hidden tag are never played, see [Searching](#searching).

With `Autoplay` next to the volume, the next beat in the list plays when one ends, in the order you see. It continues after a random beat too.

- Older versions are played only if their group is open.
- If several beats are selected, they stay selected while the music moves on.
- Files that cannot be played are skipped.
- The preview stops after the last beat, or if a search has hidden the playing beat.
- Autoplay is off each time Beatfinder starts.

With `Loop`, the playing beat starts again when it ends, for example while you write. If Autoplay is on too, Loop wins.

The player shows the waveform of the playing beat, or of the selected one if nothing plays. Click it to jump there. If the beat is not playing yet, it starts from there.

To repeat only a part, such as the hook, drag over the waveform with the **right** mouse button. The beat does not have to play yet: the part starts right away, and `Loop` turns on.

- The part is rounded to whole bars with the BPM of the beat, so it stays in time. Without a BPM it stays as you marked it.
- A left click inside the part jumps within it. A left click outside of it, or a right click on the waveform, returns to the whole beat.
- If you turn `Loop` off, the beat plays on to its end.
- With another beat, the marked part is gone, but `Loop` stays on. Beatfinder does not save marked parts, and Loop is off each time it starts.

## Searching

Fill in one or more fields. Several fields apply together.

| Field | Example | Meaning |
|---|---|---|
| Name | `night`, `nightdrive`, `drive night` | A part is enough. Upper/lower case, spaces, symbols, umlauts, accents and word order do not matter: `marchen` and `maerchen` both find `Märchen`. |
| BPM | `140` | Exactly this BPM, as long as `BPM TO` is empty. Decimals such as `92.5` or `92,5` are accepted, but only the whole number counts. |
| BPM TO | `130` and `150` | With both fields filled in: everything from 130 to 150, both ends included. Alone: everything up to this BPM. Decimals work as in `BPM`. |
| Key | `f#min` | Choose from the list. Flat keys are shown as sharps (`bbmin` is `a#min`). |

BPM and key come from the file name, such as `night drive 140bpm f#min.mp3`. `140 bpm`, `140-bpm`, `140_bpm`, `bpm140` and `BPM 140` work too, but a number without `bpm` does not count. In `track 02.140bpm`, `02.` is a track number and the BPM is 140. If they are missing there, the folder name counts, as long as it matches the beat.

These spellings of the key are understood, in upper or lower case:

| Part | Spellings |
|---|---|
| Sharp and flat | `f#min` or `f♯min`, `bbmin` or `b♭min` |
| Minor | `f#min`, `f#minor`, `f#moll`, and `f#m` right before or after the BPM |
| Major | `cmaj`, `cmajor`, `cdur` |
| Between note and `min`, `moll`, `dur` … | nothing, a space, `-` or `_`, such as `C-Dur` |

Before the BPM, `am` after a number belongs to the title. Beatfinder shows `3 AM 140bpm` as `3 AM` with no key. In `night am 140bpm`, `am` still means A minor.

German note names such as `cis moll`, `es dur` or `h moll` are not understood. `b moll` and `b dur` do not count as a key either, because the German B is another note than the English one.

The buttons below the fields narrow the list further: `★ Favourites`, `No BPM/key` (one of the two is missing) and `All tags`. `Clear` resets the fields, these filters and the hidden tags. If nothing is found, Beatfinder lists what is switched on, and `Clear search` below it does the same as `Clear`.

`Hide tags` next to them removes beats from the list, such as everything tagged `used` or `sold`. Click a tag in its menu to hide it, click it again to show its beats. The button always says how many tags are hidden.

- One hidden tag is enough to hide a beat, with all its versions.
- The tag chosen in `All tags` is shown even if it is hidden. Other hidden tags still count: `for Juli` with `used` hidden shows what is still free for Juli.
- If you give a beat a hidden tag, it stays in the list until you search, sort or rescan, so you can undo a wrong click. `Random beat` skips it at once.
- Beatfinder does not remember hidden tags after a restart.

## Stars and tags

Click `☆` to mark a favourite. Right-click a beat to choose its tags or add a new one. Stars and tags belong to the beat with all its versions, so the next version you export has them too.

They are stored in `marks.json`, next to `Beatfinder.exe` (or next to `main.py`):

- Keep this file when you move or update Beatfinder.
- `Beatfinder.exe` and `main.py` each use the file next to them. Stars set in one do not appear in the other.
- You can rename, move or convert marked beats. After a new title, BPM or key, click `Rescan` or restart, and the star and tags are there again. If you rename only one of several versions, both beats have them.
- Beatfinder recognizes a renamed beat by its content. This does not work if you also export it again, edit it (including its MP3 tags) or move it to another drive before the next scan, or if several new files have the same content.
- A copy with another name gets no star or tags while the original is still there. If a beat is missing, for example because the stick is not plugged in, Beatfinder keeps its star and tags.
- Beats marked with an older version of Beatfinder have to be found by one scan before you rename them.

## Selecting several beats

Click a beat, then add or remove others with Ctrl+click. Shift+click selects everything from the first beat to the one you click, and Ctrl+A selects all rows you can see. A closed group stands for its newest version. The music keeps playing meanwhile.

- **Star and tags:** `F` gives all selected beats a star, or removes it if all of them have one. `T` or a right-click on one of them opens the tags for all: `✓` means that all have the tag, `–` that only some do. A click on `☆` or a right-click on another beat changes only that beat.
- **Copy and drag:** Ctrl+C copies all selected files. Dragging one of them drags all.
- **ZIP:** `Save as ZIP…` at the bottom puts the selected files into one ZIP, without folders. It appears as soon as two beats are selected. You can go on using Beatfinder meanwhile, and Explorer shows the ZIP when it is finished.

If one of the files is no longer there, nothing is copied, dragged or saved, and Beatfinder names the missing files.

A click without Ctrl or Shift selects one beat again. After a search, the selected beats that are still listed stay selected.

## Opening the FL Studio project

`Open FL project` at the bottom right opens the newest `.flp` in the folder of the beat. Subfolders and other folders do not count. If there is none, the button is greyed out. If you saved the first project of a beat after the last scan, click `Rescan`.

If a folder contains different beats, only a project with the title of the beat counts, such as `Gameboy_2.flp` for `Gameboy 160bpm bmin.mp3`. If its name contains a BPM or key, they have to be the same too.

## Keys in the result list

| Key | Effect |
|---|---|
| Space | Play / stop |
| Up / down | Change the beat, a running preview follows |
| Right / left | Open / close the versions |
| `F` | Set or remove the star of all selected beats |
| `T` | Choose tags for all selected beats |
| `R` | Play a random beat |
| Enter or double-click | Show in Explorer |
| Ctrl+A | Select all rows you can see |
| Ctrl+C | Copy the selected files, to paste them with Ctrl+V into Explorer, Discord or a mail |
| F1 | Show all keys and mouse gestures. The `Shortcuts` button at the top right does the same |

Up and down also work after you click a button or type in a search field, without clicking the list again. `Ctrl+C` copies the selected beats, for a closed group that is the newest version. In a search field, `Ctrl+C` and `Ctrl+A` copy and select the text instead. Space and Enter always mean one beat: if several are selected, the one you clicked first. `R` works without selecting a beat first, except while the cursor is in a search field, where it types the letter.

You can also drag the selected beats out of the list with the mouse and drop them into Explorer, Discord or another program. This always copies the files, your beats stay where they are. A beat that is not selected is dragged alone.

The version of Beatfinder is at the bottom of the `Shortcuts` window, and in the properties of `Beatfinder.exe` under `Details`.

The bar at the bottom shows how far the beat has played. Click it to jump to a position, or drag it.

## What is not shown

- Folders from `exclude_folders`
- Folders with exported tracks or old versions: those called `Audio`, and those with `Backup`, `Backups`, `Stem` or `Stems` as the last word, such as `Drum Stems`. A number, date or `v2` may follow (`Backup 2026-12-29`). `Backup Plan 140bpm gmin` and `3D Audio` are searched. If your beats are in such a folder, add it to `search_folders` or choose it as the beat folder.
- Stem files, which have `stem` or `stems` as the last word of the name (`night drive 140bpm stems.wav`). A number or `v2` may follow (`night drive 140bpm stem 3.wav`). Anywhere else it is part of the title, so `Stem Player 140bpm gmin.mp3` is listed.
- YouTube Shorts, which are files with `SHORT` in capital letters at the end of the name (`Destiny_SHORT.mp3`). A version number may follow (`Destiny_SHORT_2.mp3`). Anywhere else `SHORT` is part of the title, so `LIFE IS SHORT 140bpm gmin.mp3` is listed.
- Duplicate file names: each name is listed only once, with its newest file, no matter which folder it is in. If a beat exists as mp3 and wav, the mp3 is listed, unless it is more than 10 minutes older than the wav.

If Windows cannot read a folder, for example because the USB stick is damaged or access is denied, Beatfinder still lists all other beats. The top right then says how many folders could not be read, and `Show folders` lists them. If the whole stick disappears during the search, Beatfinder tells you instead of showing half a list.

## Updates and privacy

`Beatfinder.exe` can update itself. It asks once whether it may. Until you say `Yes`, it does not use the internet at all. You can change your answer at any time: `Shortcuts` → `Look for updates once a day`.

If you allow it, Beatfinder looks for a new official release when you start it, at most once a day. If there is one, it downloads it, checks it and restarts. Your stars, tags and settings stay. `Not now` stops the download until another day. While a beat plays or a dialog is open, nothing is interrupted: a button `Update to …` appears at the top instead.

- **Where it connects:** only to GitHub (`api.github.com`, `github.com` and `githubusercontent.com`), with the `curl.exe` of Windows.
- **What GitHub receives:** your IP address, as with any website, and the program name `Beatfinder`. GitHub also counts downloads. See [GitHub's privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).
- **What is never sent:** your name, an ID, the installed version, or anything about your beats, folders and tags.
- **What is saved:** your answer in `config.json`, and the date of the last check and the last installed version in `update.json`. You can delete `update.json` at any time.
- **Safety:** a download is only started if its size and SHA-256 checksum match what GitHub reports. Beta versions and older versions are never installed.

During an update, the old version stays next to the new one as `Beatfinder.old.exe` until the new one has started. If the new one ever fails to start, delete it and rename the old one back to `Beatfinder.exe`.

If you use the project files, Beatfinder never looks for updates. Use `git pull` or download the project again.

## Settings in `config.json`

You do not have to change anything here. Beatfinder creates the file on the first start, next to `Beatfinder.exe` (or next to `main.py`). To go back to the default settings, delete it. After a change, click `Rescan`.

| Setting | Default | Meaning |
|---|---|---|
| `beats_folder`, `beats_drive` | empty | Where your beats are. The `Beat folder…` button sets both. If you change `beats_folder` by hand, set `beats_drive` to `""` and write the path with `/`, such as `D:/Music`. |
| `check_for_updates` | empty | `yes` or `no`, only for `Beatfinder.exe`. Empty means that it has not asked yet, see [Updates and privacy](#updates-and-privacy). |
| `search_folders` | `[]` | Search only these folders inside the beat folder, such as `["Beats", "Collabs"]`. Empty means everything. |
| `exclude_folders` | `Backup`, `Samples`, `Stem*`, `Vocal Stems`, `Recorded` | Subfolders to skip, no matter how deep. Case, spaces and symbols do not matter: `FL25 Beats` matches `FL 25 Beats`, but not `FL 25.2 Beats`. With `*` at the end, the beginning counts: `Stem*` also matches `!STEMS OLD`. Audio, backup and stem folders are always skipped, see [What is not shown](#what-is-not-shown). |
| `extensions` | `mp3`, `wav`, `flac`, `ogg` | File types. If files with the same name were changed at most 10 minutes apart, the first type in the list wins. Otherwise the newest file wins. |

If `Beatfinder.exe` lies right next to one of the `search_folders`, it searches there without asking.

## Development

Needs Python 3.11 or newer.

```
setup_windows.bat                                             Create .venv and install what Beatfinder needs
.venv\Scripts\python -m pip install -r requirements-dev.txt   Also install the test and build tools
.venv\Scripts\python -m pytest                                Run the tests
.venv\Scripts\python main.py --root E:\Beats                  Search another folder without changing config.json
build_windows.bat                                             Build dist\Beatfinder.exe
```
