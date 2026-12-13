from math import sqrt

import numpy as np
import pytest

from app.analytics.statistics import describe


def statistics(close, high=None, low=None, volume=None):
    columns = close, close if high is None else high, close if low is None else low, volume
    return describe(*(np.array(col, dtype=np.float64) for col in columns))


def test_all_statistics_with_hand_computed_values():
    result = statistics(
        [100, 120, 90, 108],
        high=[110, 135, 95, 115],
        low=[95, 115, 85, 101],
        volume=[100, 200, 300, 350],
    )
    # Returns 20%, -25%, 20%; sample variance 0.0675 with mean 0.05.
    assert result == pytest.approx(
        {
            "return_percent": 8,
            "volatility_percent": 100 * sqrt(0.0675),
            "max_price": 135,
            "min_price": 85,
            "average_price": 104.5,
            "max_drawdown_percent": 25,
            "average_volume": 237.5,
            "volume_change_percent": 75,
        }
    )


@pytest.mark.parametrize(
    ("close", "expected_return", "expected_drawdown"),
    [
        ([10, 10, 10], 0, 0),
        ([10, 20, 40], 300, 0),
        ([40, 20, 10], -75, 75),
    ],
)
def test_constant_increasing_decreasing_statistics(close, expected_return, expected_drawdown):
    result = statistics(close, volume=[4, 4, 4])
    assert result["return_percent"] == pytest.approx(expected_return)
    assert result["max_drawdown_percent"] == pytest.approx(expected_drawdown)
    assert result["volatility_percent"] == pytest.approx(0)
    assert result["volume_change_percent"] == pytest.approx(0)


def test_drawdown_uses_each_running_peak():
    result = statistics([90, 100, 75, 120, 72, 90], volume=[1] * 6)
    assert result["max_drawdown_percent"] == pytest.approx(40)


def test_one_candle_and_two_candle_minimums():
    assert statistics([10], high=[12], low=[8], volume=[0]) == {
        "return_percent": None,
        "volatility_percent": None,
        "max_price": 12,
        "min_price": 8,
        "average_price": 10,
        "max_drawdown_percent": None,
        "average_volume": 0,
        "volume_change_percent": None,
    }
    result = statistics([8, 4], volume=[20, 0])
    assert result["volatility_percent"] is None
    assert result["return_percent"] == -50
    assert result["max_drawdown_percent"] == 50
    assert result["volume_change_percent"] == -100


def test_empty_sample_has_eight_undefined_values():
    result = statistics([], volume=[])
    assert len(result) == 8
    assert set(result.values()) == {None}


@pytest.mark.parametrize("last_volume", [0, 100])
def test_zero_average_of_previous_volumes(last_volume):
    result = statistics([4, 5, 6], volume=[0, 0, last_volume])
    assert result["volume_change_percent"] is None


def test_undefined_ratios_are_null_if_given_a_zero_price():
    result = statistics([0, 0, 6], volume=[1, 1, 1])
    assert result["return_percent"] is None
    assert result["volatility_percent"] is None
    assert result["max_drawdown_percent"] is None
