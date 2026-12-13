import os
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app import factory
from app.core.config import Settings
from app.models import Candle, Instrument
from app.repositories import candle
from tests.database_url import checked_database_url

pytestmark = pytest.mark.integration
BASE = "/api/v1/instruments"
DATES = {"date_from": "2025-01-01", "date_to": "2025-01-03"}


@pytest.fixture
def database():
    value = os.getenv("TEST_DATABASE_URL")
    if not value:
        pytest.fail("Set TEST_DATABASE_URL to a dedicated PostgreSQL database ending in _test")
    try:
        url = checked_database_url(value)
    except ValueError as exc:
        pytest.fail(str(exc))

    schema = f"stage1_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    engine = create_engine(
        url,
        hide_parameters=True,
        connect_args={"connect_timeout": 3, "options": f"-c search_path={schema} -c timezone=UTC"},
    )
    try:
        with admin.begin() as connection:
            if connection.scalar(select(func.current_database())) != url.database:
                pytest.fail("Connected database does not match TEST_DATABASE_URL")
            connection.execute(CreateSchema(schema))
        try:
            config = Config("alembic.ini")
            with engine.begin() as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
                assert {"instruments", "candles", "alembic_version"} <= set(
                    inspect(connection).get_table_names(schema=schema)
                )
            yield engine
        finally:
            engine.dispose()
            with admin.begin() as connection:
                connection.execute(DropSchema(schema, cascade=True))
    finally:
        admin.dispose()


@pytest.fixture
def api(database, monkeypatch, iss):
    calls = []
    scenario = {"close": 11, "broken_page": False}

    def mock(request):
        calls.append(request)
        assert request.url.host == "127.0.0.1"
        if request.url.path.endswith("/boards/TQBR/securities.json"):
            return httpx.Response(
                200,
                json={
                    "securities": {"columns": iss.securities, "data": iss.catalog},
                },
            )
        assert request.url.path.endswith("/candles.json")
        assert request.url.params["interval"] == "24"
        ticker = request.url.path.split("/")[-2]
        offset = int(request.url.params["start"])
        if scenario["broken_page"] and offset > 0:
            return httpx.Response(200, json={"wrong": {"columns": [], "data": []}})
        rows = []
        if ticker == "SBER" and offset == 0:
            rows = [
                ["2025-01-02", 10, 12, 9, 10, 20],
                [*iss.candle[:4], scenario["close"], iss.candle[5]],
            ]
        return httpx.Response(200, json={"candles": {"columns": iss.candles, "data": rows}})

    sessions = sessionmaker(database, expire_on_commit=False)
    monkeypatch.setattr(factory, "create_database", lambda _: (database, sessions))
    app = factory.create_app(
        Settings(_env_file=None, moex_mode="mock", moex_base_url="http://127.0.0.1:8080/iss"),
        moex_transport=httpx.MockTransport(mock),
    )
    with TestClient(app) as client:
        yield client, calls, scenario, sessions


def test_sync_upsert_and_read_with_real_postgres(api):
    client, calls, scenario, sessions = api
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get(BASE).json() == {"items": [], "total": 0}
    assert client.get(f"{BASE}/search?q=sber").json()["total"] == 2

    first = client.post(f"{BASE}/sber/sync", json=DATES)
    assert first.status_code == 200
    assert first.json()["candles_upserted"] == 2
    scenario["close"] = 11.5
    second = client.post(f"{BASE}/SBER/sync", json=DATES)
    assert second.status_code == 200
    assert second.json()["candles_received"] == second.json()["candles_upserted"] == 2
    assert second.json()["cached"] is False
    assert [int(r.url.params["start"]) for r in calls if r.url.path.endswith("/candles.json")] == [
        0,
        2,
        0,
        2,
    ]

    call_count = len(calls)
    detail = client.get(f"{BASE}/SBER").json()
    assert detail["latest_close"] == 11.5
    assert detail["latest_candle_date"] == "2025-01-03"
    assert detail["candles_count"] == 2
    assert detail["last_synced_at"] == second.json()["synced_at"]
    history = client.get(f"{BASE}/SBER/candles", params={**DATES, "limit": 1}).json()
    assert history["items"] == [
        {"date": "2025-01-02", "open": 10, "high": 12, "low": 9, "close": 10, "volume": 20},
    ]
    assert history["total"] == 2
    assert history["actual_date_from"] == "2025-01-02"
    assert history["actual_date_to"] == "2025-01-03"
    after_last = client.get(f"{BASE}/SBER/candles", params={**DATES, "offset": 5}).json()
    assert after_last == {**history, "items": []}
    assert client.get(f"{BASE}?offset=9").json() == {"items": [], "total": 1}
    assert len(calls) == call_count

    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Instrument)) == 1
        assert session.scalar(select(func.count()).select_from(Candle)) == 2
        assert session.scalar(select(Candle.close).order_by(Candle.date.desc())) == Decimal(
            "11.50000000"
        )


