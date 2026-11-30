
from unittest.mock import MagicMock, patch

from app.services.llm.providers.groq import GroqProvider


@patch("app.services.llm.providers.groq.httpx.get")
def test_list_models_returns_provider_models(mock_get):
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "data": [
            {"id": "model-a"},
            {"id": "model-b"},
        ]
    }
    mock_get.return_value = mock_response

    provider = GroqProvider(api_key="test-key")
    models = provider.list_models()

    assert len(models) == 2
    assert models[0]["id"] == "model-a"
    assert models[0]["provider"] == "groq"

    mock_get.assert_called_once()


@patch("app.services.llm.providers.groq.httpx.get")
def test_list_models_handles_api_failure(mock_get):
    import httpx

    mock_get.side_effect = httpx.ConnectError("Connection failed")

    provider = GroqProvider(api_key="test-key")

    try:
        provider.list_models()
        assert False, "Expected RuntimeError"
    except RuntimeError as exc:
        assert "Unable to connect" in str(exc)
