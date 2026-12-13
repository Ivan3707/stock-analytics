from datetime import date
from decimal import Decimal
from unittest.mock import Mock

from sqlalchemy.dialects.postgresql.psycopg import PGDialect_psycopg
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.integrations.moex.parser import DailyCandle
from app.repositories.candle import upsert


def test_upsert_counts_returned_rows_when_rowcount_is_unavailable():
    price = Decimal("10")
    candles = [DailyCandle(date(2025, 1, day), price, price, price, price, 42) for day in (2, 3)]
    session = Mock(spec=Session)
    result = Mock(spec=CursorResult, rowcount=-1)
    result.scalars.return_value.all.return_value = [17, 18]
    session.execute.return_value = result

    assert upsert(session, 7, candles) == 2
    session.execute.assert_called_once()
    statement = session.execute.call_args.args[0]
    compiled = statement.compile(dialect=PGDialect_psycopg())
    assert "ON CONFLICT (instrument_id, date) DO UPDATE" in str(compiled)
    assert str(compiled).endswith("RETURNING candles.id")
    assert (compiled.params["date_m0"], compiled.params["date_m1"]) == (
        candles[0].date,
        candles[1].date,
    )
