
import json
import pytest

from unittest.mock import Mock
from app.services.llm.providers.openai import OpenAIProvider


def test_openai_provider_initialization():
    provider = OpenAIProvider(
        api_key="test-key",
        model="gpt-4.1-mini",
    )

    assert provider.api_key == "test-key"
    assert provider.model == "gpt-4.1-mini"


def test_openai_missing_api_key():
    with pytest.raises(ValueError, match="API key is missing"):
        OpenAIProvider(api_key="")


def test_openai_suggest_success(monkeypatch):
    mock_response = Mock()

    mock_response.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": json.dumps({
                        "name": "Python",
                        "description": "Python programming language",
                        "category": "Technology & Data",
                        "aliases": ["Python", "Py"],
                    })
                }
            }
        ]
    }

    mock_response.raise_for_status.return_value = None

    def mock_post(url, **kwargs):
        assert url == "https://api.openai.com/v1/chat/completions"
        assert kwargs["headers"]["Authorization"] == "Bearer test-key"
        assert kwargs["json"]["model"] == "gpt-4.1-mini"
        assert kwargs["json"]["temperature"] == 0
        assert kwargs["json"]["response_format"] == {"type": "json_object"}

        return mock_response

    monkeypatch.setattr(
        "app.services.llm.providers.openai.httpx.post",
        mock_post,
    )

    provider = OpenAIProvider(
        api_key="test-key",
        model="gpt-4.1-mini",
    )

    result = provider.suggest("Py")

    assert result["name"] == "Python"
    assert result["category"] == "Technology & Data"
    assert result["aliases"] == ["Python", "Py"]


def test_openai_invalid_category(monkeypatch):
    mock_response = Mock()

    mock_response.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": json.dumps({
                        "name": "Python",
                        "description": "Programming language",
                        "category": "Invalid Category",
                        "aliases": ["Python"],
                    })
                }
            }
        ]
    }

    mock_response.raise_for_status.return_value = None

    monkeypatch.setattr(
        "app.services.llm.providers.openai.httpx.post",
        lambda *args, **kwargs: mock_response,
    )

    provider = OpenAIProvider(api_key="test-key")

    with pytest.raises(ValueError, match="Invalid skill category"):
        provider.suggest("Python")


def test_openai_empty_skill():
    provider = OpenAIProvider(api_key="test-key")

    with pytest.raises(ValueError, match="cannot be empty"):
        provider.suggest("   ")
