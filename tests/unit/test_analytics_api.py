from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app.api.dependencies import get_session
from app.core.config import Settings
from app.factory import create_app
from app.repositories import candle, instrument

BASE = "/api/v1/instruments"
DATES = {"date_from": "2025-01-02", "date_to": "2025-01-11"}
CUSTOM = {
    "sma_short": 2,
    "sma_long": 3,
    "ema_short": 2,
    "ema_long": 3,
    "rsi_period": 2,
    "macd_fast": 2,
    "macd_slow": 3,
    "macd_signal": 2,
}


@pytest.fixture
def analytics_api(monkeypatch):
    def no_moex(_request):
        pytest.fail("Analytics attempted to call MOEX")

    rows = [
        SimpleNamespace(
            date=date(2025, 1, day),
            close=Decimal(close),
            high=Decimal(close + 1),
            low=Decimal(close) - Decimal("0.5"),
            volume=volume,
        )
        for day, close, volume in zip(
            (3, 6, 7, 8, 10),
            (1, 2, 6, 3, 7),
            (100, 100, 100, 100, 151),
            strict=True,
        )
    ]
    app = create_app(Settings(_env_file=None), moex_transport=httpx.MockTransport(no_moex))
    session = object()
    app.dependency_overrides[get_session] = lambda: session
    calls = []

    def find(db, ticker):
        assert db is session
        calls.append(ticker)
        return SimpleNamespace(id=12) if ticker == "SBER" else None

    def for_period(db, instrument_id, period):
        assert db is session and instrument_id == 12
        calls.append((period.date_from, period.date_to))
        return [row for row in rows if period.date_from <= row.date <= period.date_to]

    monkeypatch.setattr(instrument, "find", find)
    monkeypatch.setattr(candle, "for_period", for_period)
    with TestClient(app) as client:
        yield client, rows, calls


def test_indicators_apply_custom_parameters_and_preserve_trading_dates(analytics_api):
    client, _, calls = analytics_api
    response = client.get(f"{BASE}/sber/indicators", params=DATES | CUSTOM)
    assert response.status_code == 200
    output = response.json()
    assert output["ticker"] == "SBER"
    assert output["candles_count"] == 5
    assert output["actual_date_from"] == "2025-01-03"
    assert output["actual_date_to"] == "2025-01-10"
    assert output["parameters"] == CUSTOM
    assert [row["date"] for row in output["items"]] == [
        "2025-01-03",
        "2025-01-06",
        "2025-01-07",
        "2025-01-08",
        "2025-01-10",
    ]
    first, second, third, fourth, last = output["items"]
    assert first["close"] == 1
    assert all(value is None for name, value in first.items() if name not in ("date", "close"))
    assert second["sma_short"] == second["ema_short"] == 1.5
    assert third["macd"] == pytest.approx(1.5)
    assert third["macd_signal"] is None
    assert fourth["macd_histogram"] == pytest.approx(-0.5)
    assert last["macd_signal"] == pytest.approx(8 / 9)
    assert last["rsi"] == pytest.approx(700 / 9)
    assert calls == ["SBER", (date(2025, 1, 2), date(2025, 1, 11))]


def test_statistics_response_and_analysis_agree(analytics_api):
    client, _, _ = analytics_api
    stats_response = client.get(f"{BASE}/sber/statistics", params=DATES)
    response = client.get(f"{BASE}/sber/analysis", params=DATES)
    assert stats_response.status_code == response.status_code == 200
    stats = stats_response.json()
    analysis = response.json()
    scope = dict(
        ticker="SBER", candles_count=5, actual_date_from="2025-01-03", actual_date_to="2025-01-10"
    )
    assert {name: stats.pop(name) for name in scope} == scope
    assert {name: analysis[name] for name in scope} == scope
    assert stats["return_percent"] == pytest.approx(600)
    assert stats["max_drawdown_percent"] == pytest.approx(50)
    assert stats["average_price"] == pytest.approx(3.8)
    assert stats["max_price"] == 8
    assert stats["min_price"] == 0.5
    assert stats["average_volume"] == pytest.approx(110.2)
    assert stats["volume_change_percent"] == pytest.approx(51)
    assert analysis["statistics"] == stats
    assert analysis["as_of"] == "2025-01-10"
    assert analysis["price"] == 7
    assert (
        analysis["trend"] == analysis["momentum"] == analysis["market_state"] == "insufficient_data"
    )
    assert analysis["volume_activity"] == "high"
    assert analysis["summary"] == "Торговая активность повышена."
    assert len(analysis["indicators"]) == 8
    assert set(analysis["indicators"].values()) == {None}


