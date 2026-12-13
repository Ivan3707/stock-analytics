from math import isclose

INSUFFICIENT = "insufficient_data"
ABS_TOL = 1e-12
REL_TOL = 1e-14


def _direction(
    left: float | None,
    right: float | None,
    above: str,
    below: str,
) -> str:
    if left is None or right is None:
        return INSUFFICIENT
    if isclose(left, right, rel_tol=REL_TOL, abs_tol=ABS_TOL):
        return "neutral"
    return above if left > right else below


def _band(
    value: float | None,
    lower: float,
    upper: float,
    below: str,
    within: str,
    above: str,
) -> str:
    if value is None:
        return INSUFFICIENT
    if value < lower and not isclose(value, lower, rel_tol=0, abs_tol=ABS_TOL):
        return below
    if value > upper and not isclose(value, upper, rel_tol=0, abs_tol=ABS_TOL):
        return above
    return within


def summarize(
    *,
    sma_20: float | None,
    sma_50: float | None,
    rsi: float | None,
    macd: float | None,
    signal: float | None,
    volume_change: float | None,
) -> dict[str, str]:
    trend = _direction(sma_20, sma_50, "bullish", "bearish")
    market_state = _band(rsi, 30, 70, "oversold", "neutral", "overbought")
    momentum = _direction(macd, signal, "positive", "negative")
    volume_activity = _band(volume_change, -50, 50, "low", "normal", "high")
    phrases = (
        {
            "bullish": "Тренд восходящий.",
            "bearish": "Тренд нисходящий.",
            "neutral": "Краткосрочная и долгосрочная средние совпадают.",
        }.get(trend),
        {
            "overbought": "RSI в зоне перекупленности.",
            "oversold": "RSI в зоне перепроданности.",
            "neutral": "RSI в нейтральной зоне.",
        }.get(market_state),
        {
            "positive": "Импульс положительный.",
            "negative": "Импульс отрицательный.",
            "neutral": "Импульс нейтральный.",
        }.get(momentum),
        {
            "high": "Торговая активность повышена.",
            "low": "Торговая активность понижена.",
            "normal": "Торговая активность в нормальном диапазоне.",
        }.get(volume_activity),
    )
    return {
        "trend": trend,
        "market_state": market_state,
        "momentum": momentum,
        "volume_activity": volume_activity,
        "summary": " ".join(phrase for phrase in phrases if phrase)
        or "Недостаточно данных для аналитической сводки.",
    }
