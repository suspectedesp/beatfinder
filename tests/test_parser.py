import pytest

from core.parser import KEYS, beat_title, parse_beat, parse_name, shown_folder, shown_name


@pytest.mark.parametrize("stem, expected", [
    ("Gameboy 160bpm bmin_4", (160, "bmin")),
    ("orchestral try fmin 123bpm", (123, "fmin")),
    ("Mr. Feel 150bpm a#m", (150, "a#min")),
    ("orchestra meets rap 140bpmm dmin", (140, "dmin")),
    ("playboi carti like 153bbpm cmin", (153, "cmin")),
    ("shibuya on crack140bpm f#min", (140, "f#min")),
    ("BEAT_83bpm_fmin_808", (83, "fmin")),
    ("x 90 BPM Eb Major", (90, "d#maj")),
    ("x 92.5bpm Bbmin", (92, "a#min")),
    ("raf x bonez am meer aus benzin 130bpm amin", (130, "amin")),
    ("raf x bonez am meer", (None, None)),
    ("helldiver 175bpm unknown key", (175, None)),
    ("1999 type beat", (None, None)),
    ("x 140bpm - f#m", (140, "f#min")),
    ("x (140bpm, f#m)", (140, "f#min")),
    ("x 140bpm f#_min", (140, "f#min")),
    ("fm 140bpm", (140, "fmin")),
    ("x (Bbm - 92.5 BPM)", (92, "a#min")),
    ("night in a major city 140bpm fmin", (140, "fmin")),
    ("night in a major city fmin 140bpm", (140, "fmin")),
    ("night in a major city 140bpm f#m", (140, "f#min")),
    ("night in a major city 140bpm", (140, None)),
    ("wait a min 140bpm fmin", (140, "fmin")),
    ("x 140bpm a minor premix", (140, "amin")),
    ("x a minor 140bpm", (140, "amin")),
    ("x a minor_2", (None, "amin")),
    ("raf am 140bpm f#m", (140, "f#min")),
    ("here i am 140bpm", (140, None)),
    ("I_am_140bpm", (140, None)),
    ("3 AM 140bpm", (140, None)),
    ("late 11_am_bpm140", (140, None)),
    ("3:30  Am 140-bpm", (140, None)),
    ("3 AM 140bpm gmin", (140, "gmin")),
    ("night am 140bpm", (140, "amin")),
    ("night v3 am 140bpm", (140, "amin")),
    ("night 3 140bpm am", (140, "amin")),
    ("night bpm140 am", (140, "amin")),
    ("3 amin 140bpm", (140, "amin")),
    ("3 em 140bpm", (140, "emin")),
    ("3 f#m 140bpm", (140, "f#min")),
    ("part i em 140bpm", (140, "emin")),
    ("x am 140bpm", (140, "amin")),
    ("dream 140bpm", (140, None)),
    ("x 140bpm gmin", (140, "gmin")),
    ("x 140 bpm gmin", (140, "gmin")),
    ("x BPM 140 gmin", (140, "gmin")),
    ("x bpm140 gmin", (140, "gmin")),
    ("x 140-bpm gmin", (140, "gmin")),
    ("x 140_bpm gmin", (140, "gmin")),
    ("x bpm140 gm", (140, "gmin")),
    ("x BPM 140 gm", (140, "gmin")),
    ("x 140-BPM gm", (140, "gmin")),
    ("x 140_bpm gm", (140, "gmin")),
    ("x gm bpm140", (140, "gmin")),
    ("x gm BPM 92.5", (92, "gmin")),
    ("x gm 140_bpm", (140, "gmin")),
    ("here i am bpm140", (140, None)),
    ("x 140bpm 808", (140, None)),
    ("x 140bpm 808 gm", (140, None)),
    ("x 140-bpm 808", (140, None)),
    ("Track 12 - BPM 140 gm", (140, "gmin")),
    ("x bpm 1400", (None, None)),
    ("x 140 gmin", (None, "gmin")),
    ("track 02.140bpm gmin", (140, "gmin")),
    ("mix 12,140bpm gmin", (140, "gmin")),
    ("02.140 bpm", (140, None)),
    ("x 92,5bpm", (92, None)),
    ("x 92.50bpm", (92, None)),
    ("x 128.000bpm", (128, None)),
    ("x 128.125bpm", (128, None)),
    ("120.140bpm", (120, None)),
    ("x 92.140bpm", (92, None)),
    ("x 2026.140bpm", (None, None)),
    ("v1.140bpm", (None, None)),
    ("track 02.92bpm", (2, None)),
    ("track 02.300bpm", (2, None)),
    ("track 02.1400bpm", (2, None)),
])
def test_parse_name(stem, expected):
    assert parse_name(stem) == expected


