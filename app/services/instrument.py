from sqlalchemy.orm import Session

from app.core.exceptions import instrument_not_found
from app.integrations.moex.client import MoexClient
from app.repositories import instrument
from app.schemas.instrument import InstrumentDetails, InstrumentItem, InstrumentList


def search(moex: MoexClient, query: str, limit: int) -> InstrumentList:
    query = query.casefold()
    matches = [
        item
        for item in moex.catalog(moex.deadline())
        if query in item.ticker.casefold() or query in item.name.casefold()
    ]
    return InstrumentList(items=matches[:limit], total=len(matches))


def list_saved(session: Session, limit: int, offset: int) -> InstrumentList:
    items, total = instrument.page(session, limit, offset)
    return InstrumentList(
        items=[InstrumentItem.model_validate(item) for item in items], total=total
    )


def describe(session: Session, ticker: str) -> InstrumentDetails:
    result = instrument.details(session, ticker)
    if result is None:
        raise instrument_not_found()
    saved, close, day, count = result
    return InstrumentDetails(
        **InstrumentItem.model_validate(saved).model_dump(),
        latest_close=close,
        latest_candle_date=day,
        last_synced_at=saved.last_synced_at,
        candles_count=count,
    )
