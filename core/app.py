import ctypes
import os
import queue
import random
import sys
import threading
import tkinter as tk
from collections.abc import Callable, Sequence
from dataclasses import replace
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from core.clipboard import copy_files
from core.config import Config, ConfigError, load_config, remember_beats_folder, remember_updates
from core.dialogs import ask_tag, is_blocked
from core.dragging import drag_files
from core.explorer import show_in_explorer
from core.fingerprint import KnownFile
from core.fit import Fitter
from core.groups import Group, group_beats, group_key, sort_groups
from core.location import drive_id, find_beats_folder
from core.marks import FileCheck, Marks, MarksError
from core.package import save_package
from core.parser import KEYS, shown_folder, shown_name
from core.preview import Preview, PreviewError
from core.project import belonging, newest_project, start_project
from core.scanner import Beat, ScanError, ScanResult, scan
from core.search import Query, is_hidden, parse_bpm_range, search
from core.section import fit_section
from core.shortcuts import show_shortcuts
from core.single import claim, release, show_window
from core.theme import (
    ACCENT_LIGHT, BACKGROUND, FIELD, HOVER, MUTED, SELECTED, STRIPE, TEXT, darken_title_bar, load_theme,
)
from core.tooltip import Tooltip
from core.update import (
    PROJECT, Release, Stopper, UpdateError, WriteProtected, check, delete_old, delete_part, download, install, part_of,
    running_program,
)
from core.update_window import UpdateWindow, ask_for_updates
from core.version import VERSION
from core.waveform import Waveform, WaveformBar

TITLE = "Beatfinder"
SEARCH_DELAY_MS = 50
QUEUE_POLL_MS = 10
PREVIEW_POLL_MS = 100
LOOP_POLL_MS = 10  # near the end of a beat, for a short pause before Loop starts it again
NEAR_END = 0.2  # seconds. Redrawing takes too long to look that often all the time.
WAVEFORM_DELAY_MS = 150  # nothing is loaded for beats that are only passed with the arrow keys
MOST_WAVEFORMS = 200  # are remembered
TOOLTIP_DELAY_MS = 500
CLICK_PIXELS = 4  # a shorter movement with the right button on the progress bar is a click
START_VOLUME = 0.7
CLOSING_SECONDS = 2  # for a download to stop
PRELOAD_DELAY_MS = 100
MOST_FOLDERS_SHOWN = 20  # a longer message would not fit on the screen
SHIFT, CONTROL = 0x0001, 0x0004  # in event.state

HINT_BPM = "Enter the BPM as a number, such as 140."
ASK_FOLDER = "Where are your beats?\nChoose the folder or USB stick they are on."
NOTHING_SELECTED = "No beat selected"
NO_TIME = "–:––"
ALL_TAGS = "All tags"
NEW_TAG = "New tag…"
NO_TAGS = "No tags yet"
TAG_NAME_TAKEN = f'"{ALL_TAGS}" is already used by the filter. Please choose another name.'
NOT_DOWNLOADED = "The new version could not be downloaded. Beatfinder stays as it is and tries again another day."
NOT_REPLACED = "The new version could not be started. Beatfinder stays as it is."
NOT_WRITABLE = "This folder is write-protected, so Beatfinder cannot replace itself. You can download the new version yourself."
NOT_USED = "\u2003"  # as wide as ✓

PLAYING_MARK = "▶"
VERSION_MARK = "└"
STAR, NO_STAR = "★", "☆"
SORTABLE = {"name": "NAME", "bpm": "BPM", "key": "KEY", "folder": "FOLDER", "date": "DATE"}
ICON_MUSIC = "\uec4f"
ICON_VOLUME = "\ue767"


def count(number: int, singular: str, plural: str) -> str:
    return f"{number} {singular if number == 1 else plural}"


def describe_error(error: Exception) -> str:
    if isinstance(error, ScanError):
        return str(error)
    if isinstance(error, OSError):
        return error.strerror or str(error)
    return f"{type(error).__name__}: {error}"


def shorten(paths: list[Path]) -> str:
    lines = [str(path) for path in paths[:MOST_FOLDERS_SHOWN]]
    if others := len(paths) - len(lines):
        lines.append(f"and {others} more")
    return "\n".join(lines)


def format_date(modified: float) -> str:
    try:
        return date.fromtimestamp(modified).isoformat() if modified else ""
    except (OSError, OverflowError, ValueError):  # a broken stick can report any date
        return ""


def format_time(seconds: float) -> str:
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


