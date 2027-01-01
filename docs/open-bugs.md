# Open Bugs

**As of:** 2027-01-01, commit `f1259f1`. No bug is open. All issues on GitHub are closed.

The fix for #29 is in `main`. The fixes for #27, #28 and #30 are in [PR #33](https://github.com/suspectedesp/beatfinder/pull/33), which is not merged yet. None of the four is in a release.

The last ones that were fixed, all checked in the new `Beatfinder.exe` on 2027-01-01:

| Issue | Bug | Commit |
|---|---|---|
| [#15](https://github.com/suspectedesp/beatfinder/issues/15) | Mouse wheel over a closed dropdown changes the key or tag filter | `e06cfba` |
| [#16](https://github.com/suspectedesp/beatfinder/issues/16) | Three quick clicks on a beat open Explorer twice | `5c77865` |
| [#17](https://github.com/suspectedesp/beatfinder/issues/17) | BPM search rejects `92.5` and `92,5` | `4e86535` |
| [#19](https://github.com/suspectedesp/beatfinder/issues/19) | `marchen` does not find `Märchen` | `b557f77` |
| [#27](https://github.com/suspectedesp/beatfinder/issues/27) | `Open FL project` opens the project of another beat | `2d3749d` |
| [#28](https://github.com/suspectedesp/beatfinder/issues/28) | An interrupted save empties `config.json` | `984cf8a` |
| [#29](https://github.com/suspectedesp/beatfinder/issues/29) | `3 AM 140bpm` gets the key `amin` | `bbdfe7d` |
| [#30](https://github.com/suspectedesp/beatfinder/issues/30), part 1 | A new start does nothing while a ZIP is saved | `a6169e4`, `f1259f1` |
| #30, part 2 | Dialogs open on the wrong screen | `547ad10` |
| #30, part 3 | Hidden macOS files are listed as beats | `dcca1e4` |
| #30, part 4 | `track 02.140bpm` gets 2 BPM | `c2f5e3f` |

## Checked on Windows

- [x] `build_windows.bat` works (2027-01-01, commit `f1259f1`). The new `.exe` starts and keeps the stars and tags of `3 AM 140bpm` and `track 02.140bpm gmin`
- [x] #30, part 1: started from the project files, Beatfinder opens again while a ZIP of 1.2 GB is saved, and the ZIP is complete (2027-01-01)

In the new `dist\Beatfinder.exe`, by hand (2027-01-01, commit `f1259f1`):

- [x] #15: the wheel over both closed dropdowns does nothing, and an opened key list still scrolls
- [x] #16: a triple-click opens one Explorer window
- [x] #17: `92.5` and `92,5` find beats with 92 BPM
- [x] #19: `marchen` and `maerchen` find `Märchen`
- [x] #27: the four steps in the issue open the project of `bravo`
- [x] #28: choose another beat folder, restart, it is still chosen
- [x] #29 and #30: `3 AM 140bpm` and `track 02.140bpm gmin` are shown correctly, and their stars are still there
- [x] #30: close the window during a large ZIP and start again. Beatfinder opens, and the ZIP is complete
- [x] #30: with a second screen on the left, `F1` opens above the Beatfinder window

## Good to know for later changes

- **Never change `normalize` or what `parse_name` returns** without carrying over the old entries. Both are part of the entries in `marks.json` (`märchen|140|gmin`, `x|92|gmin`), so stars and tags would be lost. `normalize` also decides which folders `exclude_folders` skips.
- **Two Beatfinders can run at the same time** while the first one still saves a ZIP without its window. Only the newer one has a window, and each writes its own unfinished ZIP.
