import pytest

from app.analytics.interpretation import summarize


@pytest.fixture
def interpret():
    def interpret(**values):
        inputs = dict(
            sma_20=None, sma_50=None, rsi=None, macd=None, signal=None, volume_change=None
        )
        return summarize(**(inputs | values))

    return interpret


@pytest.mark.parametrize(
    ("short", "long", "expected"),
    [
        (101, 100, "bullish"),
        (99, 100, "bearish"),
        (100, 100, "neutral"),
        (1_000_000 + 5e-9, 1_000_000, "neutral"),
        (100, None, "insufficient_data"),
    ],
)
def test_trend_categories(interpret, short, long, expected):
    assert interpret(sma_20=short, sma_50=long)["trend"] == expected


@pytest.mark.parametrize(
    ("line", "signal", "expected"),
    [
        (0.002, 0.001, "positive"),
        (-0.002, -0.001, "negative"),
        (0, 0, "neutral"),
        (5e-13, 0, "neutral"),
        (2e-12, 0, "positive"),
        (None, 0, "insufficient_data"),
    ],
)
def test_momentum_categories(interpret, line, signal, expected):
    assert interpret(macd=line, signal=signal)["momentum"] == expected


@pytest.mark.parametrize(
    ("rsi", "expected"),
    [
        (29.999999, "oversold"),
        (30, "neutral"),
        (30 - 2e-14, "neutral"),
        (50, "neutral"),
        (70, "neutral"),
        (70 + 2e-14, "neutral"),
        (70.000001, "overbought"),
        (None, "insufficient_data"),
    ],
)
def test_rsi_inclusive_neutral_thresholds(interpret, rsi, expected):
    assert interpret(rsi=rsi)["market_state"] == expected


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (-50.000001, "low"),
        (-50, "normal"),
        (-50 - 2e-14, "normal"),
        (0, "normal"),
        (50, "normal"),
        (50 + 2e-14, "normal"),
        (50.000001, "high"),
        (None, "insufficient_data"),
    ],
)
def test_volume_inclusive_normal_thresholds(interpret, change, expected):
    assert interpret(volume_change=change)["volume_activity"] == expected


def test_full_partial_and_insufficient_summaries(interpret):
    full = interpret(sma_20=101, sma_50=100, rsi=71, macd=-0.2, signal=-0.1, volume_change=-55)
    assert full["summary"] == (
        "Тренд восходящий. RSI в зоне перекупленности. Импульс отрицательный. "
        "Торговая активность понижена."
    )
    assert interpret(volume_change=0)["summary"] == "Торговая активность в нормальном диапазоне."
    assert interpret()["summary"] == "Недостаточно данных для аналитической сводки."
