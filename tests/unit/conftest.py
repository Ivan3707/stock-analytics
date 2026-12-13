import pytest

from app.core.config import Settings


@pytest.fixture(autouse=True)
def clear_app_settings(monkeypatch):
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
