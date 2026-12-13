import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.integrations.moex import cache


@pytest.mark.parametrize(
    "url",
    [
        "https://iss.moex.com/iss",
        "http://127.0.0.1.evil.example:8080/iss",
        "http://wiremock:8080/iss?redirect=1",
        "http://user:pass@localhost:8080/iss",
        "http://localhost/iss",
        "http://localhost:0/iss",
    ],
)
def test_mock_rejects_non_local_or_ambiguous_urls(url):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, moex_mode="mock", moex_base_url=url)


def test_live_minimum_rate():
    with pytest.raises(ValidationError, match="at least one second"):
        Settings(
            _env_file=None,
            moex_mode="live",
            moex_base_url="https://iss.moex.com/iss",
            moex_request_interval=0.1,
        )


def test_url_uses_raw_password_field():
    settings = Settings(_env_file=None, postgres_password="p%#@:?")
    assert settings.database_url.password == "p%#@:?"
    assert "p%#@:?" not in str(settings.database_url)


def test_settings_error_does_not_expose_input():
    with pytest.raises(ValidationError) as error:
        Settings(_env_file=None, postgres_password="XYZ", moex_mode="live")
    assert "XYZ" not in str(error.value)
    assert "input_value" not in str(error.value)


def test_ttl_and_eviction(monkeypatch):
    now = [0]
    monkeypatch.setattr(cache, "monotonic", lambda: now[0])
    items = cache.TTLCache(10, 2)
    items.put("a", "first")
    items.put("b", "second")
    items.put("c", "third")
    assert items.get("a") is None
    now[0] = 9
    assert items.get("b") == "second"
    items.put("b", "renewed")
    now[0] = 10
    assert items.get("c") is None
    assert items.get("b") == "renewed"
