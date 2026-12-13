from datetime import date, datetime

from pydantic import BaseModel, ConfigDict


class InstrumentItem(BaseModel):
    model_config = ConfigDict(from_attributes=True, frozen=True)

    ticker: str
    name: str
    currency: str
    board: str


class InstrumentList(BaseModel):
    items: list[InstrumentItem]
    total: int


class InstrumentDetails(InstrumentItem):
    latest_close: float | None
    latest_candle_date: date | None
    last_synced_at: datetime | None
    candles_count: int
