import numpy as np
from sqlalchemy.orm import Session

from app.analytics.indicators import Series, ema, macd, rsi, sma
from app.analytics.interpretation import summarize
from app.analytics.statistics import describe
from app.core.exceptions import ApiError, instrument_not_found
from app.models import Candle
from app.repositories import candle, instrument
from app.schemas.analytics import (
    AnalysisResponse,
    AnalyticsScope,
    IndicatorItem,
    IndicatorPeriods,
    IndicatorQuery,
    IndicatorsResponse,
    LatestIndicators,
    StatisticsResponse,
    StatisticsValues,
)
from app.schemas.candle import DateRange
from app.services.candle import validate_range


def _load(
    session: Session,
    ticker: str,
    period: DateRange,
) -> tuple[AnalyticsScope, list[Candle], Series]:
    validate_range(period)
    saved = instrument.find(session, ticker)
    if saved is None:
        raise instrument_not_found()
    candles = candle.for_period(session, saved.id, period)
    if not candles:
        raise ApiError(404, "CANDLES_NOT_FOUND", "За указанный период свечи не найдены")
    scope = AnalyticsScope(
        ticker=ticker,
        candles_count=len(candles),
        actual_date_from=candles[0].date,
        actual_date_to=candles[-1].date,
    )
    close = np.asarray([row.close for row in candles], dtype=np.float64)
    return scope, candles, close


def _indicator_series(close: Series, parameters: IndicatorPeriods) -> dict[str, Series]:
    line, signal, histogram = macd(
        close,
        parameters.macd_fast,
        parameters.macd_slow,
        parameters.macd_signal,
    )
    return {
        "sma_short": sma(close, parameters.sma_short),
        "sma_long": sma(close, parameters.sma_long),
        "ema_short": ema(close, parameters.ema_short),
        "ema_long": ema(close, parameters.ema_long),
        "rsi": rsi(close, parameters.rsi_period),
        "macd": line,
        "macd_signal": signal,
        "macd_histogram": histogram,
    }


def _statistics(candles: list[Candle], close: Series) -> StatisticsValues:
    return StatisticsValues(
        **describe(
            close,
            np.asarray([row.high for row in candles], dtype=np.float64),
            np.asarray([row.low for row in candles], dtype=np.float64),
            np.asarray([row.volume for row in candles], dtype=np.float64),
        )
    )


def indicators(session: Session, ticker: str, query: IndicatorQuery) -> IndicatorsResponse:
    scope, candles, close = _load(session, ticker, query)
    parameters = IndicatorPeriods(**query.model_dump(exclude={"date_from", "date_to"}))
    series = _indicator_series(close, parameters)
    items = [
        IndicatorItem(
            date=row.date,
            close=close[index],
            **{name: values[index] for name, values in series.items()},
        )
        for index, row in enumerate(candles)
    ]
    return IndicatorsResponse(**scope.model_dump(), parameters=parameters, items=items)


def statistics(session: Session, ticker: str, period: DateRange) -> StatisticsResponse:
    scope, candles, close = _load(session, ticker, period)
    return StatisticsResponse(**scope.model_dump(), **_statistics(candles, close).model_dump())


def analysis(session: Session, ticker: str, period: DateRange) -> AnalysisResponse:
    scope, candles, close = _load(session, ticker, period)
    series = _indicator_series(close, IndicatorPeriods())
    latest = LatestIndicators(
        sma_20=series["sma_short"][-1],
        sma_50=series["sma_long"][-1],
        ema_12=series["ema_short"][-1],
        ema_26=series["ema_long"][-1],
        rsi=series["rsi"][-1],
        macd=series["macd"][-1],
        macd_signal=series["macd_signal"][-1],
        macd_histogram=series["macd_histogram"][-1],
    )
    stats = _statistics(candles, close)
    interpretation = summarize(
        sma_20=latest.sma_20,
        sma_50=latest.sma_50,
        rsi=latest.rsi,
        macd=latest.macd,
        signal=latest.macd_signal,
        volume_change=stats.volume_change_percent,
    )
    return AnalysisResponse(
        **scope.model_dump(),
        as_of=scope.actual_date_to,
        price=close[-1],
        indicators=latest,
        statistics=stats,
        **interpretation,
    )
