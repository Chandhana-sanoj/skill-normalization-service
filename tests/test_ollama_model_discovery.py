
from unittest.mock import MagicMock, patch

from app.services.llm.providers.ollama import OllamaProvider


@patch("app.services.llm.providers.ollama.httpx.get")
def test_list_models_returns_installed_models(mock_get):
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "models": [
            {
                "name": "llama3.2:latest",
                "size": 2000000,
                "modified_at": "2026-11-24T10:00:00Z",
            },
            {
                "name": "mistral:latest",
                "size": 3000000,
                "modified_at": "2026-11-23T10:00:00Z",
            },
        ]
    }
    mock_get.return_value = mock_response

    provider = OllamaProvider(
        model="llama3.2:latest",
        base_url="http://localhost:11434",
    )

    models = provider.list_models()

    assert len(models) == 2
    assert models[0]["id"] == "llama3.2:latest"
    assert models[0]["provider"] == "ollama"


@patch("app.services.llm.providers.ollama.httpx.get")
def test_list_models_handles_connection_failure(mock_get):
    import httpx

    mock_get.side_effect = httpx.ConnectError("Connection failed")

    provider = OllamaProvider(
        model="llama3.2:latest",
        base_url="http://localhost:11434",
    )

    try:
        provider.list_models()
        assert False, "Expected RuntimeError"
    except RuntimeError as exc:
        assert "Unable to connect" in str(exc)
