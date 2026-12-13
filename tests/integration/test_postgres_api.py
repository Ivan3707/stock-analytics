import os
from dataclasses import replace
from decimal import Decimal
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, inspect, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker
from sqlalchemy.schema import CreateSchema, DropSchema

from app import main
from app.core.config import Settings
from app.models import Candle, Instrument
from app.repositories import candle

pytestmark = pytest.mark.integration
BASE = "/api/v1/instruments"
DATES = {"date_from": "2025-01-01", "date_to": "2025-01-03"}


@pytest.fixture
def database():
    value = os.getenv("TEST_DATABASE_URL")
    if not value:
        pytest.fail("Set TEST_DATABASE_URL to a dedicated PostgreSQL database ending in _test")
    url = make_url(value)
    if url.drivername != "postgresql+psycopg" or not (url.database or "").endswith("_test"):
        pytest.fail("TEST_DATABASE_URL must use postgresql+psycopg and an *_test database")

    schema = f"stage1_{uuid4().hex}"
    admin = create_engine(url, hide_parameters=True, connect_args={"connect_timeout": 3})
    engine = create_engine(
        url,
        hide_parameters=True,
        connect_args={"connect_timeout": 3, "options": f"-c search_path={schema} -c timezone=UTC"},
    )
    try:
        with admin.begin() as connection:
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
    monkeypatch.setattr(main, "create_database", lambda _: (database, sessions))
    app = main.create_app(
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
