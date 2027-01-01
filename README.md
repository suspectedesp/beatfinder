# Beatfinder

Find your beats by name, BPM or key, listen to them and open their folder or FL Studio project. For Windows 10 and 11.

![Beatfinder with a list of beats](docs/preview.png)

- [Install](#install)
- [What it can do](#what-it-can-do)
- [Shortcuts](#shortcuts)
- [Updates and privacy](#updates-and-privacy)
- [Run it from source](#run-it-from-source)
- [Full guide](docs/guide.md)

## Install

1. Download `Beatfinder.exe` from the [latest release](https://github.com/suspectedesp/beatfinder/releases/latest).
2. Put it in any folder or on your USB stick and open it.
3. Choose the folder with your beats.

BPM and key come from the file names, such as `night drive 140bpm f#min.mp3`. Beatfinder never changes your beats.

## What it can do

- **Search** by a part of the name, by BPM (`140`, or `130` to `150`) and by key
- **Listen** with waveform, `Loop` and `Autoplay`. Drag over the waveform with the right mouse button to repeat only the hook
- **Sort out** your beats with stars and tags, and hide what is already sold
- **Group** versions such as `_2` and `v3` in one row
- **Share** beats by dragging them into Discord or Explorer, or save several as a ZIP
- **Open** the FL Studio project of a beat

Is a beat missing? See [what is not shown](docs/guide.md#what-is-not-shown).

Stars and tags are in `marks.json` next to Beatfinder. Take this file with you when you move it.

## Shortcuts

| Key | |
|---|---|
| Space | Play / stop |
| Up / down | Change the beat |
| `R` | Random beat |
| `F` / `T` | Star / tags |
| Enter | Show in Explorer |
| Ctrl+C | Copy the files |
| F1 | All shortcuts |

## Updates and privacy

`Beatfinder.exe` asks once if it may look for updates on GitHub, at most once a day. Before you say yes, it does not use the internet. GitHub sees your IP address, but nothing about you or your beats is sent. [More about updates](docs/guide.md#updates-and-privacy)

## Run it from source

Download the project and open `start_windows.bat`. It sets everything up and offers to install Python if it is missing. More in [docs/development.md](docs/development.md).

## License

[MIT](LICENSE)
