import json
import logging
from datetime import datetime, timedelta

import httpx
from fastapi.testclient import TestClient

from app.api.dependencies import get_session
from app.core.config import Settings
from app.core.logging import request_id
from app.factory import create_app
from app.repositories import instrument


def records(caplog):
    return [json.loads(r.message) for r in caplog.records if r.name == "stock_analytics"]


def test_json_context_in_sync_client_and_no_secrets(caplog):
    seen = []

    def mock(_):
        seen.append(request_id.get())
        return httpx.Response(403, text="hidden-content")

    caplog.set_level(logging.INFO, logger="stock_analytics")
    app = create_app(Settings(_env_file=None), moex_transport=httpx.MockTransport(mock))
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/instruments/sber/sync?token=hidden-query",
            headers={"Authorization": "Bearer hidden-token", "X-Request-ID": "hidden-id"},
            json={"date_from": "2025-01-01", "date_to": "2025-01-02", "password": "hidden-body"},
        )
        assert response.status_code == 503
        rid = response.headers["X-Request-ID"]
        assert seen == [rid]
        assert client.get("/metrics").headers["X-Request-ID"] != rid

    logs = records(caplog)
    assert [item["event"] for item in logs] == [
        "app_started",
        "moex_http_error",
        "sync_failed",
        "request_completed",
        "app_stopped",
    ]
    assert all(item["request_id"] == rid for item in logs[1:-1])
    assert "hidden" not in json.dumps(logs)
    item = logs[-2]
    assert datetime.fromisoformat(item["timestamp"]).utcoffset() == timedelta(0)
    assert item["route"] == "/api/v1/instruments/{ticker}/sync"
    assert item["status_code"] == 503 and item["duration_ms"] >= 0
    assert item["ticker"] == "SBER" and item["level"] == "ERROR"


def test_health_quiet_and_exception_sanitized(caplog, monkeypatch):
    def fail(*args):
        raise RuntimeError("postgresql://admin:secret@db")

    class Session:
        def execute(self, query):
            pass

    caplog.set_level(logging.INFO, logger="stock_analytics")
    app = create_app(Settings(_env_file=None))
    app.dependency_overrides[get_session] = Session
    monkeypatch.setattr(instrument, "details", fail)
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/api/v1/instruments/AB").status_code == 500
    logs = records(caplog)
    assert [item["event"] for item in logs] == [
        "app_started",
        "unhandled_exception",
        "request_completed",
        "app_stopped",
    ]
    assert "secret" not in json.dumps(logs)


def test_success_and_debug_cache_hit_have_distinct_request_contexts(caplog, iss):
    def catalog(request):
        return httpx.Response(
            200, json={"securities": {"columns": iss.securities, "data": iss.catalog}}
        )

    caplog.set_level(logging.DEBUG, logger="stock_analytics")
    app = create_app(
        Settings(_env_file=None, log_level="DEBUG"), moex_transport=httpx.MockTransport(catalog)
    )
    route = "/api/v1/instruments/search"
    with TestClient(app) as client:
        first = client.get(route, params={"q": "sber"})
        second = client.get(route, params={"q": "sber"})
        assert first.status_code == second.status_code == 200
        assert first.headers["X-Request-ID"] != second.headers["X-Request-ID"]
        sample = app.state.metrics.registry.get_sample_value
        assert sample("http_requests_total", dict(method="GET", route=route, status="200")) == 2
        assert sample("http_request_duration_seconds_count", dict(method="GET", route=route)) == 2
    hits = [item for item in records(caplog) if item["event"] == "cache_hit"]
    assert len(hits) == 1
    assert hits[0]["level"] == "DEBUG"
    assert hits[0]["request_id"] == second.headers["X-Request-ID"]
