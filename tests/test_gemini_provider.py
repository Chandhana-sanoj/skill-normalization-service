
import json
import pytest
from unittest.mock import Mock

from app.services.llm.providers.gemini import GeminiProvider


def test_gemini_provider_initialization():
    provider = GeminiProvider(
        api_key="test-key",
        model="gemini-2.5-flash",
    )

    assert provider.api_key == "test-key"
    assert provider.model == "gemini-2.5-flash"


def test_gemini_missing_api_key():
    with pytest.raises(ValueError, match="API key is missing"):
        GeminiProvider(api_key="")


def test_gemini_suggest_success(monkeypatch):
    mock_response = Mock()
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps({
                                "name": "Python",
                                "description": "Python programming language",
                                "category": "Technology & Data",
                                "aliases": ["Python", "Py"],
                            })
                        }
                    ]
                }
            }
        ]
    }
    mock_response.raise_for_status.return_value = None

    def mock_post(url, **kwargs):
        assert url.endswith("/gemini-2.5-flash:generateContent")
        assert kwargs["headers"]["x-goog-api-key"] == "test-key"
        assert kwargs["json"]["generationConfig"]["temperature"] == 0
        assert kwargs["json"]["generationConfig"]["responseMimeType"] == "application/json"
        return mock_response

    monkeypatch.setattr(
        "app.services.llm.providers.gemini.httpx.post",
        mock_post,
    )

    provider = GeminiProvider(api_key="test-key")
    result = provider.suggest("Py")

    assert result["name"] == "Python"
    assert result["category"] == "Technology & Data"
    assert result["aliases"] == ["Python", "Py"]


def test_gemini_invalid_category(monkeypatch):
    mock_response = Mock()
    mock_response.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {
                            "text": json.dumps({
                                "name": "Python",
                                "description": "Programming language",
                                "category": "Invalid Category",
                                "aliases": ["Python"],
                            })
                        }
                    ]
                }
            }
        ]
    }
    mock_response.raise_for_status.return_value = None

    monkeypatch.setattr(
        "app.services.llm.providers.gemini.httpx.post",
        lambda *args, **kwargs: mock_response,
    )

    provider = GeminiProvider(api_key="test-key")

    with pytest.raises(ValueError, match="Invalid skill category"):
        provider.suggest("Python")


def test_gemini_empty_skill():
    provider = GeminiProvider(api_key="test-key")

    with pytest.raises(ValueError, match="cannot be empty"):
        provider.suggest("   ")
