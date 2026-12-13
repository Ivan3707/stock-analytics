from datetime import datetime

from sqlalchemy import func, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Candle, Instrument
from app.schemas.instrument import InstrumentItem


def find(session: Session, ticker: str) -> Instrument | None:
    return session.scalar(select(Instrument).where(Instrument.ticker == ticker))


def page(session: Session, limit: int, offset: int) -> tuple[list[Instrument], int]:
    stats = select(func.count().label("total")).select_from(Instrument).subquery()
    # PostgreSQL expects OFFSET to fit in a bigint.
    paged = (
        select(Instrument.id)
        .order_by(Instrument.ticker)
        .limit(limit)
        .offset(min(offset, 2**63 - 1))
        .subquery()
    )
    statement = (
        select(Instrument, stats.c.total)
        .select_from(stats)
        .outerjoin(paged, true())
        .outerjoin(Instrument, Instrument.id == paged.c.id)
        .order_by(Instrument.ticker)
    )
    rows = session.execute(statement).all()
    return [item for item, _ in rows if item is not None], rows[0].total


def details(session: Session, ticker: str):
    count = (
        select(func.count())
        .where(Candle.instrument_id == Instrument.id)
        .correlate(Instrument)
        .scalar_subquery()
    )
    latest = (
        select(Candle.close, Candle.date)
        .where(Candle.instrument_id == Instrument.id)
        .correlate(Instrument)
        .order_by(Candle.date.desc())
        .limit(1)
        .lateral()
    )
    statement = (
        select(Instrument, latest.c.close, latest.c.date, count)
        .outerjoin(latest, true())
        .where(Instrument.ticker == ticker)
    )
    return session.execute(statement).one_or_none()


def upsert(session: Session, item: InstrumentItem) -> tuple[int, datetime]:
    statement = insert(Instrument).values(
        **item.model_dump(), last_synced_at=func.clock_timestamp()
    )
    changes = {name: statement.excluded[name] for name in ("name", "currency", "board")}
    statement = statement.on_conflict_do_update(
        index_elements=[Instrument.ticker],
        set_={
            **changes,
            "last_synced_at": func.clock_timestamp(),
            "updated_at": func.clock_timestamp(),
        },
    ).returning(Instrument.id, Instrument.last_synced_at)
    instrument_id, synced_at = session.execute(statement).one()
    return instrument_id, synced_at
