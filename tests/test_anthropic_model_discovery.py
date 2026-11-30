
from unittest.mock import MagicMock, patch

from app.services.llm.providers.anthropic import AnthropicProvider


@patch("app.services.llm.providers.anthropic.httpx.get")
def test_list_models_returns_provider_models(mock_get):
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "data": [
            {
                "id": "claude-model-a",
                "display_name": "Claude Model A",
            },
            {
                "id": "claude-model-b",
                "display_name": "Claude Model B",
            },
        ]
    }
    mock_get.return_value = mock_response

    provider = AnthropicProvider(
        api_key="test-key",
        model="claude-model-a",
    )

    models = provider.list_models()

    assert len(models) == 2
    assert models[0]["id"] == "claude-model-a"
    assert models[0]["name"] == "Claude Model A"
    assert models[0]["provider"] == "anthropic"


@patch("app.services.llm.providers.anthropic.httpx.get")
def test_list_models_handles_api_failure(mock_get):
    import httpx

    mock_get.side_effect = httpx.ConnectError("Connection failed")

    provider = AnthropicProvider(
        api_key="test-key",
        model="claude-model-a",
    )

    try:
        provider.list_models()
        assert False, "Expected RuntimeError"
    except RuntimeError as exc:
        assert "Unable to connect" in str(exc)
