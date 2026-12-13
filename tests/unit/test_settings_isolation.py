from unittest.mock import Mock

from app import __main__


def test_entrypoint_uses_one_settings_instance(monkeypatch):
    settings = Mock(log_level="INFO")
    load = Mock(return_value=settings)
    factory = Mock()
    run = Mock()
    monkeypatch.setattr(__main__, "Settings", load)
    monkeypatch.setattr(__main__, "configure_logging", Mock())
    monkeypatch.setattr(__main__, "create_app", factory)
    monkeypatch.setattr(__main__.uvicorn, "run", run)
    __main__.main()
    load.assert_called_once_with()
    factory.assert_called_once_with(settings)
    assert run.call_args.args == (factory.return_value,)
    assert run.call_args.kwargs["workers"] == 1
    assert run.call_args.kwargs["access_log"] is False
