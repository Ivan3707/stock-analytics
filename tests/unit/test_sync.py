from contextlib import contextmanager
from datetime import UTC, date, datetime
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.core.exceptions import ApiError
from app.integrations.moex.parser import MOSCOW
from app.repositories import candle, instrument
from app.schemas.candle import DateRange
from app.schemas.instrument import InstrumentItem
from app.services.candle import CandleSync

DAY = date(2025, 1, 3)
PERIOD = DateRange(date_from=DAY, date_to=DAY)
INSTRUMENT = InstrumentItem(ticker="SBER", name="Сбербанк", currency="RUB", board="TQBR")
NOW = datetime(2025, 1, 4, tzinfo=UTC)


@pytest.fixture
def sync_setup(monkeypatch):
    def make(live, *, failures=None):
        calls = []
        failures = iter(failures or [])
        url = "https://iss.moex.com/iss" if live else "http://127.0.0.1:8080/iss"
        settings = Settings(
            _env_file=None,
            moex_mode="live" if live else "mock",
            moex_base_url=url,
        )

        @contextmanager
        def begin():
            calls.append("begin")
            yield
            if failure := next(failures, None):
                calls.append("rollback")
                raise failure
            calls.append("commit")

        def catalog(deadline):
            calls.append("catalog")
            return [INSTRUMENT]

        def candles(ticker, first, last, deadline):
            assert (ticker, first, last) == ("SBER", DAY, DAY)
            calls.append("candles")
            return [object()]

        def upsert_instrument(session, item):
            assert item == INSTRUMENT
            assert calls[-1] == "begin"
            calls.append("instrument")
            return 1, NOW

        def upsert_candles(session, instrument_id, rows):
            assert instrument_id == 1
            assert calls[-1] == "instrument"
            calls.append("write_candles")
            return len(rows)

        monkeypatch.setattr(instrument, "upsert", upsert_instrument)
        monkeypatch.setattr(candle, "upsert", upsert_candles)
        moex = SimpleNamespace(deadline=lambda: 10, catalog=catalog, candles=candles)
        return CandleSync(settings, moex), SimpleNamespace(begin=begin), calls

    return make


def test_store_once_and_cache_after_commit(sync_setup):
    sync, session, calls = sync_setup(live=True)
    first = sync.run(session, "SBER", PERIOD)
    second = sync.run(session, "SBER", PERIOD)
    assert not first.cached
    assert first.candles_upserted == 1
    assert second.cached
    assert second.candles_received == first.candles_received == 1
    assert second.candles_upserted == 0
    assert second.synced_at == first.synced_at == NOW
    sample = sync.metrics.registry.get_sample_value
    assert sample("sync_operations_total", {"result": "success"}) == 1
    assert sample("sync_operations_total", {"result": "cached"}) == 1
    assert sample("moex_cache_hits_total", {"cache": "sync"}) == 1
    assert sample("moex_cache_misses_total", {"cache": "sync"}) == 1
    assert sample("candles_upserted_total") == 1
    assert calls == ["catalog", "candles", "begin", "instrument", "write_candles", "commit"]


def test_sync_cutoff_is_moscow_midnight(sync_setup, monkeypatch):
    class Midnight(datetime):
        @classmethod
        def now(cls, tz=None):
            assert tz == MOSCOW
            return datetime(2025, 1, 3, 21, tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr("app.services.candle.datetime", Midnight)
    sync, session, calls = sync_setup(live=True)
    today = date(2025, 1, 4)
    with pytest.raises(ApiError) as error:
        sync.run(session, "SBER", DateRange(date_from=DAY, date_to=today))
    assert error.value.status == 422
    assert calls == []
    assert sync.run(session, "SBER", PERIOD).candles_upserted == 1


def test_mock_repeats_upsert_even_with_sync_lock_held(sync_setup):
    sync, session, calls = sync_setup(live=False)
    with sync.sync_lock:
        for _ in range(2):
            assert not sync.run(session, "SBER", PERIOD).cached
    assert calls.count("commit") == 2


def test_live_concurrent_sync_is_rejected(sync_setup):
    sync, session, calls = sync_setup(live=True)
    with sync.sync_lock, pytest.raises(ApiError) as exc:
        sync.run(session, "SBER", PERIOD)
    assert exc.value.status == 429
    assert exc.value.headers == {"Retry-After": "1"}
    assert calls == []


def test_commit_failure_does_not_add_cache_entry(sync_setup):
    sync, session, calls = sync_setup(live=True, failures=[RuntimeError("commit failed")])
    with pytest.raises(RuntimeError, match="commit failed"):
        sync.run(session, "SBER", PERIOD)
    sample = sync.metrics.registry.get_sample_value
    assert sample("candles_upserted_total") == 0
    assert sample("sync_operations_total", {"result": "error"}) == 1
    assert not sync.run(session, "SBER", PERIOD).cached
    assert calls.count("candles") == 2
    assert calls.count("rollback") == calls.count("commit") == 1


def test_upstream_failure_prevents_opening_transaction(sync_setup):
    sync, session, calls = sync_setup(live=True)

    def fail(*args):
        raise ApiError(502)

    sync.moex.candles = fail
    with pytest.raises(ApiError):
        sync.run(session, "SBER", PERIOD)
    assert calls == ["catalog"]
