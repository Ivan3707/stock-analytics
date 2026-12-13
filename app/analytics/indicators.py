import numpy as np
from numpy.lib.stride_tricks import sliding_window_view
from numpy.typing import NDArray

type Series = NDArray[np.float64]


def sma(close: Series, period: int) -> Series:
    result = np.full(close.size, np.nan)
    if close.size >= period:
        result[period - 1 :] = sliding_window_view(close, period).mean(axis=-1)
    return result


def ema(values: Series, period: int) -> Series:
    result = np.full(values.size, np.nan)
    if values.size < period:
        return result

    alpha = 2 / (period + 1)
    result[period - 1] = values[:period].mean()
    for index in range(period, values.size):
        previous = result[index - 1]
        result[index] = previous + alpha * (values[index] - previous)
    return result


def rsi(close: Series, period: int) -> Series:
    result = np.full(close.size, np.nan)
    if close.size <= period:
        return result

    changes = np.diff(close)
    gains = np.maximum(changes, 0)
    losses = np.maximum(-changes, 0)
    average_gain = gains[:period].mean()
    average_loss = losses[:period].mean()
    for index in range(period, close.size):
        if index > period:
            average_gain = (average_gain * (period - 1) + gains[index - 1]) / period
            average_loss = (average_loss * (period - 1) + losses[index - 1]) / period
        if average_loss == 0:
            result[index] = 100 if average_gain > 0 else 50
        else:
            result[index] = 100 - 100 / (1 + average_gain / average_loss)
    return result


def macd(close: Series, fast: int, slow: int, signal: int) -> tuple[Series, Series, Series]:
    line = ema(close, fast) - ema(close, slow)
    signal_line = np.full(close.size, np.nan)
    # Seed with the first signal-period values of the available MACD.
    signal_line[slow - 1 :] = ema(line[slow - 1 :], signal)
    return line, signal_line, line - signal_line