class App:
    def __init__(
            self, window: tk.Tk | tk.Toplevel, root: Path | None, config_path: Path, preview: Preview,
            program: Path | None = None,
    ) -> None:
        self.window = window
        self.program = program  # the .exe that updates itself. Without it, there is nothing about updates.
        self.root = root
        self.config_path = config_path
        self.preview = preview
        self.marks = Marks(config_path.with_name("marks.json"))
        self.config: Config | None = None
        self.beats_folder: Path | None = None
        self.folder_problem = ""
        self.unreadable_folders: list[Path] = []
        self.beats: list[Beat] = []
        self.beats_in: dict[Path, set[str]] = {}  # which different beats each folder has, as group keys
        self.projects: dict[Path, list[str]] = {}
        self.rows: dict[str, Beat] = {}
        self.order = ("date", True)
        self.playing: Beat | None = None
        self.kept: Beat | None = None  # stopped while a search hid it, stays in the player
        self.dragged_to: float | None = None
        self.marked_from: int | None = None  # the pixel on the progress bar where the right button was pressed
        self.marked: tuple[float, float] | None = None  # shown until the button is released
        self.shown: Beat | None = None  # in the player
        self.waveform: Waveform | None = None  # of the shown beat, once it is loaded
        self.waveforms: dict[Beat, Waveform] = {}  # an exported beat has another date or size, so it is another beat
        self.waveform_job: str | None = None
        self.waveform_request: threading.Event | None = None  # the newest one, set once it is answered
        self.pressed: tuple[Beat, int, int] | None = None  # where a drag of this beat may start
        self.clicked_in_selection = ""  # this row alone is selected on release, unless the selection is dragged
        self.widths: dict[str, int] = {}  # the text in these columns is cut to so many pixels
        self.fit_job: str | None = None
        self.pointed = "", ""  # the row and column under the mouse
        self.mouse = 0, 0  # on the screen
        self.tooltip_job: str | None = None
        self.keeps_playing = False  # the selection was last changed by something that must not switch the preview
        self.scanning = False
        self.saving = 0  # how many beats are being written into a ZIP
        self.zip_results: queue.Queue[Exception | None] = queue.Queue()
        self.search_job: str | None = None
        self.menu: tk.Menu | None = None
        self.closed = False
        self.update_checked = False  # or not wanted before the next start
        self.found_update: Release | None = None  # until it is installed or refused
        self.update_stopper = Stopper()  # of the running check or download
        self.update_thread: threading.Thread | None = None
        self.update_window: UpdateWindow | None = None
        self.hidden_tags: frozenset[str] = frozenset()  # in casefold
        self.scan_results: queue.Queue[tuple[Path | None, ScanResult | Exception | None, FileCheck]] = queue.Queue()

        self.name = tk.StringVar(window)
        self.bpm = tk.StringVar(window)
        self.bpm_to = tk.StringVar(window)
        self.key = tk.StringVar(window)
        self.favourites = tk.BooleanVar(window)
        self.incomplete = tk.BooleanVar(window)
        self.tag = tk.StringVar(window, ALL_TAGS)
        self.volume = tk.DoubleVar(window, START_VOLUME)
        self.loop = tk.BooleanVar(window)
        self.autoplay = tk.BooleanVar(window)
        self.updates_allowed = tk.BooleanVar(window)
        self.status = tk.StringVar(window)
        self.filter_summary = tk.StringVar(window)
        self.scan_status = tk.StringVar(window)
        self.player_title = tk.StringVar(window)
        self.player_details = tk.StringVar(window)
        self.progress = tk.DoubleVar(window)
        self.elapsed = tk.StringVar(window, NO_TIME)
        self.total = tk.StringVar(window, NO_TIME)

        self._build()
        self.preview.set_volume(START_VOLUME)
        for variable in (self.name, self.bpm, self.bpm_to, self.key, self.favourites, self.incomplete, self.tag):
            variable.trace_add("write", self._schedule_search)
        window.protocol("WM_DELETE_WINDOW", self.close)
        for key in ("<Up>", "<Down>"):
            window.bind(key, lambda event, key=key: self._on_arrow(event, key))
        for key in "rR":
            window.bind(f"<{key}>", self._on_random_key)
            self._ignore_with_modifiers(window, key)
        for key in "cC":  # upper case is what Caps Lock sends
            window.bind(f"<Control-{key}>", self._on_copy)
        for key in "aA":
            window.bind(f"<Control-{key}>", self._on_select_all)
        window.bind("<F1>", lambda _: self.show_shortcuts())
        window.bind("<<ComboboxSelected>>", self._on_choice)
        self.name_entry.focus_set()
        window.after_idle(self.rescan)
        window.after(PREVIEW_POLL_MS, self._watch_preview)
        self.scanning = True
        if program:
            delete_part(program)
            threading.Thread(target=delete_old, args=(program,), daemon=True).start()

    def _build(self) -> None:
        window = self.window
        theme = load_theme(window)
        line = self.line = theme.line
        window.title(TITLE)
        window.iconphoto(False, theme.window_icon)
        window.configure(background=BACKGROUND)
        height = min(line * 45, window.winfo_screenheight() - line * 6)  # leaves room for the taskbar
        window.geometry(f"{line * 68}x{height}")
        window.minsize(line * 56, min(line * 36, height))
        window.columnconfigure(0, weight=1)
        window.rowconfigure(2, weight=1)
        side = round(line * 1.4)

        header = ttk.Frame(window)
        header.grid(row=0, column=0, sticky="ew", padx=side, pady=(round(line * 0.6), 0))
        header.columnconfigure(0, weight=1)
        ttk.Label(header, text=TITLE, style="Title.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(header, textvariable=self.scan_status, style="Muted.TLabel").grid(row=0, column=1, sticky="e")
        self.unreadable_button = ttk.Button(header, text="Show folders", command=self.show_unreadable_folders)
        self.unreadable_button.grid(row=0, column=2, padx=(line // 2, 0))
        self.unreadable_button.grid_remove()
        self.update_button = ttk.Button(header, command=self.start_update)
        self.update_button.grid(row=0, column=3, padx=(line // 2, 0))
        self.update_button.grid_remove()
        self.shortcuts_button = ttk.Button(header, text="Shortcuts", command=self.show_shortcuts)
        self.shortcuts_button.grid(row=0, column=4, padx=(line // 2, 0))

        self._build_fields(line).grid(row=1, column=0, sticky="ew", padx=side, pady=(round(line * 0.7), line))
        self._build_table(line).grid(row=2, column=0, sticky="nsew", padx=side)

        footer = ttk.Frame(window)
        footer.grid(row=3, column=0, sticky="ew", padx=side, pady=round(line * 0.7))
        footer.columnconfigure(0, weight=1)
        self.result_count = ttk.Label(footer, textvariable=self.status, style="Muted.TLabel")
        self.result_count.grid(row=0, column=0, sticky="w")
        self.selected_count = ttk.Label(footer, style="Muted.TLabel")
        self.selected_count.grid(row=0, column=1, padx=(line // 2, line // 2))
        self.zip_button = ttk.Button(footer, text="Save as ZIP…", command=self.save_zip)
        self.zip_button.grid(row=0, column=2, padx=(0, line))
        self.folder_setting = ttk.Button(footer, text="Beat folder…", command=self.choose_folder)
        self.folder_setting.grid(row=0, column=3, padx=(0, line // 2))
        self.rescan_button = ttk.Button(footer, text="Rescan", command=self.rescan)
        self.rescan_button.grid(row=0, column=4)

        self._build_player(line, side).grid(row=4, column=0, sticky="ew")
        self._build_tooltip()
        self._show_hint(True)
        self._update_player()

    def _build_fields(self, line: int) -> ttk.Frame:
        fields = ttk.Frame(self.window)
        fields.columnconfigure(0, weight=1)
        gap = round(line * 0.6)
        for column, title in enumerate(("NAME", "BPM", "BPM TO", "KEY")):
            ttk.Label(fields, text=title, style="Caption.TLabel").grid(
                row=0, column=column, sticky="w", padx=(gap if column else 0, 0), pady=(0, line // 5),
            )
        text_font = load_theme(self.window).body
        self.name_entry = ttk.Entry(fields, textvariable=self.name, font=text_font)
        self.name_entry.grid(row=1, column=0, sticky="nsew")
        for column, variable in ((1, self.bpm), (2, self.bpm_to)):
            ttk.Entry(fields, textvariable=variable, width=7, font=text_font).grid(
                row=1, column=column, sticky="ns", padx=(gap, 0))
        self.key_filter = ttk.Combobox(
            fields, textvariable=self.key, values=["", *KEYS], width=8, state="readonly", font=text_font)
        self.key_filter.grid(row=1, column=3, sticky="ns", padx=(gap, 0))
        self.clear_button = ttk.Button(fields, text="Clear", command=self.clear)
        self.clear_button.grid(row=1, column=4, sticky="ns", padx=(gap, 0))
        self.clear_button.state(["disabled"])
        self._build_filters(fields, gap).grid(row=2, column=0, columnspan=5, sticky="ew", pady=(gap, 0))
        for dropdown in (self.key_filter, self.tag_filter):
            dropdown.bind("<MouseWheel>", lambda _: "break")  # Tk would choose the next entry
        return fields

    def _build_filters(self, fields: ttk.Frame, gap: int) -> ttk.Frame:
        filters = ttk.Frame(fields)
        filters.columnconfigure(4, weight=1)
        for column, (text, variable) in enumerate(((f"{STAR} Favourites", self.favourites), ("No BPM/key", self.incomplete))):
            ttk.Checkbutton(filters, text=text, variable=variable, style="Toggle.TCheckbutton").grid(
                row=0, column=column, sticky="ns", padx=(0, gap))
        self.tag_filter = ttk.Combobox(
            filters, textvariable=self.tag, values=[ALL_TAGS], width=16, state="readonly", font=load_theme(self.window).body)
        self.tag_filter.grid(row=0, column=2, sticky="ns")
        self.hide_button = ttk.Button(filters, command=self._open_hide_menu)
        self.hide_button.grid(row=0, column=3, sticky="ns", padx=gap)
        self._show_hidden_count()
        self.random_button = ttk.Button(filters, text="Random beat", command=self.play_random)
        self.random_button.grid(row=0, column=4, sticky="nse")
        return filters

    def _build_table(self, line: int) -> ttk.Frame:
        table = ttk.Frame(self.window)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(
            table, columns=("name", "bpm", "key", "folder", "versions", "date", "star", "tags"), show="tree headings",
            selectmode="extended", displaycolumns=("star", "name", "versions", "bpm", "key", "tags", "folder", "date"),
        )
        self.tree.column("#0", width=line * 2, minwidth=line * 2, stretch=False, anchor="center")
        # Together they have to fit into the smallest window: Tk widens columns, but never narrows them if they
        # were too wide from the start, such as on a small screen. Name and folder share the space that is left.
        for column, width, stretch in (
            ("star", 2, False), ("name", 13, True), ("versions", 3, False), ("bpm", 4, False), ("key", 5, False), ("tags", 11, False),
            ("folder", 5, True), ("date", 7, False),
        ):
            self.tree.column(column, width=line * width, minwidth=line * min(width, 3), stretch=stretch, anchor="w")
        for column in SORTABLE:
            self.tree.heading(column, anchor="w", command=lambda column=column: self.sort_by(column))
        self.tree.heading("tags", text="TAGS", anchor="w")
        self._show_order()
        # The tag created first wins, so hovering has to come before the stripes.
        self.tree.tag_configure("playing", foreground=ACCENT_LIGHT)
        self.tree.tag_configure("version", foreground=MUTED)
        self.tree.tag_configure("hover", background=HOVER)
        self.tree.tag_configure("odd", background=STRIPE)
        scrollbar = ttk.Scrollbar(table, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        self.hint = ttk.Frame(self.tree, style="Hint.TFrame")
        ttk.Label(self.hint, text=ICON_MUSIC, style="HintIcon.TLabel").pack()
        ttk.Label(self.hint, textvariable=self.status, style="Hint.TLabel", wraplength=line * 36, justify="center").pack(
            pady=(line // 2, 0))
        self.filter_label = ttk.Label(
            self.hint, textvariable=self.filter_summary, style="PlayerDetails.TLabel", wraplength=line * 36, justify="center")
        self.clear_search_button = ttk.Button(self.hint, text="Clear search", style="Player.TButton", command=self.clear)
        self.choose_button = ttk.Button(
            self.hint, text="Choose beat folder…", style="Player.TButton", command=self.choose_folder)

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.tree.bind("<FocusIn>", lambda _: self.window.after_idle(self._select_first))
        self.tree.bind("<Key>", self._on_other_key)
        self.tree.bind("<space>", self._on_space)
        self.tree.bind("<Return>", self._on_return)
        for key in "fF":
            self.tree.bind(f"<{key}>", lambda _: self.toggle_favourite())
        for key in "tT":
            self.tree.bind(f"<{key}>", self._on_tag_key)
        for key in "fFtT":
            self._ignore_with_modifiers(self.tree, key)
        self.tree.bind("<Button-3>", self._on_right_click)
        self.tree.bind("<Button-1>", self._on_press)
        self.tree.bind("<B1-Motion>", self._on_drag)
        self.tree.bind("<ButtonRelease-1>", self._on_release)
        self.tree.bind("<Double-1>", self._on_double_click)
        self.tree.bind("<Triple-1>", self._on_more_clicks)
        self.tree.bind("<Motion>", self._on_motion)
        self.tree.bind("<Leave>", self._on_leave)
        self.fitter = Fitter(load_theme(self.window).body.measure)
        self.tree.bind("<Configure>", self._schedule_fit)
        return table

    def _build_tooltip(self) -> None:
        """Every widget gets one more bindtag, so that nothing it does itself is replaced or stopped."""
        tag = f"HideTooltip{self.window}"
        for event in ("<Key>", "<Button>", "<MouseWheel>"):
            self.window.bind_class(tag, event, lambda _: self._hide_tooltip())
        widgets = [self.window]
        for widget in widgets:
            widgets += widget.winfo_children()
            widget.bindtags((tag, *widget.bindtags()))
        self.tooltip = Tooltip(self.window)

    def _build_player(self, line: int, side: int) -> ttk.Frame:
        player = ttk.Frame(self.window, style="Player.TFrame", padding=(side, round(line * 0.8)))
        player.columnconfigure(1, weight=1)
        self._build_progress(player, line).grid(row=0, column=0, columnspan=8, sticky="ew", pady=(0, line // 2))
        self.play_button = ttk.Button(player, style="Play.TButton", command=self.toggle)
        self.play_button.grid(row=1, column=0, rowspan=2)
        # width=1 keeps a long name from pushing the other controls out of the window.
        self.title_label = ttk.Label(player, textvariable=self.player_title, style="PlayerTitle.TLabel", width=1)
        self.title_label.grid(row=1, column=1, sticky="sew", padx=(line, line // 2))
        ttk.Label(player, textvariable=self.player_details, style="PlayerDetails.TLabel", width=1).grid(
            row=2, column=1, sticky="new", padx=(line, line // 2))
        # Moving the focus to the list lets space stop the beat instead of flipping the switch again.
        self.loop_switch = ttk.Checkbutton(
            player, text="Loop", variable=self.loop, style="PlayerToggle.TCheckbutton", command=self._on_loop_switch)
        self.loop_switch.grid(row=1, column=2, rowspan=2, padx=(0, line // 2))
        self.autoplay_switch = ttk.Checkbutton(
            player, text="Autoplay", variable=self.autoplay, style="PlayerToggle.TCheckbutton",
            command=lambda: self.tree.focus_set())
        self.autoplay_switch.grid(row=1, column=3, rowspan=2, padx=(0, line))
        ttk.Label(player, text=ICON_VOLUME, style="PlayerIcon.TLabel").grid(row=1, column=4, rowspan=2)
        ttk.Scale(
            player, variable=self.volume, length=line * 4,
            command=lambda value: self.preview.set_volume(float(value)),
        ).grid(row=1, column=5, rowspan=2, padx=(line // 2, line))
        self.project_button = ttk.Button(
            player, text="Open FL project", style="Player.TButton", command=self.open_project)
        self.project_button.grid(row=1, column=6, rowspan=2, padx=(0, line // 2))
        self.folder_button = ttk.Button(
            player, text="Show in Explorer", style="Player.TButton",
            command=lambda: self.open_folder(self._player_beat()))
        self.folder_button.grid(row=1, column=7, rowspan=2)
        return player

    def _build_progress(self, player: ttk.Frame, line: int) -> ttk.Frame:
        row = ttk.Frame(player, style="Player.TFrame")
        row.columnconfigure(1, weight=1)
        ttk.Label(row, textvariable=self.elapsed, style="PlayerDetails.TLabel", width=5).grid(row=0, column=0)
        self.progress_bar = WaveformBar(row, height=line * 3)
        self.progress_bar.grid(row=0, column=1, sticky="ew", padx=(0, line // 2))
        ttk.Label(row, textvariable=self.total, style="PlayerDetails.TLabel", width=5, anchor="e").grid(row=0, column=2)
        self.progress_bar.bind("<ButtonPress-1>", self._drag_progress)
        self.progress_bar.bind("<B1-Motion>", lambda event: self.dragged_to is not None and self._drag_progress(event))
        self.progress_bar.bind("<ButtonRelease-1>", self._drop_progress)
        self.progress_bar.bind("<ButtonPress-3>", self._start_section)
        self.progress_bar.bind("<B3-Motion>", self._drag_section)
        self.progress_bar.bind("<ButtonRelease-3>", self._drop_section)
        return row

    def rescan(self) -> None:
        self.scanning = True
        for button in (self.rescan_button, self.folder_setting, self.choose_button):
            button.state(["disabled"])
        self.scan_status.set("Looking for beats…")
        self.unreadable_button.grid_remove()
        try:
            self.marks.load()
        except MarksError as error:
            self._show_error(str(error))
        self._update_tag_filter()
        try:
            self.config = load_config(self.config_path)
        except ConfigError as error:
            self._finish_scan(f"{self._loaded()} · Problem with config.json")
            self._show_error(str(error))
            return
        self.updates_allowed.set(self.config.check_for_updates == "yes")
        if self.updates_allowed.get():
            self._check_for_updates()
        threading.Thread(target=self._scan, args=(self.config,), daemon=True).start()
        self.window.after(QUEUE_POLL_MS, self._collect_scan)

    def _scan(self, config: Config) -> None:
        folder, check = self.root, FileCheck()
        try:
            folder = folder or find_beats_folder(config, self.config_path.parent)
            result = scan(folder, config) if folder and folder.is_dir() else None
            if result:
                check = self.marks.check(result.beats)
            if result and not folder.is_dir():
                result, check = None, FileCheck()  # the stick was pulled out, what was found until then is no longer there
        except Exception as error:  # without a result the window would wait forever
            result = error
        self.scan_results.put((folder, result, check))

    def _collect_scan(self) -> None:
        try:
            self.beats_folder, result, check = self.scan_results.get_nowait()
        except queue.Empty:
            self.window.after(QUEUE_POLL_MS, self._collect_scan)
            return
        if isinstance(result, Exception):
            self._finish_scan(f"{self._loaded()} · Scan failed")
            self._show_error(f"The folders could not be searched:\n{describe_error(result)}")
            return
        self.beats = result.beats if result else []
        self.projects = result.projects if result else {}
        self.beats_in = {}
        for beat in result.found if result else []:  # a hidden duplicate is still another beat in its folder
            self.beats_in.setdefault(beat.path.parent, set()).add(group_key(beat))
        self.unreadable_folders = result.unreadable_folders if result else []
        self.folder_problem = self._describe_problem(result)
        status = self._loaded()
        if result and result.missing_folders:
            status += f" · Not found: {', '.join(result.missing_folders)}"
        if self.unreadable_folders:
            status += f" · {self._unreadable()}"
            self.unreadable_button.grid()
        problem = ""
        try:
            self.marks.carry_over(self.beats, check)
        except MarksError as error:
            problem = str(error)
        self._finish_scan(status)
        self._remember_files(self.beats)
        if problem:
            self._show_error(problem)
        if self.program and not self.config.check_for_updates and not self.folder_problem and not self._is_busy():
            self._ask_for_updates()

    def _remember_files(self, beats: list[Beat]) -> None:
        """Marked beats can only be found under a new name if their files were read before."""
        found: dict[Beat, KnownFile] = {}
        reader = threading.Thread(target=lambda: found.update(self.marks.read_new_files(beats)), daemon=True)
        reader.start()

        def collect() -> None:
            if reader.is_alive():
                self.window.after(QUEUE_POLL_MS, collect)
            else:
                self.marks.remember(found)

        self.window.after(QUEUE_POLL_MS, collect)

    def _describe_problem(self, result: ScanResult | None) -> str:
        if result:
            reason = f"{self._unreadable()}." if self.unreadable_folders else "Is this the right folder?"
            return "" if result.beats else f"No beats found in {self.beats_folder}\n{reason}"
        wanted = self.beats_folder or self.config.beats_folder
        if not wanted:
            return ASK_FOLDER
        return f"{wanted} was not found.\nPlug in the USB stick and click Rescan, or choose another folder."

    def _loaded(self) -> str:
        return f"{count(len(self.beats), 'beat', 'beats')} loaded"

    def _unreadable(self) -> str:
        return f"{count(len(self.unreadable_folders), 'folder', 'folders')} could not be read"

    def show_unreadable_folders(self) -> None:
        messagebox.showwarning(
            TITLE, f"Beats in these folders are missing from the list:\n\n{shorten(self.unreadable_folders)}",
            parent=self.window)

    def choose_folder(self) -> None:
        chosen = filedialog.askdirectory(
            parent=self.window, title="Where are your beats?", mustexist=True,
            initialdir=self.beats_folder or self.config_path.parent,
        )
        if not chosen:
            return
        folder = Path(chosen)
        try:
            remember_beats_folder(self.config_path, folder, drive_id(folder))
        except ConfigError as error:
            self._show_error(str(error))
            return
        self.stop()
        self.kept = None
        self.root = None
        self.rescan()

    def _finish_scan(self, status: str) -> None:
        self.scanning = False
        self.scan_status.set(status)
        for button in (self.rescan_button, self.folder_setting, self.choose_button):
            button.state(["!disabled"])
        self.update_results()

    def _schedule_search(self, *_) -> None:
        if self.search_job:
            self.window.after_cancel(self.search_job)
        self.search_job = self.window.after(SEARCH_DELAY_MS, self.update_results)

    def update_results(self) -> None:
        if self.search_job:
            self.window.after_cancel(self.search_job)
            self.search_job = None
        filters = self.active_filters()
        self.clear_button.state(["!disabled" if filters else "disabled"])
        if self.folder_problem:
            self._show_beats([], self.folder_problem)
            return
        try:
            query = Query(
                self.name.get(), parse_bpm_range(self.bpm.get(), self.bpm_to.get()), self.key.get() or None,
                self.incomplete.get(), self.favourites.get(), self._chosen_tag(), self.hidden_tags,
            )
        except ValueError:
            self._show_beats([], HINT_BPM)
            return
        found = search(self.beats, query, self.marks)
        if not found:
            if self.scanning:
                self._show_beats([], "")
            else:
                self._show_beats([], "No beat found.", filters)
            return
        groups = sort_groups(group_beats(found), *self.order)
        status = count(len(groups), "beat", "beats") if query.is_empty else count(len(groups), "match", "matches")
        if len(found) > len(groups):
            status += f" · {len(found)} files"
        self._show_beats(groups, status)

    def active_filters(self) -> list[str]:
        """As they are typed, so that a mistake in the BPM can be cleared too."""
        name, bpm, bpm_to = (variable.get().strip() for variable in (self.name, self.bpm, self.bpm_to))
        bpm_range = f"{bpm} to {bpm_to}" if bpm and bpm_to else f"up to {bpm_to}" if bpm_to else bpm
        tag, hidden = self._chosen_tag(), len(self.hidden_tags)
        texts = (
            name and f'name "{name}"',
            bpm_range and f"BPM {bpm_range}",
            self.key.get(),
            self.favourites.get() and f"{STAR} Favourites",
            self.incomplete.get() and "No BPM/key",
            tag and f'tag "{tag}"',
            hidden and count(hidden, "hidden tag", "hidden tags"),
        )
        return [text for text in texts if text]

    def sort_by(self, column: str) -> None:
        current, descending = self.order
        self.order = (column, not descending if column == current else column == "date")
        self._show_order()
        self.update_results()

    def _show_order(self) -> None:
        sorted_by, descending = self.order
        for column, title in SORTABLE.items():
            arrow = (" ▼" if descending else " ▲") if column == sorted_by else ""
            self.tree.heading(column, text=title + arrow)

    def _show_beats(self, groups: list[Group], status: str, filters: Sequence[str] = ()) -> None:
        """The filters are only named if they are the reason for an empty list."""
        selected = {beat.path for beat in self.selected_beats()}
        first = self.selected_beat()
        opened = {group_key(self.rows[row]) for row in self.tree.get_children() if self._is_open(row)}
        self.tree.delete(*self.tree.get_children())
        self.rows = {}
        self._hide_tooltip()
        self._measure_columns()
        for index, group in enumerate(groups):
            stripe = ("odd",) if index % 2 else ()
            others = len(group.others)
            main = self._insert("", group.main, f"+{others}" if others else "", stripe)
            for beat in group.others:
                self._insert(main, beat, VERSION_MARK, ("version", *stripe))
            if others and group_key(group.main) in opened:
                self.tree.item(main, open=True)
        if rows := [row for row, beat in self.rows.items() if beat.path in selected]:
            for row in rows:
                if group := self.tree.parent(row):
                    self.tree.item(group, open=True)  # otherwise it would be selected without being visible
            self._select(next((row for row in rows if self.rows[row].path == first.path), rows[0]))
            self.tree.selection_set(rows)
            self.keeps_playing = True
        self.status.set(status)
        self.filter_summary.set(" · ".join(filters))
        if filters:
            self.filter_label.pack(pady=(self.line // 2, 0))
            self.clear_search_button.pack(pady=(self.line, 0))
        else:
            self.filter_label.pack_forget()
            self.clear_search_button.pack_forget()
        if self.folder_problem:
            self.choose_button.pack(pady=(self.line, 0))
        else:
            self.choose_button.pack_forget()
        self._show_hint(not groups)
        self._update_player()

    def _insert(self, parent: str, beat: Beat, versions: str, tags: tuple[str, ...]) -> str:
        name, folder = (self.fitter.fit(self._text(beat, column), self.widths[column]) for column in ("name", "folder"))
        values = (name, beat.bpm or "", beat.key or "", folder, versions, format_date(beat.modified), *self._marks_of(beat))
        row = self.tree.insert(parent, "end", values=values, tags=tags)
        self.rows[row] = beat
        return row

    def _marks_of(self, beat: Beat) -> tuple[str, str]:
        mark = self.marks.get(beat)
        return STAR if mark.favourite else NO_STAR, self.fitter.fit(", ".join(mark.tags), self.widths["tags"])

    def _text(self, beat: Beat, column: str) -> str:
        """Before it is cut to the width of the column."""
        if column == "name":
            return shown_name(beat.name)
        if column == "folder":
            return shown_folder(beat.folder, beat.name)
        return ", ".join(self.marks.get(beat).tags)

    def _measure_columns(self) -> None:
        margins = 2 * load_theme(self.window).cell_margin
        self.widths = {column: self.tree.column(column, "width") - margins for column in ("name", "folder", "tags")}

    def _schedule_fit(self, _=None) -> None:
        if not self.fit_job:
            self.fit_job = self.window.after_idle(self._fit_rows)

    def _fit_rows(self) -> None:
        self.fit_job = None
        before = self.widths
        self._measure_columns()
        for column in [column for column, width in self.widths.items() if width != before.get(column)]:
            for row, beat in self.rows.items():
                text = self._text(beat, column)
                fitted = self.fitter.fit(text, self.widths[column])
                if fitted != self.fitter.fit(text, before[column]):  # Tk would take far longer than this check
                    self.tree.set(row, column, fitted)

    def toggle_favourite(self, beat: Beat | None = None) -> None:
        beats = [beat] if beat else self.selected_beats()
        if beats:
            favourite = not all(self.marks.get(beat).favourite for beat in beats)
            self._mark(beats, lambda: self.marks.set_favourite(beats, favourite))

    def _mark(self, marked: list[Beat], change: Callable[[], None]) -> None:
        """Updates the rows in place. Building the list again would scroll and remove rows the filter no longer matches."""
        try:
            change()
        except MarksError as error:
            self._show_error(str(error))
            return
        for row, beat in self.rows.items():
            star, tags = self._marks_of(beat)
            self.tree.set(row, "star", star)
            self.tree.set(row, "tags", tags)
        self._update_tag_filter()
        keys = {group_key(beat) for beat in marked}
        self._remember_files([beat for beat in self.beats if group_key(beat) in keys])

    def _update_tag_filter(self) -> None:
        tags = self.marks.tags()
        self.tag_filter.configure(values=[ALL_TAGS, *tags])
        if self.tag.get() not in (ALL_TAGS, *tags):
            self.tag.set(ALL_TAGS)
        self._hide_tags(self.hidden_tags & {tag.casefold() for tag in tags})

    def _chosen_tag(self) -> str:
        return "" if self.tag.get() == ALL_TAGS else self.tag.get()

    def _hide_tags(self, tags: frozenset[str]) -> None:
        if tags != self.hidden_tags:
            self.hidden_tags = tags
            self._show_hidden_count()
            self._schedule_search()

    def _show_hidden_count(self) -> None:
        number = len(self.hidden_tags)
        self.hide_button.configure(text=f"Hiding {count(number, 'tag', 'tags')}" if number else "Hide tags")
        self.hide_button.state(["selected" if number else "!selected"])

    def hide_menu(self) -> tk.Menu:
        menu = self._new_menu()
        for tag in self.marks.tags():
            menu.add_command(
                label=f"{'✓' if tag.casefold() in self.hidden_tags else NOT_USED} {tag}",
                command=lambda tag=tag: self._hide_tags(self.hidden_tags ^ {tag.casefold()}),
            )
        if menu.index("end") is None:
            menu.add_command(label=NO_TAGS, state="disabled")
        return menu

    def _open_hide_menu(self) -> None:
        button = self.hide_button
        self._show_menu(self.hide_menu(), button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())

    def _new_menu(self) -> tk.Menu:
        return tk.Menu(
            self.window, tearoff=False, background=FIELD, foreground=TEXT, activebackground=SELECTED,
            activeforeground=TEXT, disabledforeground=MUTED, borderwidth=0, relief="flat",
            font=load_theme(self.window).body,
        )

    def tag_menu(self, *beats: Beat) -> tk.Menu:
        beats = list(beats)
        menu = self._new_menu()
        for tag in self.marks.tags():
            tagged = [self.marks.has_tag(beat, tag) for beat in beats]
            wanted = not all(tagged)
            menu.add_command(
                label=f"{NOT_USED if not any(tagged) else '–' if wanted else '✓'} {tag}",
                command=lambda tag=tag, wanted=wanted: self._mark(
                    beats, lambda: self.marks.set_tag(beats, tag, wanted)),
            )
        menu.add_command(label=f"{NOT_USED} {NEW_TAG}", command=lambda: self._add_new_tag(beats))
        return menu

    def _add_new_tag(self, beats: list[Beat]) -> None:
        tag = ask_tag(self.window)
        if tag and " ".join(tag.split()).casefold() == ALL_TAGS.casefold():
            self._show_error(TAG_NAME_TAKEN)
        elif tag:
            self._mark(beats, lambda: self.marks.set_tag(beats, tag, True))

    def _popup(self, beat: Beat, x: int, y: int) -> None:
        self._show_menu(self.tag_menu(*self._with_selection(beat)), x, y)

    def _with_selection(self, beat: Beat) -> list[Beat]:
        """What an action on this beat applies to: all selected beats if it is one of them, otherwise only this one."""
        selected = self.selected_beats()
        return selected if beat in selected else [beat]

    def _show_menu(self, menu: tk.Menu, x: int, y: int) -> None:
        if self.menu:
            self.menu.destroy()  # not right after closing, Windows may still have to run the chosen entry
        self.menu = menu
        self.menu.tk_popup(x, y)

    def _is_open(self, row: str) -> bool:
        return bool(self.tree.get_children(row)) and self.tree.tk.getboolean(self.tree.item(row, "open"))

    def _toggle_group(self, row: str) -> None:
        closing = self._is_open(row)
        self.tree.item(row, open=not closing)
        if closing and set(self.tree.selection()) & set(self.tree.get_children(row)):
            if len(self.tree.selection()) == 1:
                self._select(row)
            else:
                self.keeps_playing = True
                self._leave_closed_groups()

    def _leave_closed_groups(self) -> None:
        """A closed group stands for its newest version, so that nothing is selected without being visible."""
        def visible(row: str) -> str:
            group = self.tree.parent(row)
            return group if group and not self._is_open(group) else row

        selection = self.tree.selection()
        shown = tuple(dict.fromkeys(visible(row) for row in selection))
        if shown != selection:
            self.tree.focus(visible(self.tree.focus()))
            self.tree.selection_set(shown)

    def _show_hint(self, visible: bool) -> None:
        if visible:
            self.hint.place(relx=0.5, rely=0.5, anchor="center")
            self.result_count.grid_remove()
        else:
            self.hint.place_forget()
            self.result_count.grid()

    def _on_motion(self, event: tk.Event) -> None:
        self._move_tag("hover", self.tree.identify_row(event.y))
        self.mouse = event.x_root, event.y_root
        cell = self._cell(event)
        if cell != self.pointed:
            self._hide_tooltip()
            self.pointed = cell
            if self._full_text(*cell):
                self.tooltip_job = self.window.after(TOOLTIP_DELAY_MS, self._show_tooltip)

    def _on_leave(self, _) -> None:
        self._move_tag("hover", "")
        self._hide_tooltip()
        self.pointed = "", ""

    def _show_tooltip(self) -> None:
        self.tooltip_job = None
        if text := self._full_text(*self.pointed):
            self.tooltip.show(text, *self.mouse)

    def _hide_tooltip(self) -> None:
        """The cell stays the same, so the tooltip only comes back after the mouse was somewhere else."""
        if self.tooltip_job:
            self.window.after_cancel(self.tooltip_job)
            self.tooltip_job = None
        self.tooltip.hide()

    def _full_text(self, row: str, column: str) -> str:
        """What the list does not show of this cell."""
        beat = self.rows.get(row)
        if not beat:
            return ""
        if column == "name":
            return beat.path.name
        if column == "folder":
            return beat.folder
        tags = self._text(beat, "tags")
        return tags if column == "tags" and tags != self.tree.set(row, "tags") else ""

    def _move_tag(self, tag: str, row: str) -> None:
        self.tree.tk.call(self.tree, "tag", "remove", tag)
        if row:
            self.tree.tk.call(self.tree, "tag", "add", tag, (row,))

    def _playing_row(self) -> str:
        return next((row for row, beat in self.rows.items() if self.playing and beat.path == self.playing.path), "")

    def _row_below(self, row: str) -> str:
        """The next row as the list is shown, so versions only count while their group is open."""
        if self._is_open(row):
            return self.tree.get_children(row)[0]
        group = self.tree.parent(row)
        if group and not self._is_open(group):
            return self.tree.next(group)
        return self.tree.next(row) or (group and self.tree.next(group))

    def _update_player(self) -> None:
        for row in self.tree.tag_has("playing"):
            self.tree.item(row, text="")
        playing_row = self._playing_row()
        self._move_tag("playing", playing_row)
        if playing_row:
            self.tree.item(playing_row, text=PLAYING_MARK)

        beat = self._player_beat()
        if beat != self.shown:
            self._load_waveform(beat)
        self.player_title.set(beat.name if beat else NOTHING_SELECTED)
        details = (f"{beat.bpm} BPM" if beat.bpm else "", beat.key) if beat else ()
        self.player_details.set(" · ".join(detail for detail in details if detail))
        self.play_button.state(["!disabled" if beat else "disabled", "selected" if self.playing else "!selected"])
        self.folder_button.state(["!disabled" if beat else "disabled"])
        self.project_button.state(["!disabled" if self._has_project(beat) else "disabled"])
        self._update_progress()
        self._show_selected_count()

    def _show_selected_count(self) -> None:
        number = len(self.tree.selection())
        text = f"Saving {count(self.saving, 'beat', 'beats')}…" if self.saving else f"{number} selected"
        self.selected_count.configure(text=text)
        for button in (self.zip_button, self.update_button):
            button.state(["disabled" if self.saving else "!disabled"])
        for widget in (self.selected_count, self.zip_button):
            if self.saving or number > 1:
                widget.grid()
            else:
                widget.grid_remove()

    def _load_waveform(self, beat: Beat | None) -> None:
        self._cancel_drags()
        self.shown, self.waveform = beat, None
        self.progress_bar.show_peaks(())
        if self.waveform_job:
            self.window.after_cancel(self.waveform_job)
            self.waveform_job = None
        if not beat:
            self.waveform_request = None
            return
        answered = self.waveform_request = threading.Event()

        def wanted() -> bool:
            return answered is self.waveform_request and beat not in self.waveforms

        def measure() -> None:
            if waveform := self.preview.waveform(beat.path, wanted):
                self._remember_waveform(beat, waveform)  # even if it is late, the beat may be shown again
            answered.set()

        def load() -> None:
            self.waveform_job = None
            if wanted():
                threading.Thread(target=measure, daemon=True).start()

        def take() -> None:
            if answered is not self.waveform_request:
                return
            is_last_look = answered.is_set()
            self.waveform = self.waveforms.get(beat)  # an earlier request may have found it as well
            if self.waveform:
                self.progress_bar.show_peaks(self.waveform.peaks)
                self._update_progress()
            elif not is_last_look:
                self.window.after(QUEUE_POLL_MS, take)

        self.waveform_job = self.window.after(WAVEFORM_DELAY_MS, load)
        take()

    def _remember_waveform(self, beat: Beat, waveform: Waveform) -> None:
        self.waveforms[beat] = waveform
        for oldest in list(self.waveforms)[:-MOST_WAVEFORMS]:
            self.waveforms.pop(oldest, None)

    def _duration(self) -> float:
        if self.playing:
            return self.preview.duration
        return self.waveform.duration if self.waveform else 0

    def _update_progress(self) -> None:
        duration = self._duration()
        self.progress_bar.configure(cursor="hand2" if duration else "")
        section = self.marked or self.preview.section
        self.progress_bar.show_section((section[0] / duration, section[1] / duration) if duration and section else None)
        if not duration:
            self.progress.set(0)
            self.progress_bar.show_progress(0)
            self.elapsed.set(NO_TIME)
            self.total.set(NO_TIME)
            return
        position = self.preview.position if self.dragged_to is None else self.dragged_to * duration
        self.progress.set(position / duration)
        self.progress_bar.show_progress(position / duration)
        self.elapsed.set(format_time(position))
        self.total.set(format_time(duration))

    def _drag_progress(self, event: tk.Event) -> None:
        if self._duration():
            self.dragged_to = self._fraction(event.x)
            self._update_progress()

    def _drop_progress(self, _) -> None:
        if self.dragged_to is None:
            return
        target = self.dragged_to * self._duration()
        self.dragged_to = None
        if self.playing:
            self.preview.seek(target)
            self._update_progress()
        else:
            self.play(target)

    def _fraction(self, pixel: int) -> float:
        return min(max(pixel / self.progress_bar.winfo_width(), 0), 1)

    def _start_section(self, event: tk.Event) -> None:
        if self._duration():
            self.marked_from = event.x

    def _drag_section(self, event: tk.Event) -> None:
        duration = self._duration()
        if self.marked_from is None or not duration:
            return
        if abs(event.x - self.marked_from) < CLICK_PIXELS:
            self.marked = None
        else:
            if not self.marked:
                self.preview.prepare(self.shown.path)
            start, end = (self._fraction(place) * duration for place in (self.marked_from, event.x))
            self.marked = fit_section(start, end, duration, self.shown.bpm)
        self._update_progress()

    def _drop_section(self, event: tk.Event) -> None:
        if self.marked_from is None:
            return
        self._drag_section(event)
        section = self.marked
        self.marked_from = self.marked = None
        if section:
            try:
                self.preview.loop(self.shown.path, *section)
                self.playing = self.shown
                self.loop.set(True)
            except PreviewError as error:
                self._show_error(str(error))
        else:
            self.preview.unloop()
        self._update_player()

    def _cancel_drags(self) -> None:
        self.dragged_to = self.marked_from = self.marked = None

    def _on_loop_switch(self) -> None:
        self.tree.focus_set()
        if not self.loop.get():
            self.preview.unloop()
            self._update_progress()

    def _select(self, row: str) -> None:
        self.keeps_playing = False
        self.tree.selection_set(row)
        self.tree.focus(row)
        self.tree.see(row)

    def _select_first(self) -> None:
        if not self.tree.selection() and self.tree.get_children():
            self._select(self.tree.get_children()[0])

    def selected_beats(self) -> list[Beat]:
        return [self.rows[row] for row in self.tree.selection()]  # in the order of the list

    def selected_beat(self) -> Beat | None:
        """With several beats selected, the one that was clicked first."""
        return self.rows.get(self._selected_row())

    def _selected_row(self) -> str:
        selection, focus = self.tree.selection(), self.tree.focus()
        return focus if focus in selection else next(iter(selection), "")

    def clear(self) -> None:
        for variable in (self.name, self.bpm, self.bpm_to, self.key):
            variable.set("")
        for variable in (self.favourites, self.incomplete):
            variable.set(False)
        self.tag.set(ALL_TAGS)
        self._hide_tags(frozenset())
        self.name_entry.focus_set()

    def play(self, start: float = 0) -> None:
        beat = self.selected_beat() or self.kept
        if not beat:
            return
        self._cancel_drags()
        try:
            self.preview.play(beat.path, start)
            self.playing = beat
        except PreviewError as error:
            self.playing = None
            self._show_error(str(error))
        self._update_player()

    def play_random(self) -> None:
        # A beat that was just given a hidden tag keeps its row until the list is built again.
        rows = [
            row for row in self.tree.get_children()
            if not is_hidden(self.marks.get(self.rows[row]).tags, self.hidden_tags, self._chosen_tag())
        ]
        others = [row for row in rows if row not in self.tree.selection()]
        if rows:
            self._select(random.choice(others or rows))
            self.play()

    def _play_next(self) -> None:
        """Skips files that cannot be played, an error message would interrupt the music."""
        row = self._playing_row()  # empty if a search has hidden the beat
        while row and (row := self._row_below(row)):
            try:
                self.preview.play(self.rows[row].path)
            except PreviewError:
                continue
            self.playing = self.rows[row]
            self._cancel_drags()
            if len(self.tree.selection()) < 2:
                self._select(row)
            self._update_player()
            return
        self.stop()

    def _play_again(self) -> None:
        """Whatever is selected or hidden by now. A message would interrupt whoever is writing."""
        try:
            self.preview.play(self.playing.path)
        except PreviewError:
            self.stop()

    def stop(self) -> None:
        self.preview.stop()
        if self.playing and not self.selected_beat():
            self.kept = self.playing
        self.playing = None
        self._cancel_drags()
        self._update_player()

    def toggle(self) -> None:
        if self.playing:  # also in the moment after its end, before _watch_preview notices
            self.stop()
        else:
            self.play()

    def open_folder(self, beat: Beat | None = None) -> None:
        beat = beat or self._current_beat()
        if not beat:
            return
        self.stop()
        if self._are_there([beat]):
            show_in_explorer(beat.path)

    def open_project(self) -> None:
        beat = self._player_beat()
        if not self._has_project(beat):
            return
        self.stop()
        project = newest_project(beat, self._is_alone(beat))
        if not project:
            self._show_error("There is no FL project next to this beat any more.")
            return
        try:
            start_project(project)
        except OSError as error:
            self._show_error(f"The project could not be opened:\n{describe_error(error)}")

    def _has_project(self, beat: Beat | None) -> bool:
        """As of the last scan, because looking into the folder for every selected beat would be slow on a USB stick."""
        return beat is not None and bool(belonging(self.projects.get(beat.path.parent, ()), beat, self._is_alone(beat)))

    def _is_alone(self, beat: Beat) -> bool:
        return self.beats_in.get(beat.path.parent) == {group_key(beat)}

    def copy_beats(self) -> None:
        current = self._current_beat()
        beats = self.selected_beats() or ([current] if current else [])
        if not beats or not self._are_there(beats):
            return
        try:
            copy_files([beat.path for beat in beats], self.window.winfo_id())
        except OSError as error:
            self._show_error(f"The {self._beat_or_beats(beats)} could not be copied:\n{describe_error(error)}")

    def drag_beats(self, beats: list[Beat]) -> None:
        if not self._are_there(beats):
            return
        try:
            drag_files([beat.path for beat in beats], self.window.winfo_id())
        except OSError as error:
            self._show_error(f"The {self._beat_or_beats(beats)} could not be dragged:\n{describe_error(error)}")

    def save_zip(self) -> None:
        files = [beat.path for beat in self.selected_beats()]
        if self.saving or not files or not self._are_there(self.selected_beats()):
            return
        chosen = filedialog.asksaveasfilename(
            parent=self.window, title="Save as ZIP", initialfile=f"Beats {date.today().isoformat()}.zip",
            defaultextension=".zip", filetypes=[("ZIP", "*.zip")],
        )
        if not chosen:
            return
        target = Path(chosen)
        if target.suffix.lower() != ".zip":
            self._show_error("The name has to end in .zip.")  # it could be a beat, and that would be replaced
            return

        def write() -> None:
            try:
                save_package(target, files)
                self.zip_results.put(None)
            except Exception as error:  # without a result the button would stay greyed out
                self.zip_results.put(error)

        self.saving = len(files)
        self._show_selected_count()
        threading.Thread(target=write).start()  # no daemon, so that the ZIP is finished even if the window is closed
        self.window.after(QUEUE_POLL_MS, self._collect_zip, target)

    def _collect_zip(self, target: Path) -> None:
        try:
            error = self.zip_results.get_nowait()
        except queue.Empty:
            self.window.after(QUEUE_POLL_MS, self._collect_zip, target)
            return
        self.saving = 0
        self._show_selected_count()
        if error:
            self._show_error(f"The ZIP could not be saved:\n{describe_error(error)}")
        else:
            show_in_explorer(target)

    @staticmethod
    def _beat_or_beats(beats: list[Beat]) -> str:
        return "beat" if len(beats) == 1 else "beats"

    def _player_beat(self) -> Beat | None:
        return self.playing or self.selected_beat() or self.kept

    def _current_beat(self) -> Beat | None:
        return self.selected_beat() or self.playing or self.kept  # a search can hide the playing beat

    def _are_there(self, beats: list[Beat]) -> bool:
        """An incomplete selection should never go out unnoticed, so one missing file stops all of them."""
        missing = [beat.path for beat in beats if not beat.path.exists()]
        if missing:
            title = "The file is" if len(missing) == 1 else "These files are"
            self._show_error(f"{title} no longer there:\n{shorten(missing)}")
        return not missing

    def show_shortcuts(self) -> None:
        if self.program:
            show_shortcuts(self.window, self.updates_allowed, self.switch_updates)
        else:
            show_shortcuts(self.window)

    def switch_updates(self) -> None:
        allowed = self.updates_allowed.get()
        if not self._remember_updates(allowed):
            self.updates_allowed.set(not allowed)
        elif allowed:
            self.update_checked = True  # only at the next start
        else:
            self.update_stopper.stop()
            self.found_update = None
            self.update_button.grid_remove()

    def _ask_for_updates(self) -> None:
        allowed = ask_for_updates(self.window)
        if self.closed:
            return  # together with the question, that is no answer
        if self._remember_updates(allowed) and allowed:
            self.updates_allowed.set(True)
            self._check_for_updates()

    def _remember_updates(self, allowed: bool) -> bool:
        try:
            remember_updates(self.config_path, allowed)
        except ConfigError as error:
            self._show_error(str(error))
            return False
        if self.config:  # missing if config.json had a mistake at the start
            self.config = replace(self.config, check_for_updates="yes" if allowed else "no")
        return True

    def _check_for_updates(self) -> None:
        if not self.program or self.update_checked:
            return
        self.update_checked = True
        stopper = self.update_stopper = Stopper()
        found: list[Release | None] = []

        def ask() -> None:
            found.append(check(self.config_path.with_name("update.json"), VERSION, date.today(), stopper))

        def finish() -> None:
            if not found or not found[0] or stopper.stopped:
                return
            self.found_update = found[0]
            self.update_button.configure(text=f"Update to {self.found_update.version}")
            if self._is_busy():
                self.update_button.grid()
            else:
                self.start_update()

        self._run_update(ask, finish)

    def _run_update(self, work: Callable[[], None], finish: Callable[[], None], look: Callable[[], None] = lambda: None) -> None:
        thread = self.update_thread = threading.Thread(target=work, daemon=True)
        thread.start()

        def collect() -> None:
            if thread.is_alive():
                look()
                self.window.after(QUEUE_POLL_MS, collect)
            else:
                finish()

        self.window.after(QUEUE_POLL_MS, collect)

    def _is_busy(self) -> bool:
        """Nothing may appear or restart now without a click."""
        return bool(self.playing or self.saving or self.window.state() == "iconic" or is_blocked(self.window))

    def start_update(self) -> None:
        release = self.found_update
        if not release or self.saving or self.update_window:
            return
        self.found_update = None
        self.update_button.grid_remove()
        stopper = self.update_stopper = Stopper()
        received = 0
        errors: list[Exception] = []

        def count_bytes(number: int) -> None:
            nonlocal received
            received = number

        def load() -> None:
            try:
                download(release, part_of(self.program), stopper, count_bytes)
            except Exception as error:  # without a result the window would wait forever
                errors.append(error)

        def close_window() -> None:
            self.update_window = None
            stopper.stop()

        def look() -> None:
            if self.update_window and received:
                self.update_window.show_progress(received, release.size)

        def finish() -> None:
            if stopper.stopped:
                delete_part(self.program)  # it may have been complete already
            elif not errors:
                self._restart(release)
            elif isinstance(errors[0], WriteProtected):
                self.update_window.show_failure(NOT_WRITABLE, lambda: os.startfile(f"{PROJECT}/releases/latest"))
            else:
                self.update_window.show_failure(NOT_DOWNLOADED)

        self.update_window = UpdateWindow(self.window, VERSION, release.version, close_window)
        self._run_update(load, finish, look)

    def _restart(self, release: Release) -> None:
        """After install, this program can no longer load modules, so it has to end at once."""
        self.update_window.show_restart()
        try:
            install(release.version, self.program, self.config_path.with_name("update.json"), sys.argv[1:], TITLE)
        except UpdateError:
            self.update_window.show_failure(NOT_REPLACED)
        else:
            self.close()

    def close(self) -> None:
        self.closed = True
        self.update_stopper.stop()
        if self.update_thread:
            self.update_thread.join(CLOSING_SECONDS)  # deletes what it has downloaded
        self.preview.close()
        self.window.destroy()

    def _on_select(self, _) -> None:
        self._leave_closed_groups()
        row = self._selected_row()
        if row != self.tree.focus() and row:
            self.tree.focus(row)  # it was removed with Ctrl+click, the arrow keys go on from a selected beat
        beat = self.rows.get(row)
        if beat:
            self.kept = None
        may_switch = beat and len(self.tree.selection()) == 1 and not self.keeps_playing
        if may_switch and self.playing and self.preview.is_playing and beat.path != self.playing.path:
            self.play()
        else:
            self._update_player()

    def _on_other_key(self, _) -> None:
        self.keeps_playing = False  # such as an arrow, which selects one beat

    def _on_arrow(self, event: tk.Event, key: str) -> None:
        """Clicking a button moves the focus there, but the arrows should still change the beat."""
        if event.widget.winfo_class() in ("Treeview", "TCombobox", "TScale"):
            return  # these use the arrows themselves
        self.tree.focus_set()
        self.tree.event_generate(key)

    def _on_random_key(self, event: tk.Event) -> None:
        if event.widget.winfo_class() == "TEntry":
            return  # there it is only a letter
        self.play_random()
        self.tree.focus_set()  # so that space stops the beat

    def _on_copy(self, event: tk.Event) -> None:
        if event.widget.winfo_class() != "TEntry":  # there it copies the selected text
            self.copy_beats()

    def _on_select_all(self, event: tk.Event) -> None:
        if event.widget.winfo_class() == "TEntry":
            return  # there it selects the text
        rows = []
        for row in self.tree.get_children():
            rows += (row, *self.tree.get_children(row)) if self._is_open(row) else (row,)
        if rows:
            self.keeps_playing = True
            self.tree.selection_set(rows)
            self.tree.focus_set()

    @staticmethod
    def _ignore_with_modifiers(widget: tk.Misc, key: str) -> None:
        """Tk also runs <f> for Ctrl+F, unless there is a more specific binding."""
        for modifier in ("Control", "Alt"):
            widget.bind(f"<{modifier}-{key}>", lambda _: None)

    def _on_choice(self, event: tk.Event) -> None:
        # A dropdown keeps the focus after a choice, and the next arrow would open it again.
        if str(self.window.tk.call("focus")) == str(event.widget):
            self.window.focus_set()

    def _on_space(self, _) -> str:
        self.toggle()
        return "break"

    def _on_return(self, _) -> str:
        self.open_folder()
        return "break"  # otherwise Tk opens the group as well

    def _cell(self, event: tk.Event) -> tuple[str, str]:
        if self.tree.identify_region(event.x, event.y) not in ("cell", "tree"):
            return "", ""
        return self.tree.identify_row(event.y), self.tree.column(self.tree.identify_column(event.x), "id")

    def _on_click(self, event: tk.Event) -> str | None:
        row, column = self._cell(event)
        if column == "versions" and self.tree.get_children(row):
            self._toggle_group(row)
            return "break"
        if column == "star":
            self.toggle_favourite(self.rows[row])
            return "break"
        return None

    def _on_press(self, event: tk.Event) -> str | None:
        handled = self._on_click(event)
        row, _ = self._cell(event)
        self.pressed = (self.rows[row], event.x, event.y) if row and not handled else None
        if self.pressed:
            self.keeps_playing = self._adds_to_selection(event)
            selection = self.tree.selection()
            if self.keeps_playing:
                self.tree.focus_set()  # Tk only does this for a plain click
            elif len(selection) > 1 and row in selection:
                # Tk would select only this row at once, and there would be nothing left to drag.
                self.clicked_in_selection = row
                self.tree.focus_set()
                return "break"
        return handled

    @staticmethod
    def _adds_to_selection(event: tk.Event) -> bool:
        return bool(event.state & (SHIFT | CONTROL))

    def _on_drag(self, event: tk.Event) -> None:
        self._schedule_fit()  # the edge of a column may be moving
        if not self.pressed:
            return
        beat, x, y = self.pressed
        if max(abs(event.x - x), abs(event.y - y)) >= self.line // 3:  # less is only a shaky click
            self.pressed = None
            self.clicked_in_selection = ""
            self.drag_beats(self._with_selection(beat))

    def _on_release(self, _) -> None:
        self._schedule_fit()  # the edge of a column was dragged
        self.pressed = None
        row, self.clicked_in_selection = self.clicked_in_selection, ""
        if row in self.rows:  # a scan can have built the list again since the press
            self._select(row)

    def _on_right_click(self, event: tk.Event) -> None:
        row, _ = self._cell(event)
        if row:
            self._popup(self.rows[row], event.x_root, event.y_root)

    def _on_tag_key(self, _) -> None:
        row = self._selected_row()
        if not row:
            return
        self.tree.see(row)
        x, y, _, height = self.tree.bbox(row, "name")
        self._popup(self.rows[row], self.tree.winfo_rootx() + x, self.tree.winfo_rooty() + y + height)

    def _on_double_click(self, event: tk.Event) -> str | None:
        if self._on_click(event):
            return "break"
        row, _ = self._cell(event)
        if not row:
            return None  # two quick clicks on a heading, Tk sorts twice
        if self._adds_to_selection(event):
            self._on_next_click(event, row)
        else:
            if self.tree.selection() != (row,):
                self._select(row)  # the first click was with Ctrl or Shift
            self.open_folder()
        return "break"

    def _on_next_click(self, event: tk.Event, row: str) -> None:
        """Quick Ctrl+clicks count one by one. After a Shift+click there is nothing left to do."""
        if event.state & CONTROL:
            self.keeps_playing = True
            self.tree.selection_toggle(row)

    def _on_more_clicks(self, event: tk.Event) -> str | None:
        """Tk runs <Double-1> again for every further quick click, unless there is a binding for <Triple-1>."""
        if self._on_click(event):
            return "break"
        row, _ = self._cell(event)
        if not row:
            return None  # on a heading, Tk sorts again
        if self._adds_to_selection(event):
            self._on_next_click(event, row)
        return "break"

    def _watch_preview(self) -> None:
        if self.playing and not self.preview.is_playing:
            if self.loop.get():
                self._play_again()
            elif self.autoplay.get():
                self._play_next()
            else:
                self.stop()
        elif self.playing and not self._is_near_end():
            self._update_progress()
        self.window.after(LOOP_POLL_MS if self._is_near_end() else PREVIEW_POLL_MS, self._watch_preview)

    def _is_near_end(self) -> bool:
        if not self.loop.get() or not self.playing or self.preview.section:
            return False
        return 0 < self.preview.duration - self.preview.position < NEAR_END

    def _show_error(self, text: str) -> None:
        messagebox.showerror(TITLE, text, parent=self.window)


def run(root: Path | None, config_path: Path) -> None:
    if sys.platform == "win32":
        if not claim(TITLE):
            show_window(TITLE)
            return
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        # Otherwise the taskbar shows the Python icon when Beatfinder runs without the .exe.
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(TITLE)
    window = tk.Tk()
    window.withdraw()  # otherwise the title bar flashes white
    preview = Preview()
    App(window, root, config_path, preview, running_program())
    window.update_idletasks()
    darken_title_bar(window)
    window.deiconify()
    window.after(PRELOAD_DELAY_MS, preview.preload)
    window.mainloop()
    release(TITLE)  # a ZIP may still be saved without the window, and Beatfinder can already be started again
