from contextlib import contextmanager
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.dependencies import get_session
from app.core.config import Settings
from app.factory import create_app
from app.repositories import candle, instrument

BASE = "/api/v1/instruments"


@pytest.fixture
def api(iss):
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(
            200,
            json={
                "securities": {"columns": iss.securities, "data": iss.catalog},
            },
        )

    app = create_app(Settings(_env_file=None), moex_transport=httpx.MockTransport(handler))
    with TestClient(app) as client:
        yield client, app, requests


def test_search_case_insensitive_limit_and_total(api):
    client, _, calls = api
    response = client.get(f"{BASE}/search", params={"q": "сБеР", "limit": 1})
    assert response.status_code == 200
    assert response.json() == {
        "items": [{"ticker": "SBER", "name": "Сбербанк", "currency": "RUB", "board": "TQBR"}],
        "total": 2,
    }
    assert client.get(f"{BASE}/search?q=sberp").json()["total"] == 1
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", f"{BASE}/search?q=%20", None),
        ("GET", f"{BASE}/search?q=SB&limit=101", None),
        ("GET", f"{BASE}?offset=-1", None),
        ("GET", f"{BASE}/SBER.P", None),
        ("GET", f"{BASE}/SBER/candles?date_from=1234&date_to=2025-01-03", None),
        ("GET", f"{BASE}/SBER/candles?date_from=2025-01-01", None),
        ("GET", f"{BASE}/SBER/candles?date_from=2024-01-01&date_to=2025-01-01", None),
        ("POST", f"{BASE}/SBER/sync", {"date_from": 1234, "date_to": "2025-01-03"}),
        ("POST", f"{BASE}/SBER/sync", {"date_from": "2025-02-01", "date_to": "2025-01-01"}),
        ("POST", f"{BASE}/SBER/sync", {"date_from": "9999-12-31", "date_to": "9999-12-31"}),
    ],
)
def test_validation_error_format(api, method, path, body):
    client, _, calls = api
    response = client.request(method, path, json=body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert "details" in error
    assert not calls


def test_details_unknown_and_history_empty(api, monkeypatch):
    client, _, calls = api
    monkeypatch.setattr(instrument, "details", lambda *args: None)
    response = client.get(f"{BASE}/unknown")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "INSTRUMENT_NOT_FOUND"

    def find(_session, ticker):
        assert ticker == "SBER"
        return SimpleNamespace(id=1)

    monkeypatch.setattr(instrument, "find", find)
    monkeypatch.setattr(candle, "page", lambda *args: ([], 0, None, None))
    response = client.get(f"{BASE}/sber/candles?date_from=2025-01-01&date_to=2025-01-03")
    assert response.status_code == 200
    assert response.json() == dict(
        ticker="SBER", interval="1d", items=[], total=0, actual_date_from=None, actual_date_to=None
    )
    assert not calls


@pytest.mark.parametrize(
    "failure,expected",
    [
        (None, 200),
        (OperationalError("SELECT 1", {}, ValueError("private")), 503),
        (RuntimeError("private"), 500),
    ],
)
def test_health_and_sanitized_errors(api, failure, expected):
    client, app, calls = api

    def execute(query):
        assert str(query) == "SELECT 1"
        if failure is not None:
            raise failure

    app.dependency_overrides[get_session] = lambda: SimpleNamespace(execute=execute)
    response = client.get("/health")
    assert response.status_code == expected
    assert "private" not in response.text
    if not failure:
        assert response.json() == {"status": "ok"}
    assert not calls


def test_openapi_documents_endpoints_and_error_schema(api):
    client, _, calls = api
    assert client.get("/docs").status_code == 200
    schema = client.get("/openapi.json").json()
    assert set(schema["paths"]) == {
        "/health",
        "/metrics",
        BASE,
        f"{BASE}/search",
        f"{BASE}/{{ticker}}",
        f"{BASE}/{{ticker}}/candles",
        f"{BASE}/{{ticker}}/sync",
        f"{BASE}/{{ticker}}/indicators",
        f"{BASE}/{{ticker}}/statistics",
        f"{BASE}/{{ticker}}/analysis",
    }
    for path, methods in schema["paths"].items():
        operation = next(iter(methods.values()))
        if path == "/metrics":
            assert "text/plain" in operation["responses"]["200"]["content"]
            continue
        status = "503" if path == "/health" else "422"
        error = operation["responses"][status]["content"]["application/json"]["schema"]
        assert error["$ref"] == "#/components/schemas/ErrorResponse"
    assert not calls


def test_sync_unknown_uses_database_after_catalog(api, monkeypatch):
    client, app, calls = api

    @contextmanager
    def begin():
        assert len(calls) == 1
        yield

    app.dependency_overrides[get_session] = lambda: SimpleNamespace(begin=begin)
    monkeypatch.setattr(instrument, "find", lambda *args: None)
    result = client.post(
        f"{BASE}/unknown/sync",
        json={
            "date_from": "2025-01-03",
            "date_to": "2025-01-03",
        },
    )
    assert result.status_code == 404
    assert result.json()["error"]["code"] == "INSTRUMENT_NOT_FOUND"
