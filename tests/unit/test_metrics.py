from math import isnan
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import OperationalError

from app.api.dependencies import get_session
from app.core.config import Settings
from app.core.metrics import BUCKETS
from app.factory import create_app
from app.repositories import instrument


@pytest.fixture
def api():
    def offline(_):
        pytest.fail("Unexpected external request")

    app = create_app(Settings(_env_file=None), moex_transport=httpx.MockTransport(offline))
    with TestClient(app) as client:
        yield client, app.state.metrics.registry.get_sample_value


def test_export_and_isolated_registries(api):
    client, sample = api
    assert isnan(sample("database_up"))
    assert client.get("/missing").status_code == 404
    response = client.get("/metrics")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert "# TYPE http_requests_total counter" in response.text
    assert "# TYPE http_request_duration_seconds histogram" in response.text
    assert "/metrics" not in client.get("/metrics").text
    other = create_app(Settings(_env_file=None))
    assert other.state.metrics.registry is not client.app.state.metrics.registry
    assert not list(other.state.metrics.requests.collect()[0].samples)


def test_cardinality_errors_and_gauge(api, monkeypatch):
    client, sample = api
    route = "/api/v1/instruments/{ticker}"

    def fail(*args):
        assert sample("http_requests_in_progress") == 1
        raise RuntimeError("private")

    monkeypatch.setattr(instrument, "details", fail)
    for i in range(3):
        assert client.get(f"/api/v1/instruments/SECRET{i}?q=private").status_code == 500
        assert client.request(f"CUSTOM{i}", f"/absent/{i}").status_code == 404
    assert client.get("/api/v1/instruments/A.B").status_code == 422
    labels = {"method": "GET", "route": route}
    assert sample("http_requests_total", labels | {"status": "500"}) == 3
    assert sample("http_requests_total", labels | {"status": "422"}) == 1
    assert sample("http_requests_total", dict(method="OTHER", route="unknown", status="404")) == 3
    assert sample("http_request_duration_seconds_count", labels) == 4
    for bound in BUCKETS:
        assert (
            sample("http_request_duration_seconds_bucket", labels | {"le": str(float(bound))})
            is not None
        )
    assert sample("http_requests_in_progress") == 0
    data = client.get("/metrics").text
    assert all(value not in data for value in ("SECRET", "private", "CUSTOM", "/absent"))


def test_database_observation_and_health_exclusion(api):
    client, sample = api
    session = SimpleNamespace(execute=lambda _: None)
    client.app.dependency_overrides[get_session] = lambda: session
    assert client.get("/health").status_code == 200
    assert sample("database_up") == 1
    assert "/health" not in client.get("/metrics").text

    def unavailable(_):
        raise OperationalError("SELECT 1", {}, ValueError("private"))

    session.execute = unavailable
    assert client.get("/health").status_code == 503
    assert sample("database_up") == 0
    assert sample("http_requests_total", dict(method="GET", route="/health", status="503")) == 1
    session.execute = lambda _: None
    assert client.get("/health").status_code == 200
    assert sample("database_up") == 1


@pytest.mark.parametrize("operation", ["indicators", "statistics", "analysis"])
def test_analytics_timing_includes_handled_errors(api, monkeypatch, operation):
    client, sample = api
    monkeypatch.setattr(instrument, "find", lambda *args: None)
    response = client.get(
        f"/api/v1/instruments/SBER/{operation}?date_from=2025-01-01&date_to=2025-01-02"
    )
    assert response.status_code == 404
    assert sample("analytics_duration_seconds_count", {"operation": operation}) == 1