@pytest.mark.parametrize("stem, key", [
    ("x 140bpm g#min", "g#min"),
    ("x 140bpm g#moll", "g#min"),
    ("x 140bpm C-Dur", "cmaj"),
    ("x 140bpm f♯min", "f#min"),
    ("x 140bpm b♭min", "a#min"),
    ("x 140bpm G#MOLL", "g#min"),
    ("x 140bpm g# moll", "g#min"),
    ("x 140bpm g#-moll", "g#min"),
    ("x 140bpm g#_moll_2", "g#min"),
    ("x 140bpm cdur", "cmaj"),
    ("x 140bpm C dur", "cmaj"),
    ("x 140bpm C_DUR", "cmaj"),
    ("x 140bpm e♭ Dur", "d#maj"),
    ("x 140bpm bb moll", "a#min"),
    ("x 140bpm f♯m", "f#min"),
    ("x 140bpm b♭m", "a#min"),
    ("x f♯m 140bpm", "f#min"),
    ("x g#moll 140bpm", "g#min"),
    ("x a moll 140bpm", "amin"),
    ("night in a moll club 140bpm fmin", "fmin"),
    ("night in a moll club 140bpm", None),
])
def test_other_key_spellings(stem, key):
    assert parse_name(stem) == (140, key)


@pytest.mark.parametrize("title", [
    "a durag", "a-durag", "lil c durk", "e during", "c durée", "a mollusk", "a molly", "e mollé", "x♯a dur", "x♭a dur",
])
def test_words_that_only_look_like_german_keys_are_no_keys(title):
    assert parse_name(title) == (None, None)
    assert parse_name(f"{title} 140bpm") == (140, None)
    assert parse_name(f"x 140bpm {title}") == (140, None)


# In German, B is the English bb and H is b. Until it is decided how to read them, no key is better than a wrong one.
@pytest.mark.parametrize("key", [
    "b moll", "b-moll", "bmoll", "B_MOLL", "b dur", "B-Dur", "bdur", "h moll", "cis moll", "es dur",
])
def test_german_note_names_are_not_guessed(key):
    assert parse_name(f"x 140bpm {key}") == parse_name(f"x {key} 140bpm") == (140, None)


@pytest.mark.parametrize("stem, folder, expected", [
    ("rappen auf perimeter", "perimeter 93bpm emin", (93, "emin")),
    ("raf x galactico 80", "raf x galactico 80 bpm", (80, None)),
    ("Clap 7", "pi'erre type beat 165bpm fmin", (None, None)),
    ("ja mann 102bpm emin_2", "ja mann 102bpm cmin", (102, "emin")),
    ("Clap 7", "165bpm fmin", (None, None)),
    ("x_2", "x bpm140 gm", (140, "gmin")),
    ("x_2", "x 140_bpm gmin", (140, "gmin")),
])
def test_parse_beat(stem, folder, expected):
    assert parse_beat(stem, folder) == expected


def test_keys_are_24_sharp_only_names():
    assert len(set(KEYS)) == 24
    assert KEYS[0] == "cmin" and KEYS[11] == "bmin" and KEYS[12] == "cmaj" and KEYS[23] == "bmaj"


@pytest.mark.parametrize("note", ["db", "eb", "gb", "ab", "bb", "cb", "fb", "e#", "b#", "c", "f#"])
def test_every_parsed_key_is_in_keys(note):
    assert parse_name(f"x 90bpm {note}min")[1] in KEYS


@pytest.mark.parametrize("name, shown", [
    ("Gameboy 160bpm bmin", "Gameboy"),
    ("Gameboy 160bpm bmin_3", "Gameboy_3"),
    ("Lay Down 143bpm f#min Premix", "Lay Down Premix"),
    ("night drive v3 140bpm f#min", "night drive v3"),
    ("night drive 140bpm f#min v3", "night drive v3"),
    ("night drive [140 BPM] [F# Minor] (2)", "night drive (2)"),
    ("bpm140 C-Dur Nacht", "Nacht"),
    ("!wip 140bpm f#m prod. x", "!wip prod. x"),
    ("helldiver 175bpm unknown key", "helldiver unknown key"),
    ("who i am 140bpm bmin", "who i am"),
    ("3 AM 140bpm", "3 AM"),
    ("3 AM 140bpm gmin_2", "3 AM_2"),
    ("a major city 140bpm", "a major city"),
    ("x 92.5bpm gmin", "x 92.5bpm"),
    ("track 02.140bpm gmin", "track 02."),
    ("Euro Million", "Euro Million"),
    ("140bpm gmin", "140bpm gmin"),
    ("140bpm gmin_2", "140bpm gmin_2"),
    ("[FREE] night drive (remix) 140bpm gmin", "[FREE] night drive (remix)"),
    ("night drive gmin bpm_90", "night drive"),
    ("night drive gmin bpm_90_2", "night drive_2"),
])
def test_shown_name_leaves_out_bpm_and_key(name, shown):
    assert shown_name(name) == shown


def test_track_number_before_the_bpm_belongs_to_the_title():
    assert beat_title("track 02.140bpm gmin") == "track02"


@pytest.mark.parametrize("folder, name, shown", [
    ("Beats/FL 25.2 Beats/was geht 140bpm gmin", "was geht 140bpm gmin", "Beats/FL 25.2 Beats"),
    ("Beats/Gameboy 160bpm bmin", "Gameboy 160bpm bmin_3", "Beats"),
    ("Beats/Euro Million", "Euro Million", "Beats"),
    ("Collabs/Juli", "drillish 145bpm f#min", "Collabs/Juli"),
    ("Gameboy 160bpm bmin", "Gameboy 160bpm bmin", ""),
    ("", "x", ""),
])
def test_shown_folder_leaves_out_the_folder_of_the_beat(folder, name, shown):
    assert shown_folder(folder, name) == shown
