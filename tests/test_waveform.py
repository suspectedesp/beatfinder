import array

import pytest

from core.waveform import PEAKS, fit_bars, fit_section, measure


def test_loudest_part_reaches_the_top():
    samples = array.array("h", [100, -100] * PEAKS * 5 + [1000, -2000] * PEAKS * 5)
    peaks = measure(memoryview(samples))
    assert len(peaks) == PEAKS
    assert peaks[0] == pytest.approx(0.05) and peaks[-1] == 1


@pytest.mark.parametrize("samples", [[], [0], [5, -5], [0] * 5000, [-32768] * 5000])
def test_unusual_beats_are_measured_without_an_error(samples):
    assert all(0 <= peak <= 1 for peak in measure(memoryview(array.array("h", samples))))


def test_bars_keep_the_loudest_peak():
    assert fit_bars([0.1, 0.5, 0.2, 0.3], 2) == [0.5, 0.3]


def test_more_bars_than_peaks():
    assert fit_bars([0.1, 0.5], 4) == [0.1, 0.1, 0.5, 0.5]


def test_without_peaks_the_bars_are_flat():
    assert fit_bars([], 3) == [0, 0, 0]


@pytest.mark.parametrize("start, end, expected", [
    (10, 17, (10, 18)),
    (10, 16.9, (10, 16)),
    (17, 10, (10, 18)),
    (10, 10.3, (10, 12)),
    (95, 100, (95, 99)),
    (99, 100, (98, 100)),
], ids=["up", "down", "swapped", "at least one bar", "only bars that fit", "moved back"])
def test_section_has_whole_bars(start, end, expected):
    assert fit_section(start, end, 100, 120) == pytest.approx(expected)  # one bar is 2 seconds


@pytest.mark.parametrize("bpm", [None, 0])
@pytest.mark.parametrize("start, end, expected", [
    (10, 17.3, (10, 17.3)),
    (10, 10.1, (10, 10.5)),
    (99.9, 100, (99.5, 100)),
], ids=["as marked", "not too short", "not too short at the end"])
def test_section_without_bpm_stays_as_marked(start, end, expected, bpm):
    assert fit_section(start, end, 100, bpm) == pytest.approx(expected)


def test_beat_shorter_than_one_bar_repeats_as_a_whole():
    assert fit_section(0.2, 1, 1.5, 120) == (0, 1.5)
