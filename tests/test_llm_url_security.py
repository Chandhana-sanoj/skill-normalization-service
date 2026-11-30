
import socket

import pytest

from app.services.llm.url_security import validate_provider_url


def fake_dns(monkeypatch, *ips):
    records = [
        (
            socket.AF_INET6 if ":" in ip else socket.AF_INET,
            socket.SOCK_STREAM,
            6,
            "",
            (ip, 443, 0, 0) if ":" in ip else (ip, 443),
        )
        for ip in ips
    ]

    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: records,
    )


def test_accepts_public_https_url(monkeypatch):
    fake_dns(monkeypatch, "8.8.8.8")

    result = validate_provider_url("https://api.example.com/v1")

    assert result == "https://api.example.com/v1"


def test_rejects_public_http_url(monkeypatch):
    fake_dns(monkeypatch, "8.8.8.8")

    with pytest.raises(ValueError, match="HTTPS"):
        validate_provider_url("http://api.example.com/v1")


def test_allows_localhost_for_ollama(monkeypatch):
    fake_dns(monkeypatch, "127.0.0.1", "::1")

    result = validate_provider_url(
        "http://localhost:11434",
        allow_ollama_private=True,
    )

    assert result == "http://localhost:11434"


def test_rejects_localhost_for_custom_provider(monkeypatch):
    fake_dns(monkeypatch, "127.0.0.1")

    with pytest.raises(ValueError, match="Loopback"):
        validate_provider_url("http://localhost:8000/v1")


def test_allows_explicitly_allowlisted_private_host(monkeypatch):
    fake_dns(monkeypatch, "192.168.1.10")
    monkeypatch.setenv("LLM_ALLOWED_PRIVATE_HOSTS", "internal-llm.example.com")

    result = validate_provider_url("http://internal-llm.example.com:8000/v1")

    assert result == "http://internal-llm.example.com:8000/v1"


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest/meta-data",
        "http://100.100.100.200/latest/meta-data",
    ],
)
def test_blocks_cloud_metadata_addresses(url):
    with pytest.raises(ValueError, match="blocked"):
        validate_provider_url(url, allow_ollama_private=True)


def test_rejects_embedded_credentials(monkeypatch):
    fake_dns(monkeypatch, "8.8.8.8")

    with pytest.raises(ValueError, match="credentials"):
        validate_provider_url("https://user:password@example.com/v1")


def test_rejects_query_strings(monkeypatch):
    fake_dns(monkeypatch, "8.8.8.8")

    with pytest.raises(ValueError, match="query string"):
        validate_provider_url("https://example.com/v1?token=secret")


def test_rejects_unsupported_scheme():
    with pytest.raises(ValueError, match="HTTP or HTTPS"):
        validate_provider_url("ftp://example.com/model")


def test_rejects_unresolvable_hostname(monkeypatch):
    def fail_dns(*args, **kwargs):
        raise socket.gaierror("DNS lookup failed")

    monkeypatch.setattr(socket, "getaddrinfo", fail_dns)

    with pytest.raises(ValueError, match="could not be resolved"):
        validate_provider_url("https://unknown.example.com/v1")
