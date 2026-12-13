import re
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from app.schemas.common import TICKER_PATTERN
from app.schemas.instrument import InstrumentItem

MOSCOW = ZoneInfo("Europe/Moscow")
CANDLE_FIELDS = {"begin", "open", "high", "low", "close", "volume"}
CATALOG_FIELDS = {"secid", "boardid"}
STOCK_TYPES = {"1", "2"}


@dataclass(frozen=True)
class DailyCandle:
    date: date
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int


class MissingMetadata(ValueError):
    pass


def read_table(payload: object, key: str, required: set[str]) -> list[dict]:
    if not isinstance(payload, dict) or not isinstance(table := payload.get(key), dict):
        raise ValueError("Missing table")
    columns, rows = table.get("columns"), table.get("data")
    if not isinstance(columns, list) or not all(isinstance(col, str) for col in columns):
        raise ValueError("Invalid columns")
    columns = [col.lower() for col in columns]
    if len(set(columns)) != len(columns) or not required.issubset(columns):
        raise ValueError("Missing or repeated columns")
    if not isinstance(rows, list) or not all(isinstance(row, list) for row in rows):
        raise ValueError("Invalid data")
    return [dict(zip(columns, row, strict=True)) for row in rows]


def cursor_end(payload: dict, key: str, start: int, size: int) -> bool | None:
    name = f"{key}.cursor"
    if name not in payload:
        return None
    rows = read_table(payload, name, {"index", "total", "pagesize"})
    if len(rows) != 1:
        raise ValueError("Invalid cursor")
    index, total, page_size = (rows[0][field] for field in ("index", "total", "pagesize"))
    if (
        any(type(value) is not int or value < 0 for value in (index, total, page_size))
        or index != start
        or size > page_size
        or start + size > total
        or (size == 0 and start < total)
    ):
        raise ValueError("Invalid cursor")
    return start + size == total


def catalog_items(rows: list[dict], fallback: list[dict] | None = None) -> list[InstrumentItem]:
    metadata = {}
    for row in fallback or []:
        if row["boardid"] == "TQBR":
            ticker = _ticker(row["secid"])
            if ticker in metadata:
                raise ValueError("Repeated metadata")
            metadata[ticker] = row
    seen = set()
    items = []
    for row in rows:
        board = row["boardid"]
        if not isinstance(board, str) or not board:
            raise ValueError("Invalid board")
        if board != "TQBR":
            continue
        ticker = _ticker(row["secid"])
        if ticker in seen:
            raise ValueError("Repeated ticker")
        seen.add(ticker)
        extra = metadata.get(ticker, {})
        security_type = row.get("sectype")
        if security_type in (None, ""):
            security_type = extra.get("sectype")
        if security_type in (None, ""):
            raise MissingMetadata("Missing security type")
        if type(security_type) not in (str, int):
            raise ValueError("Invalid security type")
        if str(security_type) not in STOCK_TYPES:
            continue
        currency = row.get("currencyid") or extra.get("currencyid")
        if currency in (None, ""):
            raise MissingMetadata("Missing settlement currency")
        if not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency.upper()):
            raise ValueError("Invalid settlement currency")
        currency = currency.upper()
        name = (
            row.get("shortname")
            or row.get("secname")
            or extra.get("shortname")
            or extra.get("secname")
        )
        if not isinstance(name, str) or "\x00" in name:
            raise ValueError("Invalid instrument name")
        name = name.strip()
        if not 1 <= len(name) <= 255:
            raise ValueError("Invalid instrument name")
        name.encode("utf-8")  # Reject unpaired surrogates before caching.
        items.append(
            InstrumentItem(
                ticker=ticker,
                name=name,
                board=board,
                currency="RUB" if currency == "SUR" else currency,
            )
        )
    return sorted(items, key=lambda item: item.ticker)


def _ticker(value: object) -> str:
    if not isinstance(value, str) or not re.fullmatch(TICKER_PATTERN, value):
        raise ValueError("Invalid ticker")
    return value.upper()


def daily_candle(row: dict, first: date, last: date) -> DailyCandle:
    begin = row["begin"]
    if not isinstance(begin, str) or not re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[ T][0-9]{2}:[0-9]{2}:[0-9]{2})?", begin
    ):
        raise ValueError("Invalid candle date")
    day = datetime.fromisoformat(begin).date()
    if not first <= day <= last:
        raise ValueError("Candle outside requested dates")
    opening, high, low, close = (_price(row[field]) for field in ("open", "high", "low", "close"))
    if not (low <= opening <= high and low <= close <= high):
        raise ValueError("Inconsistent OHLC")
    volume = _number(row["volume"])
    if not volume.is_finite() or not 0 <= volume <= 2**63 - 1 or volume % 1:
        raise ValueError("Invalid volume")
    return DailyCandle(day, opening, high, low, close, int(volume))


def _number(value: object) -> Decimal:
    if isinstance(value, str) and not re.fullmatch(
        r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?", value
    ):
        raise ValueError("Invalid numeric string")
    return Decimal(str(value))


def _price(value: object) -> Decimal:
    price = _number(value)
    if (
        not price.is_finite()
        or not Decimal("0.00000001") <= price < 10**12
        or price != price.quantize(Decimal("0.00000001"))
    ):
        raise ValueError("Price outside NUMERIC(20,8)")
    return price
