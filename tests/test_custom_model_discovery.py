
import httpx

from app.services.llm.providers.custom import CustomProvider


def test_list_models_success(monkeypatch):
    provider = CustomProvider(
        api_key="test-key",
        model="test-model",
        base_url="https://example.com/v1",
    )

    def mock_get(url, headers, timeout, follow_redirects):
        assert follow_redirects is False
        assert url == "https://example.com/v1/models"
        assert headers["Authorization"] == "Bearer test-key"

        return httpx.Response(
            200,
            json={
                "data": [
                    {"id": "model-a"},
                    {"id": "model-b", "name": "Model B"},
                ]
            },
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", mock_get)

    assert provider.list_models() == [
        {"id": "model-a", "name": "model-a", "provider": "custom"},
        {"id": "model-b", "name": "Model B", "provider": "custom"},
    ]


def test_list_models_without_api_key(monkeypatch):
    provider = CustomProvider(
        api_key=None,
        model="test-model",
        base_url="https://example.com/v1",
    )

    def mock_get(url, headers, timeout, follow_redirects):
        assert follow_redirects is False
        assert "Authorization" not in headers

        return httpx.Response(
            200,
            json={"data": []},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr(httpx, "get", mock_get)

    assert provider.list_models() == []
