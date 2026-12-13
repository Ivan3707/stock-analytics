import ssl
from unittest.mock import Mock

import httpx
import pytest

from app.core.config import Settings
from app.core.exceptions import ApiError
from app.integrations.moex.client import MoexClient


@pytest.fixture
def live_settings():
    return Settings(
        _env_file=None,
        moex_mode="live",
        moex_base_url="https://iss.moex.com/iss",
        moex_max_retries=0,
    )


def test_default_tls_uses_httpx_verification(live_settings, monkeypatch):
    monkeypatch.setenv("MOEX_CA_FILE", "")
    monkeypatch.setenv("SSL_CERT_FILE", "ignored.pem")
    settings = Settings(
        _env_file=None,
        moex_mode=live_settings.moex_mode,
        moex_base_url=live_settings.moex_base_url,
    )
    client_factory = Mock()
    monkeypatch.setattr(httpx, "Client", client_factory)

    MoexClient(settings)

    assert settings.moex_ca_file is None
    assert client_factory.call_args.kwargs["verify"] is True
    assert client_factory.call_args.kwargs["trust_env"] is False


def test_ca_file_adds_certificates_to_verified_context(live_settings, tmp_path, monkeypatch):
    original, added = httpx.create_ssl_context(trust_env=False).get_ca_certs(binary_form=True)[:2]
    base = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    base.load_verify_locations(cadata=ssl.DER_cert_to_PEM_cert(original))
    ca_file = tmp_path / "extra.pem"
    ca_file.write_text(ssl.DER_cert_to_PEM_cert(added), encoding="ascii")
    live_settings.moex_ca_file = ca_file
    create_context = Mock(return_value=base)
    client_factory = Mock()
    monkeypatch.setattr(httpx, "create_ssl_context", create_context)
    monkeypatch.setattr(httpx, "Client", client_factory)

    MoexClient(live_settings)

    create_context.assert_called_once_with(trust_env=False)
    context = client_factory.call_args.kwargs["verify"]
    assert context is base
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname
    assert set(context.get_ca_certs(binary_form=True)) == {original, added}
    assert client_factory.call_args.kwargs["trust_env"] is False


@pytest.mark.parametrize(
    ("content", "message"),
    [(None, "CA-файл не найден"), ("invalid PEM", "ожидается PEM-файл")],
)
def test_invalid_ca_configuration_fails_before_client_creation(
    live_settings,
    tmp_path,
    monkeypatch,
    content,
    message,
):
    ca_file = tmp_path / "extra.pem"
    if content is not None:
        ca_file.write_text(content, encoding="ascii")
    live_settings.moex_ca_file = ca_file
    client_factory = Mock()
    monkeypatch.setattr(httpx, "Client", client_factory)

    with pytest.raises(ValueError, match=f"MOEX_CA_FILE: {message}"):
        MoexClient(live_settings)

    client_factory.assert_not_called()


def test_mock_transport_works_without_extra_ca(monkeypatch):
    monkeypatch.setenv("MOEX_CA_FILE", "")
    settings = Settings(_env_file=None)

    def mock(request):
        assert request.url.host == "127.0.0.1"
        return httpx.Response(
            200,
            json={
                "securities": {"columns": ["SECID", "BOARDID"], "data": []},
            },
        )

    moex = MoexClient(settings, httpx.MockTransport(mock))
    try:
        assert moex.catalog(moex.deadline()) == ()
    finally:
        moex.close()


def test_reports_tls_reason_without_logging_exception_text(live_settings, caplog):
    def mock(_request):
        tls_error = ssl.SSLCertVerificationError("sensitive TLS details")
        tls_error.verify_message = "self-signed certificate in certificate chain"
        raise httpx.ConnectError("sensitive request details") from tls_error

    moex = MoexClient(live_settings, httpx.MockTransport(mock))
    try:
        with pytest.raises(ApiError) as error:
            moex.catalog(moex.deadline())
    finally:
        moex.close()

    assert error.value.status == 503
    assert "type=ConnectError" in caplog.text
    assert "tls_reason=self-signed certificate in certificate chain" in caplog.text
    assert "sensitive" not in caplog.text


def test_reports_upstream_status_without_logging_body(live_settings, caplog):
    transport = httpx.MockTransport(lambda _: httpx.Response(403, text="sensitive body"))
    moex = MoexClient(live_settings, transport)
    try:
        with pytest.raises(ApiError) as error:
            moex.catalog(moex.deadline())
    finally:
        moex.close()

    assert error.value.status == 503
    assert "MOEX HTTP response status=403" in caplog.text
    assert "sensitive" not in caplog.text
