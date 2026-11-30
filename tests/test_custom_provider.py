
import json
import socket

import httpx
import pytest

from app.services.llm.providers.custom import CustomProvider
from app.services.llm.providers.groq import ALLOWED_CATEGORIES


_MOCK_GETADDRINFO = lambda *args, **kwargs: [
    (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
]


def test_custom_provider_initialization(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", _MOCK_GETADDRINFO)
    provider = CustomProvider(
        api_key="test-key",
        model="test-model",
        base_url="https://example.com/v1",
    )

    assert provider.model == "test-model"
    assert provider.base_url == "https://example.com/v1"


def test_custom_provider_requires_model():
    with pytest.raises(ValueError):
        CustomProvider(
            api_key="test-key",
            model="",
            base_url="https://example.com/v1",
        )


def test_custom_provider_requires_base_url():
    with pytest.raises(ValueError):
        CustomProvider(
            api_key="test-key",
            model="test-model",
            base_url="",
        )


def test_custom_provider_empty_skill(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", _MOCK_GETADDRINFO)
    provider = CustomProvider(
        api_key="test-key",
        model="test-model",
        base_url="https://example.com/v1",
    )

    with pytest.raises(ValueError):
        provider.suggest("")


def test_custom_provider_success(monkeypatch):
    expected = {
        "name": "Python",
        "description": "A programming language.",
        "category": sorted(ALLOWED_CATEGORIES)[0],
        "aliases": ["Python", "Py"],
    }

    mock_response = httpx.Response(
        200,
        request=httpx.Request(
            "POST", "https://example.com/v1/chat/completions"
        ),
        json={
            "choices": [
                {
                    "message": {
                        "content": json.dumps(expected)
                    }
                }
            ]
        },
    )

    def mock_post(url, **kwargs):
        assert url == "https://example.com/v1/chat/completions"
        assert kwargs["follow_redirects"] is False
        return mock_response

    monkeypatch.setattr(
        "app.services.llm.providers.custom.httpx.post",
        mock_post,
    )
    monkeypatch.setattr(socket, "getaddrinfo", _MOCK_GETADDRINFO)

    provider = CustomProvider(
        api_key="test-key",
        model="test-model",
        base_url="https://example.com/v1",
    )

    assert provider.suggest("Python") == expected


def test_custom_provider_invalid_json(monkeypatch):
    mock_response = httpx.Response(
        200,
        request=httpx.Request(
            "POST", "https://example.com/v1/chat/completions"
        ),
        json={
            "choices": [
                {
                    "message": {
                        "content": "invalid json"
                    }
                }
            ]
        },
    )

    def mock_post(url, **kwargs):
        assert kwargs["follow_redirects"] is False
        return mock_response

    monkeypatch.setattr(
        "app.services.llm.providers.custom.httpx.post",
        mock_post,
    )
    monkeypatch.setattr(socket, "getaddrinfo", _MOCK_GETADDRINFO)

    provider = CustomProvider(
        api_key="test-key",
        model="test-model",
        base_url="https://example.com/v1",
    )

    with pytest.raises(ValueError):
        provider.suggest("Python")


def test_custom_provider_accepts_public_https_url(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("8.8.8.8", 443))
        ],
    )

    provider = CustomProvider(
        api_key="test-key",
        model="test-model",
        base_url="https://api.example.com/v1",
    )

    assert provider.base_url == "https://api.example.com/v1"


def test_custom_provider_rejects_localhost(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 8000))
        ],
    )

    with pytest.raises(ValueError):
        CustomProvider(
            api_key="test-key",
            model="test-model",
            base_url="http://localhost:8000/v1",
        )


def test_custom_provider_rejects_cloud_metadata_ip():
    with pytest.raises(ValueError):
        CustomProvider(
            api_key="test-key",
            model="test-model",
            base_url="http://169.254.169.254",
        )