def test_known_instrument_with_no_candles(api):
    client, _, _, _ = api
    response = client.post(f"{BASE}/SBERP/sync", json=DATES)
    assert response.status_code == 200
    assert response.json()["candles_received"] == response.json()["candles_upserted"] == 0
    detail = client.get(f"{BASE}/SBERP").json()
    assert detail["latest_close"] is None
    assert detail["latest_candle_date"] is None
    assert detail["candles_count"] == 0


def test_upstream_error_leaves_db_empty(api):
    client, _, scenario, _ = api
    scenario["broken_page"] = True
    assert client.post(f"{BASE}/SBER/sync", json=DATES).status_code == 502
    assert client.get(f"{BASE}/SBER").status_code == 404
    assert client.get(BASE).json() == {"items": [], "total": 0}


def test_constraint_failure_rolls_back_instrument_and_candles(api, monkeypatch):
    client, _, _, sessions = api
    upsert = candle.upsert

    def write_invalid(session, instrument_id, rows):
        assert upsert(session, instrument_id, rows[:1]) == 1
        return upsert(session, instrument_id, [replace(rows[1], volume=-1)])

    monkeypatch.setattr(candle, "upsert", write_invalid)
    response = client.post(f"{BASE}/SBER/sync", json=DATES)
    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Instrument)) == 0
        assert session.scalar(select(func.count()).select_from(Candle)) == 0


def test_migration_downgrade(database):
    config = Config("alembic.ini")
    with database.begin() as connection:
        config.attributes["connection"] = connection
        command.downgrade(config, "base")
        assert not inspect(connection).has_table("instruments")
        assert not inspect(connection).has_table("candles")


def test_analytics_uses_the_entire_saved_range_without_warmup_or_moex(api):
    client, calls, _, sessions = api
    start = date(2025, 1, 1)
    with sessions.begin() as session:
        saved = Instrument(ticker="SBER", name="Сбербанк", currency="RUB", board="TQBR")
        session.add(saved)
        session.flush()
        for index in reversed(range(122)):
            day = start + timedelta(days=index + (index >= 50))
            price = Decimal(5000 if index in (0, 121) else 100 + index)
            session.add(
                Candle(
                    instrument_id=saved.id,
                    date=day,
                    open=price,
                    high=price + 1,
                    low=price - 1,
                    close=price,
                    volume=200 if index == 120 else 100,
                )
            )

    last = start + timedelta(days=121)
    dates = {"date_from": "2025-01-02", "date_to": last.isoformat()}
    indicators = client.get(
        f"{BASE}/sber/indicators",
        params=dates | {"sma_short": 2, "sma_long": 3},
    )
    statistics = client.get(f"{BASE}/sber/statistics", params=dates)
    analysis = client.get(f"{BASE}/sber/analysis", params=dates)
    assert indicators.status_code == statistics.status_code == analysis.status_code == 200
    series = indicators.json()
    assert series["candles_count"] == len(series["items"]) == 120
    assert series["actual_date_from"] == dates["date_from"]
    assert series["actual_date_to"] == dates["date_to"]
    assert series["items"][0]["sma_short"] is None
    assert series["items"][1]["sma_short"] == 101.5
    assert series["items"][-1]["sma_long"] == 219
    assert str(start + timedelta(days=50)) not in {row["date"] for row in series["items"]}

    stats = statistics.json()
    assert stats["return_percent"] == pytest.approx((220 / 101 - 1) * 100)
    assert stats["max_price"] == 221
    assert stats["min_price"] == 100
    assert stats["average_price"] == 160.5
    assert stats["max_drawdown_percent"] == 0
    assert stats["volume_change_percent"] == 100
    summary = analysis.json()
    assert summary["as_of"] == dates["date_to"]
    assert summary["price"] == 220
    assert summary["indicators"]["sma_20"] == 210.5
    assert summary["indicators"]["sma_50"] == 195.5
    assert summary["trend"] == "bullish"
    assert summary["market_state"] == "overbought"
    assert summary["momentum"] == "neutral"
    assert summary["volume_activity"] == "high"
    assert summary["statistics"] == {key: stats[key] for key in summary["statistics"]}
    assert calls == []
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(Candle)) == 122
        assert session.scalar(select(Instrument.last_synced_at)) is None


def test_analytics_distinguishes_empty_range_and_missing_ticker(api):
    client, calls, _, sessions = api
    with sessions.begin() as session:
        session.add(Instrument(ticker="SBER", name="Сбербанк", currency="RUB", board="TQBR"))
    for endpoint in ("indicators", "statistics", "analysis"):
        empty = client.get(f"{BASE}/SBER/{endpoint}", params=DATES)
        unknown = client.get(f"{BASE}/UNKNOWN/{endpoint}", params=DATES)
        assert empty.status_code == unknown.status_code == 404
        assert empty.json()["error"]["code"] == "CANDLES_NOT_FOUND"
        assert unknown.json()["error"]["code"] == "INSTRUMENT_NOT_FOUND"
    assert calls == []
