from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict

from app.schemas.common import iso_date

TradingDate = Annotated[date, BeforeValidator(iso_date)]


class DateRange(BaseModel):
    date_from: TradingDate
    date_to: TradingDate


class SyncResult(DateRange):
    model_config = ConfigDict(frozen=True)

    ticker: str
    candles_received: int
    candles_upserted: int
    cached: bool
    synced_at: datetime


class CandleItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date: date
    open: float
    high: float
    low: float
    close: float
    volume: int


class CandleList(BaseModel):
    ticker: str
    interval: Literal["1d"] = "1d"
    items: list[CandleItem]
    total: int
    actual_date_from: date | None
    actual_date_to: date | None
