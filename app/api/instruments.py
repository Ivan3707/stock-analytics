from typing import Annotated

from fastapi import APIRouter, Query

from app.api.dependencies import DbSession, Moex, Ticker
from app.core.exceptions import ApiError, error_responses
from app.schemas.instrument import InstrumentDetails, InstrumentList
from app.services import instrument

router = APIRouter(prefix="/instruments", tags=["Инструменты"])


@router.get(
    "/search",
    summary="Поиск акций MOEX",
    responses=error_responses(422, 500, 502, 503, 504),
)
def search(
    moex: Moex,
    q: Annotated[str, Query(min_length=1, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> InstrumentList:
    if not (query := q.strip()):
        raise ApiError(422, message="Введите тикер или название инструмента")
    return instrument.search(moex, query, limit)


@router.get("", summary="Сохранённые инструменты", responses=error_responses(422, 500, 503))
def list_saved(
    session: DbSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InstrumentList:
    return instrument.list_saved(session, limit, offset)


@router.get(
    "/{ticker}",
    summary="Сведения об инструменте и сохранённая цена закрытия",
    responses=error_responses(404, 422, 500, 503),
)
def details(ticker: Ticker, session: DbSession) -> InstrumentDetails:
    return instrument.describe(session, ticker)
