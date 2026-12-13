import logging
from contextlib import contextmanager, nullcontext
from datetime import date, datetime
from threading import Lock

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import ApiError, instrument_not_found
from app.core.logging import event
from app.core.metrics import Metrics
from app.integrations.moex.cache import TTLCache
from app.integrations.moex.client import MoexClient
from app.integrations.moex.parser import MOSCOW
from app.repositories import candle, instrument
from app.schemas.candle import CandleItem, CandleList, DateRange, SyncResult
from app.schemas.instrument import InstrumentItem


def validate_range(period: DateRange, max_days: int = 366) -> None:
    days = (period.date_to - period.date_from).days + 1
    if not 1 <= days <= max_days:
        raise ApiError(
            422,
            message=f"Диапазон должен содержать от 1 до {max_days} календарных дней",
        )


class CandleSync:
    def __init__(self, settings: Settings, moex: MoexClient, *, metrics: Metrics | None = None):
        self.metrics = metrics or Metrics()
        self.settings = settings
        self.moex = moex
        self.sync_lock = Lock()
        self.cache = TTLCache[tuple[str, date, date], SyncResult](
            settings.moex_sync_ttl,
            settings.moex_sync_cache_size,
        )

    def run(self, session: Session, ticker: str, period: DateRange) -> SyncResult:
        try:
            result = self._run(session, ticker, period)
        except Exception:
            self.metrics.sync.labels("error").inc()
            event("sync_failed", logging.WARNING, ticker=ticker)
            raise
        outcome = "cached" if result.cached else "success"
        self.metrics.sync.labels(outcome).inc()
        self.metrics.candles.inc(result.candles_upserted)
        event(
            "sync_completed",
            ticker=ticker,
            result=outcome,
            candles_upserted=result.candles_upserted,
        )
        return result

    def _run(self, session: Session, ticker: str, period: DateRange) -> SyncResult:
        validate_range(period, self.settings.moex_sync_max_days)
        if period.date_to >= datetime.now(MOSCOW).date():
            raise ApiError(422, message="Синхронизация доступна только до текущей даты Москвы")
        key = ticker, period.date_from, period.date_to
        live = self.settings.moex_mode == "live"
        if live and (cached := self.cache.get(key)) is not None:
            self.metrics.cache("sync", True)
            return cached.model_copy(update={"cached": True, "candles_upserted": 0})

        with self._sync_permit() if live else nullcontext():
            if live and (cached := self.cache.get(key)) is not None:
                self.metrics.cache("sync", True)
                return cached.model_copy(update={"cached": True, "candles_upserted": 0})
            if live:
                self.metrics.cache("sync", False)
            deadline = self.moex.deadline()
            catalog = self.moex.catalog(deadline)
            item = next((candidate for candidate in catalog if candidate.ticker == ticker), None)
            if item is None:
                with session.begin():
                    saved = instrument.find(session, ticker)
                    if saved is None:
                        raise instrument_not_found()
                    item = InstrumentItem.model_validate(saved)
            candles = self.moex.candles(ticker, period.date_from, period.date_to, deadline)
            with session.begin():
                instrument_id, synced_at = instrument.upsert(session, item)
                count = candle.upsert(session, instrument_id, candles)
            result = SyncResult(
                ticker=ticker,
                date_from=period.date_from,
                date_to=period.date_to,
                candles_received=len(candles),
                candles_upserted=count,
                cached=False,
                synced_at=synced_at,
            )
            if live:
                self.cache.put(key, result)
            return result

    @contextmanager
    def _sync_permit(self):
        if not self.sync_lock.acquire(blocking=False):
            raise ApiError(429, retry_after=1)
        try:
            yield
        finally:
            self.sync_lock.release()


def history(
    session: Session,
    ticker: str,
    period: DateRange,
    limit: int,
    offset: int,
) -> CandleList:
    validate_range(period)
    saved = instrument.find(session, ticker)
    if saved is None:
        raise instrument_not_found()
    items, total, first, last = candle.page(session, saved.id, period, limit, offset)
    return CandleList(
        ticker=ticker,
        items=[CandleItem.model_validate(item) for item in items],
        total=total,
        actual_date_from=first,
        actual_date_to=last,
    )
