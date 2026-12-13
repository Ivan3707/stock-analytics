from dataclasses import asdict

from sqlalchemy import func, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.integrations.moex.parser import DailyCandle
from app.models import Candle
from app.schemas.candle import DateRange


def page(session: Session, instrument_id: int, period: DateRange, limit: int, offset: int):
    within_range = (
        Candle.instrument_id == instrument_id,
        Candle.date.between(period.date_from, period.date_to),
    )
    stats = (
        select(
            func.count().label("total"),
            func.min(Candle.date).label("first"),
            func.max(Candle.date).label("last"),
        )
        .where(*within_range)
        .subquery()
    )
    paged = (
        select(Candle.id)
        .where(*within_range)
        .order_by(Candle.date)
        .limit(limit)
        .offset(min(offset, 2**63 - 1))
        .subquery()
    )
    statement = (
        select(Candle, stats.c.total, stats.c.first, stats.c.last)
        .select_from(stats)
        .outerjoin(paged, true())
        .outerjoin(Candle, Candle.id == paged.c.id)
        .order_by(Candle.date)
    )
    rows = session.execute(statement).all()
    _, total, first, last = rows[0]
    return [item for item, *_ in rows if item is not None], total, first, last


def upsert(session: Session, instrument_id: int, candles: list[DailyCandle]) -> int:
    if not candles:
        return 0
    statement = insert(Candle).values(
        [{"instrument_id": instrument_id, **asdict(candle)} for candle in candles]
    )
    statement = statement.on_conflict_do_update(
        index_elements=[Candle.instrument_id, Candle.date],
        set_={
            field: statement.excluded[field] for field in ("open", "high", "low", "close", "volume")
        },
    )
    return session.execute(statement).rowcount
