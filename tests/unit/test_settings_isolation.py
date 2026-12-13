from runpy import run_module
from unittest.mock import Mock

import pytest


@pytest.mark.parametrize("run_name", ["__main__", "app.main"])
def test_entrypoint_initializes_once(monkeypatch, run_name):
    settings = Mock(app_host="127.0.0.1", app_port=8091, log_level="WARNING")
    load = Mock(return_value=settings)
    configure = Mock()
    factory = Mock()
    run = Mock()
    monkeypatch.setattr("app.core.config.Settings", load)
    monkeypatch.setattr("app.core.logging.configure_logging", configure)
    monkeypatch.setattr("app.factory.create_app", factory)
    monkeypatch.setattr("uvicorn.run", run)

    module = run_module("app.main", run_name=run_name)

    load.assert_called_once_with()
    configure.assert_called_once_with()
    factory.assert_called_once_with(settings)
    assert module["app"] is factory.return_value
    if run_name == "__main__":
        run.assert_called_once_with(
            module["app"],
            host="127.0.0.1",
            port=8091,
            workers=1,
            access_log=False,
            log_level="warning",
        )
    else:
        run.assert_not_called()
