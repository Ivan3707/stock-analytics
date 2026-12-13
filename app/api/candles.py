from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import DbSession, SyncService, Ticker
from app.core.exceptions import error_responses
from app.schemas.candle import CandleList, DateRange, SyncResult, TradingDate
from app.services import candle

router = APIRouter(prefix="/instruments", tags=["Котировки"])


@router.post(
    "/{ticker}/sync",
    summary="Синхронизация завершённых дневных свечей",
    responses=error_responses(404, 422, 429, 500, 502, 503, 504),
)
def sync(ticker: Ticker, period: DateRange, session: DbSession, service: SyncService) -> SyncResult:
    return service.run(session, ticker, period)


@router.get(
    "/{ticker}/candles",
    summary="История сохранённых дневных свечей",
    responses=error_responses(404, 422, 500, 503),
)
def history(
    ticker: Ticker,
    session: DbSession,
    date_from: Annotated[TradingDate, Query()],
    date_to: Annotated[TradingDate, Query()],
    limit: Annotated[int, Query(ge=1, le=366)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CandleList:
    return candle.history(
        session, ticker, DateRange(date_from=date_from, date_to=date_to), limit, offset
    )
