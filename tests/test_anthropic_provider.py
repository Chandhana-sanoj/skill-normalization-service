
import json
import httpx
import pytest

from app.services.llm.providers.anthropic import AnthropicProvider
from app.services.llm.providers.groq import ALLOWED_CATEGORIES

def test_anthropic_provider_initialization():
    provider = AnthropicProvider(
        api_key="test-key",
        model="claude-test"
    )

    assert provider.model == "claude-test"


def test_anthropic_provider_requires_api_key():
    with pytest.raises(ValueError):
        AnthropicProvider(api_key="", model="claude-test")


def test_anthropic_provider_requires_model():
    with pytest.raises(ValueError):
        AnthropicProvider(api_key="test-key", model="")


def test_anthropic_provider_success(monkeypatch):
    expected = {
        "name": "Python",
        "description": "A programming language.",
        "category": sorted(ALLOWED_CATEGORIES)[0],
        "aliases": ["Python", "Py"]
    }

    mock_response = httpx.Response(
        200,
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"),
        json={
            "content": [
                {
                    "type": "text",
                    "text": json.dumps(expected)
                }
            ]
        }
    )

    monkeypatch.setattr(
        "app.services.llm.providers.anthropic.httpx.post",
        lambda *args, **kwargs: mock_response
    )

    provider = AnthropicProvider(
        api_key="test-key",
        model="claude-test"
    )

    result = provider.suggest("Python")

    assert result == expected


def test_anthropic_provider_empty_skill():
    provider = AnthropicProvider(
        api_key="test-key",
        model="claude-test"
    )

    with pytest.raises(ValueError):
        provider.suggest("")


def test_anthropic_provider_invalid_json(monkeypatch):
    mock_response = httpx.Response(
        200,
        request=httpx.Request("POST", "https://api.anthropic.com/v1/messages"),
        json={
            "content": [
                {
                    "type": "text",
                    "text": "not valid json"
                }
            ]
        }
    )

    monkeypatch.setattr(
        "app.services.llm.providers.anthropic.httpx.post",
        lambda *args, **kwargs: mock_response
    )

    provider = AnthropicProvider(
        api_key="test-key",
        model="claude-test"
    )

    with pytest.raises(ValueError):
        provider.suggest("Python")
