
import httpx
import pytest

from app.services.llm.providers.groq import GroqProvider


@pytest.fixture
def provider():
    return GroqProvider(
        api_key="secret-test-key",
        model="openai/gpt-oss-120b",
    )


def test_suggest_does_not_expose_error_response_body(
    monkeypatch, provider
):
    def mock_post(*args, **kwargs):
        request = httpx.Request("POST", "https://api.groq.com")
        response = httpx.Response(
            401,
            text="secret-test-key leaked in provider response",
            request=request,
        )
        raise httpx.HTTPStatusError(
            "Unauthorized",
            request=request,
            response=response,
        )

    monkeypatch.setattr(httpx, "post", mock_post)

    with pytest.raises(RuntimeError) as exc_info:
        provider.suggest("Python")

    error = str(exc_info.value)

    assert "secret-test-key" not in error
    assert "leaked in provider response" not in error
    assert exc_info.value.__cause__ is None


def test_suggest_does_not_expose_connection_error(
    monkeypatch, provider
):
    def mock_post(*args, **kwargs):
        raise httpx.ConnectError(
            "Connection failed with secret-test-key"
        )

    monkeypatch.setattr(httpx, "post", mock_post)

    with pytest.raises(RuntimeError) as exc_info:
        provider.suggest("Python")

    assert "secret-test-key" not in str(exc_info.value)
    assert exc_info.value.__cause__ is None


def test_list_models_does_not_expose_error_response_body(
    monkeypatch, provider
):
    def mock_get(*args, **kwargs):
        request = httpx.Request("GET", "https://api.groq.com")
        response = httpx.Response(
            401,
            text="secret-test-key leaked in provider response",
            request=request,
        )
        raise httpx.HTTPStatusError(
            "Unauthorized",
            request=request,
            response=response,
        )

    monkeypatch.setattr(httpx, "get", mock_get)

    with pytest.raises(RuntimeError) as exc_info:
        provider.list_models()

    error = str(exc_info.value)

    assert "secret-test-key" not in error
    assert "leaked in provider response" not in error
    assert exc_info.value.__cause__ is None
