# Beatfinder guide

- [Getting started](#getting-started)
- [Browsing](#browsing)
- [Listening](#listening)
- [Searching](#searching)
- [Stars and tags](#stars-and-tags)
- [Selecting several beats](#selecting-several-beats)
- [Opening the FL Studio project](#opening-the-fl-studio-project)
- [Keys in the result list](#keys-in-the-result-list)
- [What is not shown](#what-is-not-shown)
- [Updates and privacy](#updates-and-privacy)
- [Settings in config.json](#settings-in-configjson)

## Getting started

You need Windows 10 or 11.

- **With `Beatfinder.exe`:** put it in any folder or on your USB stick and double-click it. Nothing has to be installed. Windows may ask once whether you want to run a new `.exe`.
- **With the project files:** click `Code` → `Download ZIP` on GitHub, extract the ZIP and double-click `start_windows.bat`. The first start needs the internet.
- To choose another beat folder later, click `Beat folder…` at the bottom right.
- Beatfinder remembers the drive, not its letter. It finds your stick again if Windows calls it `E:` today and `G:` tomorrow.

## Browsing

- Without a search, all beats are listed, the last changed one first.
- Click a column title to sort, click again to reverse the order.
- `NAME` leaves out BPM and key, because they have their own columns. The player shows the full name.
- `FOLDER` leaves out the last folder if it is only the beat's own.
- Rest the mouse on a name to see the whole file name, or on a folder or cut tags to see all of them.

**Versions** of a beat share one row, led by the newest.

- `+2` means there are two more. Click it to open or close the group.
- Files belong together if title, BPM and key are the same, such as `night drive 140bpm f#min`, `night drive 140bpm f#min_2` and `night drive v3 140bpm f#min`.
- Files with neither BPM nor key are never grouped.

## Listening

- `Random beat` plays any beat from the current list, but none with a hidden tag.
- The waveform belongs to the playing beat, or to the selected one if nothing plays. Click it to jump there.

**`Autoplay`** plays the next beat in the list when one ends, also after a random beat.

- Older versions are played only if their group is open.
- Files that cannot be played are skipped.
- It stops after the last beat, or if a search has hidden the playing beat.

**`Loop`** starts the playing beat again when it ends. If Autoplay is on too, Loop wins. Both are off each time Beatfinder starts.

**To repeat only a part**, drag over the waveform with the right mouse button. The part starts right away, and `Loop` turns on.

- The part is rounded to whole bars with the BPM of the beat. Without a BPM it stays as you marked it.
- A left click inside the part jumps within it.
- A left click outside of it, or a right click on the waveform, returns to the whole beat.
- If you turn `Loop` off, the beat plays on to its end.
- Marked parts are not saved. They are gone with the next beat, but `Loop` stays on.

## Searching

Several fields apply together.

| Field | Example | Meaning |
|---|---|---|
| Name | `night`, `nightdrive`, `drive night` | A part is enough. Upper/lower case, spaces, symbols, umlauts, accents and word order do not matter: `marchen` and `maerchen` both find `Märchen`. |
| BPM | `140` | Exactly this BPM, as long as `BPM TO` is empty. Decimals such as `92.5` or `92,5` are accepted, but only the whole number counts. |
| BPM TO | `130` and `150` | With both fields filled in: everything from 130 to 150, both ends included. Alone: everything up to this BPM. Decimals work as in `BPM`. |
| Key | `f#min` | Choose from the list. Flat keys are shown as sharps (`bbmin` is `a#min`). |

**BPM and key** come from the file name, such as `night drive 140bpm f#min.mp3`.

- `140 bpm`, `140-bpm`, `140_bpm`, `bpm140` and `BPM 140` work too. A number without `bpm` does not count.
- In `track 02.140bpm`, `02.` is a track number and the BPM is 140.
- If they are missing in the file name, the folder name counts, as long as it matches the beat.

These spellings of the key are understood, in upper or lower case:

| Part | Spellings |
|---|---|
| Sharp and flat | `f#min` or `f♯min`, `bbmin` or `b♭min` |
| Minor | `f#min`, `f#minor`, `f#moll`, and `f#m` right before or after the BPM |
| Major | `cmaj`, `cmajor`, `cdur` |
| Between note and `min`, `moll`, `dur` … | nothing, a space, `-` or `_`, such as `C-Dur` |

- `am` after a number belongs to the title: `3 AM 140bpm` has no key. In `night am 140bpm`, it means A minor.
- German note names such as `cis moll`, `es dur` or `h moll` are not understood.
- `b moll` and `b dur` do not count as a key either, because the German B is another note than the English one.

**The buttons below the fields** narrow the list further.

- `No BPM/key` shows beats where one of the two is missing.
- `Hide tags` removes beats with the tags you click, such as `used` or `sold`. Click a tag again to show its beats.
- One hidden tag is enough to hide a beat, with all its versions.
- The tag chosen in `All tags` is shown even if it is hidden. Other hidden tags still count: `for Juli` with `used` hidden shows what is still free for Juli.
- If you give a beat a hidden tag, it stays in the list until you search, sort or rescan, so you can undo a wrong click.
- `Clear` resets the fields, the filters and the hidden tags. Hidden tags are also gone after a restart.

## Stars and tags

- Click `☆` to mark a favourite.
- Right-click a beat to choose its tags or add a new one.
- Stars and tags belong to the beat with all its versions, so the next version you export has them too.

They are stored in `marks.json`, next to `Beatfinder.exe` (or next to `main.py`):

- Keep this file when you move or update Beatfinder.
- `Beatfinder.exe` and `main.py` each use the file next to them. Stars set in one do not appear in the other.
- If a beat is missing, for example because the stick is not plugged in, its star and tags are kept.

**You can rename, move or convert marked beats.** After a new title, BPM or key, click `Rescan` or restart.

- If you rename only one of several versions, both beats have the star and tags.
- Beatfinder recognizes a renamed beat by its content. This does not work if you also export it again, edit it (including its MP3 tags) or move it to another drive before the next scan, or if several new files have the same content.
- A copy with another name gets no star or tags while the original is still there.
- Beats marked with an older version of Beatfinder have to be found by one scan before you rename them.

## Selecting several beats

- Ctrl+click adds or removes a beat. Shift+click selects everything up to the one you click, and Ctrl+A all rows you can see.
- A closed group stands for its newest version.
- **Star and tags:** `F` gives all selected beats a star, or removes it if all of them have one. `T` or a right-click on one of them opens the tags for all: `✓` means that all have the tag, `–` that only some do.
- A click on `☆` or a right-click on another beat changes only that beat.
- **Copy and drag:** Ctrl+C copies all selected files. Dragging one of them into Explorer, Discord or another program copies all. Your beats stay where they are.
- **ZIP:** `Save as ZIP…` appears as soon as two beats are selected. It puts the files into one ZIP, without folders. You can go on using Beatfinder meanwhile.
- If one of the files is no longer there, nothing is copied, dragged or saved.

## Opening the FL Studio project

- `Open FL project` opens the newest `.flp` in the folder of the beat. Subfolders and other folders do not count.
- If you saved the first project of a beat after the last scan, click `Rescan`.
- If a folder contains different beats, only a project with the title of the beat counts, such as `Gameboy_2.flp` for `Gameboy 160bpm bmin.mp3`. If its name contains a BPM or key, they have to be the same too.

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

- Up, down and `R` also work without clicking the list first.
- In a search field, `R`, Ctrl+C and Ctrl+A work on the text instead.
- If several beats are selected, Space and Enter mean the one you clicked first.
- The version of Beatfinder is at the bottom of the `Shortcuts` window.

## What is not shown

- Folders from `exclude_folders`, see [Settings](#settings-in-configjson).
- Folders called `Audio`, and those with `Backup`, `Backups`, `Stem` or `Stems` as the last word, such as `Drum Stems`. A number, date or `v2` may follow (`Backup 2026-12-29`). `Backup Plan 140bpm gmin` and `3D Audio` are searched.
- Stem files, which have `stem` or `stems` as the last word of the name (`night drive 140bpm stems.wav`). A number or `v2` may follow. `Stem Player 140bpm gmin.mp3` is listed.
- YouTube Shorts, which are files with `SHORT` in capital letters at the end of the name (`Destiny_SHORT.mp3`). A version number may follow. `LIFE IS SHORT 140bpm gmin.mp3` is listed.
- Duplicate file names: each name is listed only once, with its newest file, no matter which folder it is in. If a beat exists as mp3 and wav, the mp3 is listed, unless it is more than 10 minutes older than the wav.

If your beats are in a folder such as `Audio`, add it to `search_folders` or choose it as the beat folder.

If Windows cannot read a folder, for example because the stick is damaged, all other beats are still listed. `Show folders` at the top right lists what could not be read.

## Updates and privacy

`Beatfinder.exe` can update itself. It asks once whether it may. Until you say `Yes`, it does not use the internet at all.

- You can change your answer at any time: `Shortcuts` → `Look for updates once a day`.
- Beatfinder looks for a new official release when you start it, at most once a day. It downloads it, checks it and restarts. Your stars, tags and settings stay.
- While a beat plays or a dialog is open, nothing is interrupted: a button `Update to …` appears at the top instead.
- **Where it connects:** only to GitHub (`api.github.com`, `github.com` and `githubusercontent.com`), with the `curl.exe` of Windows.
- **What GitHub receives:** your IP address, as with any website, and the program name `Beatfinder`. GitHub also counts downloads. See [GitHub's privacy statement](https://docs.github.com/en/site-policy/privacy-policies/github-general-privacy-statement).
- **What is never sent:** your name, an ID, the installed version, or anything about your beats, folders and tags.
- **What is saved:** your answer in `config.json`, and the date of the last check and the last installed version in `update.json`. You can delete `update.json` at any time.
- **Safety:** a download is only started if its size and SHA-256 checksum match what GitHub reports. Beta versions and older versions are never installed.
- If a new version ever fails to start, delete it and rename `Beatfinder.old.exe` back to `Beatfinder.exe`.
- With the project files, Beatfinder never looks for updates. Use `git pull` or download the project again.

## Settings in `config.json`

Beatfinder creates this file on the first start, next to `Beatfinder.exe` (or next to `main.py`).

- After a change, click `Rescan`.
- To go back to the default settings, delete the file.

| Setting | Default | Meaning |
|---|---|---|
| `beats_folder`, `beats_drive` | empty | Where your beats are. The `Beat folder…` button sets both. If you change `beats_folder` by hand, set `beats_drive` to `""` and write the path with `/`, such as `D:/Music`. |
| `check_for_updates` | empty | `yes` or `no`, only for `Beatfinder.exe`. Empty means that it has not asked yet, see [Updates and privacy](#updates-and-privacy). |
| `search_folders` | `[]` | Search only these folders inside the beat folder, such as `["Beats", "Collabs"]`. Empty means everything. |
| `exclude_folders` | `Backup`, `Samples`, `Stem*`, `Vocal Stems`, `Recorded` | Subfolders to skip, no matter how deep. Case, spaces and symbols do not matter: `FL25 Beats` matches `FL 25 Beats`, but not `FL 25.2 Beats`. With `*` at the end, the beginning counts: `Stem*` also matches `!STEMS OLD`. Audio, backup and stem folders are always skipped, see [What is not shown](#what-is-not-shown). |
| `extensions` | `mp3`, `wav`, `flac`, `ogg` | File types. If files with the same name were changed at most 10 minutes apart, the first type in the list wins. Otherwise the newest file wins. |

If `Beatfinder.exe` lies right next to one of the `search_folders`, it searches there without asking.
