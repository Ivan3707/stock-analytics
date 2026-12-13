from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.api.dependencies import DbSession, Ticker
from app.core.exceptions import error_responses
from app.schemas.analytics import (
    AnalysisResponse,
    IndicatorQuery,
    IndicatorsResponse,
    StatisticsResponse,
)
from app.schemas.candle import DateRange
from app.services import analytics

router = APIRouter(
    prefix="/instruments",
    tags=["Аналитика"],
    responses=error_responses(404, 422, 500, 503),
)


@router.get("/{ticker}/indicators", summary="Временные ряды технических индикаторов")
def indicators(
    request: Request,
    ticker: Ticker,
    session: DbSession,
    query: Annotated[IndicatorQuery, Query()],
) -> IndicatorsResponse:
    with request.app.state.metrics.analytics.labels("indicators").time():
        return analytics.indicators(session, ticker, query)


@router.get("/{ticker}/statistics", summary="Статистика за период")
def statistics(
    request: Request,
    ticker: Ticker,
    session: DbSession,
    period: Annotated[DateRange, Query()],
) -> StatisticsResponse:
    with request.app.state.metrics.analytics.labels("statistics").time():
        return analytics.statistics(session, ticker, period)


@router.get("/{ticker}/analysis", summary="Аналитическая сводка за период")
def analysis(
    request: Request,
    ticker: Ticker,
    session: DbSession,
    period: Annotated[DateRange, Query()],
) -> AnalysisResponse:
    with request.app.state.metrics.analytics.labels("analysis").time():
        return analytics.analysis(session, ticker, period)
