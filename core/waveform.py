import tkinter as tk
from collections.abc import Sequence
from dataclasses import dataclass

from core.theme import ACCENT, ACCENT_LIGHT, DISABLED, PANEL, SELECTED

PEAKS = 1000  # more than there are bars, so that a wider window needs no new measurement
STEP = 7  # samples. Every one would take seven times as long, and nobody would see it. Odd, to hear both channels.
BAR, GAP = 3, 1  # pixels
HIGHEST = 0.84  # of the height, the section stays visible above and below the loudest bars

BEATS_PER_BAR = 4
SHORTEST = 0.5  # seconds, without a BPM. A shorter section would only buzz.


@dataclass(frozen=True)
class Waveform:
    peaks: Sequence[float]  # from 0 to 1, the loudest one is 1
    duration: float


def measure(samples: memoryview) -> list[float]:
    """16-bit samples to the loudest value in each part of the beat."""
    peaks = []
    for part in range(PEAKS):
        values = samples[part * len(samples) // PEAKS:(part + 1) * len(samples) // PEAKS:STEP].tolist()
        peaks.append(max(max(values), -min(values)) if values else 0)
    loudest = max(peaks) or 1  # silence
    return [peak / loudest for peak in peaks]


def fit_bars(peaks: Sequence[float], number: int) -> list[float]:
    if not peaks:
        return [0] * number
    bars = []
    for bar in range(number):
        start = bar * len(peaks) // number
        bars.append(max(peaks[start:max(start + 1, (bar + 1) * len(peaks) // number)]))
    return bars


class WaveformBar(tk.Canvas):
    """The progress bar. Without a waveform its bars are flat, so it still shows the progress."""

    def __init__(self, master: tk.Misc, height: int) -> None:
        super().__init__(master, height=height, width=1, background=PANEL, highlightthickness=0, borderwidth=0)
        self.bars: list[int] = []
        self._peaks: Sequence[float] = ()
        self._progress = 0.0
        self._played = 0  # so many bars are coloured
        self._section: tuple[float, float] | None = None
        self.create_rectangle(0, 0, 0, 0, fill=SELECTED, width=0, tags="section", state="hidden")
        self.bind("<Configure>", lambda _: self._draw())

    def show_peaks(self, peaks: Sequence[float]) -> None:
        self._peaks = peaks
        self._draw()

    def show_progress(self, progress: float) -> None:
        self._progress = progress
        played = round(progress * len(self.bars))
        first, last = sorted((played, self._played))
        self._played = played
        self._colour(range(first, last))  # only what has changed, this runs ten times a second

    def show_section(self, section: tuple[float, float] | None) -> None:
        """From 0 to 1, like the progress."""
        if section != self._section:
            self._section = section
            self._place_section()
            self._colour(range(len(self.bars)))

    def _colour(self, numbers: range) -> None:
        start, end = self._section or (0, 0)
        for number in numbers:
            in_section = start <= (number + 0.5) / len(self.bars) < end
            unplayed = ACCENT_LIGHT if in_section else DISABLED
            self.itemconfigure(self.bars[number], fill=ACCENT if number < self._played else unplayed)

    def _place_section(self) -> None:
        if self._section:
            start, end = (place * self.winfo_width() for place in self._section)
            self.coords("section", start, 0, end, self.winfo_height())
        self.itemconfigure("section", state="normal" if self._section else "hidden")

    def _draw(self) -> None:
        self.delete(*self.bars)
        width, height = self.winfo_width(), self.winfo_height()
        heights = fit_bars(self._peaks, max(1, width // (BAR + GAP)))
        self.bars = []
        for number, peak in enumerate(heights):
            left, half = number * width / len(heights), max(1, peak * height * HIGHEST / 2)
            self.bars.append(self.create_rectangle(
                left, height / 2 - half, left + BAR, height / 2 + half, width=0))
        self._played = round(self._progress * len(self.bars))
        self._colour(range(len(self.bars)))
        self._place_section()


def fit_section(start: float, end: float, duration: float, bpm: int | None) -> tuple[float, float]:
    """The part of a beat to repeat, in seconds. Whole bars stay in time wherever the section starts."""
    start, end = max(0.0, min(start, end)), min(duration, max(start, end))
    bar = BEATS_PER_BAR * 60 / bpm if bpm else 0
    shortest = bar or SHORTEST
    if shortest >= duration:
        return 0, duration
    start = min(start, duration - shortest)
    if not bar:
        return start, max(end, start + shortest)
    bars = max(1, round((end - start) / bar))
    while bars > 1 and start + bars * bar > duration:
        bars -= 1
    return start, start + bars * bar
