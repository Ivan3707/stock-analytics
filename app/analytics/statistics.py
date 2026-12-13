import numpy as np
from numpy.typing import NDArray


def describe(
    close: NDArray[np.float64],
    high: NDArray[np.float64],
    low: NDArray[np.float64],
    volume: NDArray[np.float64],
) -> dict[str, float | None]:
    size = close.size
    result = dict.fromkeys(
        (
            "return_percent",
            "volatility_percent",
            "max_price",
            "min_price",
            "average_price",
            "max_drawdown_percent",
            "average_volume",
            "volume_change_percent",
        )
    )
    if size == 0:
        return result

    result.update(
        max_price=high.max(),
        min_price=low.min(),
        average_price=close.mean(),
        average_volume=volume.mean(),
    )
    if size >= 2:
        if close[0] != 0:
            result["return_percent"] = (close[-1] / close[0] - 1) * 100
        peak = np.maximum.accumulate(close)
        if np.all(peak != 0):
            result["max_drawdown_percent"] = ((peak - close) / peak).max() * 100
        previous_volume = volume[:-1].mean()
        if previous_volume != 0:
            result["volume_change_percent"] = (volume[-1] / previous_volume - 1) * 100

    if size >= 3 and np.all(close[:-1] != 0):
        daily_returns = close[1:] / close[:-1] - 1
        result["volatility_percent"] = daily_returns.std(ddof=1) * 100
    return result
