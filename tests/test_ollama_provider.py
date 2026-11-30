
import json
import socket

import httpx
import pytest

from app.services.llm.providers.ollama import OllamaProvider
from app.services.llm.providers.groq import ALLOWED_CATEGORIES


def test_ollama_initialization():
    provider = OllamaProvider(model="llama3.2")

    assert provider.model == "llama3.2"
    assert provider.base_url == "http://localhost:11434"


def test_ollama_requires_model():
    with pytest.raises(ValueError):
        OllamaProvider(model="")


def test_ollama_requires_base_url():
    with pytest.raises(ValueError):
        OllamaProvider(model="llama3.2", base_url="")


def test_ollama_empty_skill():
    provider = OllamaProvider(model="llama3.2")

    with pytest.raises(ValueError):
        provider.suggest("")


def test_ollama_success(monkeypatch):
    expected = {
        "name": "Python",
        "description": "A programming language.",
        "category": sorted(ALLOWED_CATEGORIES)[0],
        "aliases": ["Python", "Py"],
    }

    mock_response = httpx.Response(
        200,
        request=httpx.Request(
            "POST", "http://localhost:11434/api/chat"
        ),
        json={
            "message": {
                "content": json.dumps(expected)
            }
        },
    )

    def mock_post(url, **kwargs):
        assert url == "http://localhost:11434/api/chat"
        assert kwargs["follow_redirects"] is False
        return mock_response

    monkeypatch.setattr(
        "app.services.llm.providers.ollama.httpx.post",
        mock_post,
    )

    provider = OllamaProvider(model="llama3.2")
    result = provider.suggest("Python")

    assert result == expected


def test_ollama_invalid_json(monkeypatch):
    mock_response = httpx.Response(
        200,
        request=httpx.Request(
            "POST", "http://localhost:11434/api/chat"
        ),
        json={
            "message": {
                "content": "invalid json"
            }
        },
    )

    def mock_post(url, **kwargs):
        assert kwargs["follow_redirects"] is False
        return mock_response

    monkeypatch.setattr(
        "app.services.llm.providers.ollama.httpx.post",
        mock_post,
    )

    provider = OllamaProvider(model="llama3.2")

    with pytest.raises(ValueError):
        provider.suggest("Python")


def test_ollama_rejects_cloud_metadata_ip():
    with pytest.raises(ValueError):
        OllamaProvider(
            model="llama3.2",
            base_url="http://169.254.169.254",
        )


def test_ollama_rejects_unapproved_private_host(monkeypatch):
    monkeypatch.setattr(
        socket,
        "getaddrinfo",
        lambda *args, **kwargs: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.1.10", 11434))
        ],
    )

    with pytest.raises(ValueError, match="allowlisted"):
        OllamaProvider(
            model="llama3.2",
            base_url="http://internal-server:11434",
        )


def test_ollama_accepts_localhost():
    provider = OllamaProvider(
        model="llama3.2",
        base_url="http://localhost:11434",
    )

    assert provider.base_url == "http://localhost:11434"
