import numpy as np
import pytest

from dpc.ui.decimate import bins, extremes

DT = 1e-3
T = np.arange(12000) * DT
WIDTH = 6.0 / 640  # a 6 s window across 640 pixels


def _noise(n=12000):
    return np.random.default_rng(1).normal(size=n)


def test_a_spike_one_sample_wide_survives():
    y = np.zeros(6000)
    y[[1234, 4321]] = 5.0, -7.0
    i = extremes(y, bins(T[:6000], WIDTH))
    assert {1234, 4321} <= set(i)


def test_every_bin_keeps_its_extremes_in_order():
    y = _noise()
    starts = bins(T, WIDTH)
    i = extremes(y, starts)
    assert np.all(np.diff(i) > 0)
    for lo, hi in zip(starts, np.append(starts[1:], len(y)), strict=True):
        kept = y[i[(i >= lo) & (i < hi)]]
        assert (kept.min(), kept.max()) == (y[lo:hi].min(), y[lo:hi].max())


def test_the_size_is_bounded_by_the_bins():
    i = extremes(_noise(6000), bins(T[:6000], WIDTH))
    assert len(i) <= 2 * 641 + 2


def test_the_first_and_last_samples_stay():
    i = extremes(np.sin(T), bins(T, WIDTH))
    assert (i[0], i[-1]) == (0, len(T) - 1)


def test_a_sliding_window_keeps_the_same_samples():
    """The trace must scroll, not shimmer: away from the two ends, a sample
    drawn on one frame is drawn on the next."""
    y = _noise()

    def kept(lo):
        s = slice(lo, lo + 6000)
        return lo + extremes(y[s], bins(T[s], WIDTH))

    a, b = kept(1000), kept(1033)
    inside = (1033 + 20, 7000 - 20)
    a, b = (k[(k > inside[0]) & (k < inside[1])] for k in (a, b))
    np.testing.assert_array_equal(a, b)


def test_nan_is_never_an_extreme_and_a_gap_stays_a_gap():
    y = np.sin(T[:6000])
    y[100] = np.nan
    y[2000:3000] = np.nan
    i = extremes(y, bins(T[:6000], WIDTH))
    assert 100 not in i
    assert np.nanmax(y[i]) == np.nanmax(y)
    assert np.isnan(y[i][(i >= 2020) & (i < 2980)]).all()
    assert np.isnan(y[i]).any()


def test_a_channel_with_nothing_in_it():
    i = extremes(np.full(6000, np.nan), bins(T[:6000], WIDTH))
    assert len(i) <= 2 * 641 + 2


@pytest.mark.parametrize("n", [0, 1, 2, 500])
def test_a_short_window_is_left_alone(n):
    y = _noise(n)
    starts = bins(T[:n], 1.5 * DT)  # hardly more samples than pixels
    assert starts is None
    np.testing.assert_array_equal(y[extremes(y, starts)], y)


@pytest.mark.parametrize("width", [0.0, float("nan")])
def test_a_width_that_means_nothing_thins_nothing(width):
    assert bins(T, width) is None
