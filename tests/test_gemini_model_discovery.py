
from unittest.mock import MagicMock, patch

from app.services.llm.providers.gemini import GeminiProvider


@patch("app.services.llm.providers.gemini.httpx.get")
def test_list_models_returns_supported_models(mock_get):
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "models": [
            {
                "name": "models/gemini-2.5-flash",
                "displayName": "Gemini 2.5 Flash",
                "supportedGenerationMethods": ["generateContent"],
            },
            {
                "name": "models/gemini-embedding",
                "displayName": "Gemini Embedding",
                "supportedGenerationMethods": ["embedContent"],
            },
        ]
    }
    mock_get.return_value = mock_response

    provider = GeminiProvider(api_key="test-key")
    models = provider.list_models()

    assert len(models) == 1
    assert models[0]["id"] == "gemini-2.5-flash"
    assert models[0]["name"] == "Gemini 2.5 Flash"
    assert models[0]["provider"] == "gemini"


@patch("app.services.llm.providers.gemini.httpx.get")
def test_list_models_handles_api_failure(mock_get):
    import httpx

    mock_get.side_effect = httpx.ConnectError("Connection failed")

    provider = GeminiProvider(api_key="test-key")

    try:
        provider.list_models()
        assert False, "Expected RuntimeError"
    except RuntimeError as exc:
        assert "Unable to connect" in str(exc)
