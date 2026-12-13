import numpy as np
import pytest
from numpy.testing import assert_allclose

from app.analytics.indicators import ema, macd, rsi, sma


def test_sma_uses_only_trailing_window():
    close = np.array([10, 12, 9, 15, 11], dtype=np.float64)
    assert_allclose(sma(close, 3), [np.nan, np.nan, 31 / 3, 12, 35 / 3])


def test_ema_is_seeded_by_the_first_sma():
    close = np.array([10, 12, 9, 15, 11], dtype=np.float64)
    assert_allclose(ema(close, 3), [np.nan, np.nan, 31 / 3, 38 / 3, 71 / 6])


def test_rsi_uses_wilder_smoothing():
    close = np.array([10, 12, 9, 15, 11], dtype=np.float64)
    assert_allclose(rsi(close, 2), [np.nan, np.nan, 40, 1400 / 17, 1400 / 33])


def test_macd_seeds_signal_with_first_available_macd_values():
    close = np.array([1, 2, 6, 3, 7], dtype=np.float64)
    line, signal, histogram = macd(close, 2, 3, 2)
    assert_allclose(line, [np.nan, np.nan, 1.5, 0.5, 5 / 6])
    assert_allclose(signal, [np.nan, np.nan, np.nan, 1, 8 / 9])
    assert_allclose(histogram, [np.nan, np.nan, np.nan, -0.5, -1 / 18])


@pytest.mark.parametrize(
    ("close", "expected_rsi", "expected_macd"),
    [
        ([7, 7, 7, 7, 7], 50, 0),
        ([1, 2, 3, 4, 5], 100, 0.5),
        ([5, 4, 3, 2, 1], 0, -0.5),
    ],
)
def test_constant_increasing_decreasing_prices(close, expected_rsi, expected_macd):
    values = np.array(close, dtype=np.float64)
    expected_average = [(left + right) / 2 for left, right in zip(close, close[1:], strict=False)]
    assert_allclose(sma(values, 2)[1:], expected_average)
    assert_allclose(ema(values, 2)[1:], expected_average)
    assert_allclose(rsi(values, 2)[2:], expected_rsi)
    line, signal, histogram = macd(values, 2, 3, 2)
    assert_allclose(line[2:], expected_macd)
    assert_allclose(signal[3:], expected_macd)
    assert_allclose(histogram[3:], 0, atol=1e-14)


@pytest.mark.parametrize("size", [0, 1, 2])
def test_periods_longer_than_available_history(size):
    close = np.arange(1, size + 1, dtype=np.float64)
    for result in (sma(close, 3), ema(close, 3), rsi(close, 3), *macd(close, 2, 3, 2)):
        assert result.size == size
        assert np.isnan(result).all()


def test_defaults_begin_at_the_specified_candles():
    close = np.arange(1, 52, dtype=np.float64)
    line, signal, histogram = macd(close, 12, 26, 9)
    for series, first_index, expected in (
        (sma(close, 20), 19, 10.5),
        (sma(close, 50), 49, 25.5),
        (ema(close, 12), 11, 6.5),
        (ema(close, 26), 25, 13.5),
        (rsi(close, 14), 14, 100),
        (line, 25, 7),
        (signal, 33, 7),
        (histogram, 33, 0),
    ):
        assert np.isnan(series[:first_index]).all()
        assert series[first_index] == pytest.approx(expected)


def test_historical_values_are_invariant_to_future_candles():
    close = np.array([8, 12, 9, 16, 5, 9, 1000, 1], dtype=np.float64)

    def series(values):
        return (sma(values, 3), ema(values, 3), rsi(values, 3), *macd(values, 2, 3, 2))

    for size in (2, 4, 6):
        for full, prefix in zip(series(close), series(close[:size]), strict=True):
            assert_allclose(full[:size], prefix)
