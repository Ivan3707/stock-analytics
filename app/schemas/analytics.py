from datetime import date
from math import isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, Field, model_validator

from app.schemas.candle import DateRange


def _finite(value: float | None) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if isfinite(number) else None


type Number = Annotated[float | None, BeforeValidator(_finite)]
type MovingPeriod = Annotated[int, Field(ge=2, le=250)]
type ShortPeriod = Annotated[int, Field(ge=2, le=100)]


class IndicatorPeriods(BaseModel):
    sma_short: MovingPeriod = 20
    sma_long: MovingPeriod = 50
    ema_short: MovingPeriod = 12
    ema_long: MovingPeriod = 26
    rsi_period: ShortPeriod = 14
    macd_fast: MovingPeriod = 12
    macd_slow: MovingPeriod = 26
    macd_signal: ShortPeriod = 9

    @model_validator(mode="after")
    def check_period_order(self):
        for short, long in (
            ("sma_short", "sma_long"),
            ("ema_short", "ema_long"),
            ("macd_fast", "macd_slow"),
        ):
            if getattr(self, short) >= getattr(self, long):
                raise ValueError(f"{short} должен быть меньше {long}")
        return self


class IndicatorQuery(DateRange, IndicatorPeriods):
    pass


class AnalyticsScope(BaseModel):
    ticker: str
    candles_count: int
    actual_date_from: date
    actual_date_to: date


class IndicatorItem(BaseModel):
    date: date
    close: Number
    sma_short: Number
    sma_long: Number
    ema_short: Number
    ema_long: Number
    rsi: Number
    macd: Number
    macd_signal: Number
    macd_histogram: Number


class IndicatorsResponse(AnalyticsScope):
    parameters: IndicatorPeriods
    items: list[IndicatorItem]


class StatisticsValues(BaseModel):
    return_percent: Number
    volatility_percent: Number
    max_price: Number
    min_price: Number
    average_price: Number
    max_drawdown_percent: Number
    average_volume: Number
    volume_change_percent: Number


class StatisticsResponse(AnalyticsScope, StatisticsValues):
    pass


class LatestIndicators(BaseModel):
    sma_20: Number
    sma_50: Number
    ema_12: Number
    ema_26: Number
    rsi: Number
    macd: Number
    macd_signal: Number
    macd_histogram: Number


class AnalysisResponse(AnalyticsScope):
    as_of: date
    price: Number
    trend: Literal["bullish", "bearish", "neutral", "insufficient_data"]
    momentum: Literal["positive", "negative", "neutral", "insufficient_data"]
    market_state: Literal["overbought", "oversold", "neutral", "insufficient_data"]
    volume_activity: Literal["high", "low", "normal", "insufficient_data"]
    indicators: LatestIndicators
    statistics: StatisticsValues
    summary: str