@pytest.mark.parametrize("endpoint", ["indicators", "statistics", "analysis"])
def test_missing_instrument_and_known_instrument_without_candles(analytics_api, endpoint):
    client, _, _ = analytics_api
    unknown = client.get(f"{BASE}/UNKNOWN/{endpoint}", params=DATES)
    empty = client.get(
        f"{BASE}/SBER/{endpoint}",
        params={
            "date_from": "2025-02-01",
            "date_to": "2025-02-02",
        },
    )
    assert unknown.status_code == empty.status_code == 404
    assert unknown.json()["error"]["code"] == "INSTRUMENT_NOT_FOUND"
    assert empty.json()["error"]["code"] == "CANDLES_NOT_FOUND"


@pytest.mark.parametrize(
    ("endpoint", "params"),
    [
        ("analysis", {"date_from": "2025-01-02"}),
        ("analysis", {"date_from": "2024-01-01", "date_to": "2025-01-01"}),
        ("statistics", {"date_from": "2025-01-11", "date_to": "2025-01-02"}),
        ("statistics", {"date_from": "2025-02-30", "date_to": "2025-03-01"}),
        ("indicators", {"date_from": "2025-01-03T00:00:00", "date_to": "2025-01-11"}),
        ("indicators", DATES | {"sma_short": 1}),
        ("indicators", DATES | {"sma_long": 251}),
        ("indicators", DATES | {"sma_short": 50}),
        ("indicators", DATES | {"ema_short": 27}),
        ("indicators", DATES | {"ema_long": "foo"}),
        ("indicators", DATES | {"rsi_period": 101}),
        ("indicators", DATES | {"macd_fast": 26}),
        ("indicators", DATES | {"macd_slow": 251}),
        ("indicators", DATES | {"macd_signal": 1}),
    ],
)
def test_parameter_validation_precedes_db_query(analytics_api, endpoint, params):
    client, _, calls = analytics_api
    response = client.get(f"{BASE}/SBER/{endpoint}", params=params)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"
    assert calls == []


def test_boundaries_and_validation_of_ticker(analytics_api):
    client, _, calls = analytics_api
    limits = {"date_from": "2024-02-01", "date_to": "2025-01-31"}
    params = limits | {
        "sma_short": 2,
        "sma_long": 250,
        "ema_long": 250,
        "macd_slow": 250,
        "rsi_period": 100,
        "macd_signal": 100,
    }
    invalid_ticker = client.get(f"{BASE}/BAD.TICKER/indicators", params=params)
    assert invalid_ticker.status_code == 422
    assert not calls
    response = client.get(f"{BASE}/SBER/indicators", params=params)
    assert response.status_code == 200
    assert response.json()["parameters"]["sma_long"] == 250
    assert response.json()["parameters"]["rsi_period"] == 100
    assert response.json()["items"][-1]["sma_long"] is None


def test_nonfinite_numbers_are_serialized_as_json_null(analytics_api):
    client, rows, _ = analytics_api
    rows[0].close = Decimal("NaN")
    rows[0].high = Decimal("Infinity")
    rows[0].low = Decimal("-Infinity")
    one_day = dict(date_from="2025-01-03", date_to="2025-01-03")
    response = client.get(f"{BASE}/SBER/analysis", params=one_day)
    assert response.status_code == 200
    output = response.json()
    assert output["price"] is None
    assert output["statistics"]["average_price"] is None
    assert output["statistics"]["max_price"] is None
    assert output["statistics"]["min_price"] is None
    assert output["summary"] == "Недостаточно данных для аналитической сводки."
    assert "NaN" not in response.text and "Infinity" not in response.text


def test_openapi_exposes_parameters_and_analytics_response_models(analytics_api):
    client, _, _ = analytics_api
    schema = client.get("/openapi.json").json()
    path = schema["paths"][f"{BASE}/{{ticker}}/indicators"]["get"]
    params = {item["name"]: item for item in path["parameters"]}
    assert set(params) == {"ticker", "date_from", "date_to", *CUSTOM}
    assert params["date_from"]["required"]
    assert params["sma_short"]["schema"]["default"] == 20
    models = schema["components"]["schemas"]
    assert models["IndicatorsResponse"]["properties"]["parameters"]["$ref"].endswith(
        "/IndicatorPeriods",
    )
    assert (
        set(models["StatisticsValues"]["properties"])
        - set(
            models["StatisticsResponse"]["properties"],
        )
        == set()
    )
