
import httpx
from unittest.mock import patch

from app.services.llm.providers.custom import CustomProvider

_URL_SECURITY_PATH = "app.services.llm.providers.custom.validate_provider_url"
_HTTPX_PATH = "app.services.llm.providers.custom.httpx.get"
_BASE_URL = "https://example.com/v1"


def test_list_models_success():
    with patch(_URL_SECURITY_PATH, return_value=_BASE_URL):
        provider = CustomProvider(
            api_key="test-key",
            model="test-model",
            base_url=_BASE_URL,
        )

    captured = {}

    def mock_get(url, headers, timeout, follow_redirects):
        captured["url"] = url
        captured["headers"] = headers
        assert follow_redirects is False
        assert url == f"{_BASE_URL}/models"
        assert headers["Authorization"] == "Bearer test-key"

        resp = httpx.Response(
            200,
            json={
                "data": [
                    {"id": "model-a", "object": "model"},
                    {"id": "model-b", "name": "Model B", "object": "model"},
                ]
            },
            request=httpx.Request("GET", url),
        )
        return resp

    with patch(_HTTPX_PATH, side_effect=mock_get):
        models = provider.list_models()

    # Both models have object=="model" → capability confirmed, included
    ids = [m["id"] for m in models]
    assert "model-a" in ids
    assert "model-b" in ids
    assert models[1]["name"] == "Model B"
    assert all(m["provider"] == "custom" for m in models)


def test_list_models_without_api_key():
    with patch(_URL_SECURITY_PATH, return_value=_BASE_URL):
        provider = CustomProvider(
            api_key=None,
            model="test-model",
            base_url=_BASE_URL,
        )

    def mock_get(url, headers, timeout, follow_redirects):
        assert follow_redirects is False
        assert "Authorization" not in headers

        return httpx.Response(
            200,
            json={"data": []},
            request=httpx.Request("GET", url),
        )

    with patch(_HTTPX_PATH, side_effect=mock_get):
        result = provider.list_models()

    assert result == []
