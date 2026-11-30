
from unittest.mock import MagicMock, patch

import pytest

from app.services.llm.runtime import OrganizationLLMService


@patch("app.services.llm.runtime.get_llm_provider")
@patch("app.services.llm.runtime.decrypt_api_key")
@patch("app.services.llm.runtime.LLMConfigRepository")
def test_get_provider_returns_configured_provider(
    mock_repository,
    mock_decrypt,
    mock_factory,
):
    config = {
        "provider": "openai",
        "model": "gpt-4.1-mini",
        "api_key_encrypted": "encrypted-key",
        "base_url": None,
        "is_enabled": True,
        "verification_status": "verified",
    }

    mock_repository.return_value.get_by_organization.return_value = config
    mock_decrypt.return_value = "actual-api-key"

    expected_provider = MagicMock()
    mock_factory.return_value = expected_provider

    service = OrganizationLLMService()
    result = service.get_provider(10)

    assert result is expected_provider

    mock_factory.assert_called_once_with(
        provider="openai",
        api_key="actual-api-key",
        model="gpt-4.1-mini",
        base_url=None,
    )


@patch("app.services.llm.runtime.get_llm_provider")
@patch("app.services.llm.runtime.LLMConfigRepository")
def test_get_provider_uses_default_groq_without_configuration(
    mock_repository,
    mock_factory,
):
    mock_repository.return_value.get_by_organization.return_value = None

    expected_provider = MagicMock()
    mock_factory.return_value = expected_provider

    service = OrganizationLLMService()
    result = service.get_provider(10)

    assert result is expected_provider

    mock_factory.assert_called_once_with(provider="groq")


@patch("app.services.llm.runtime.get_llm_provider")
@patch("app.services.llm.runtime.LLMConfigRepository")
def test_get_provider_returns_none_when_disabled(
    mock_repository,
    mock_factory,
):
    mock_repository.return_value.get_by_organization.return_value = {
        "is_enabled": False,
        "verification_status": "verified",
    }

    service = OrganizationLLMService()

    assert service.get_provider(10) is None
    mock_factory.assert_not_called()


@patch("app.services.llm.runtime.get_llm_provider")
@patch("app.services.llm.runtime.LLMConfigRepository")
def test_get_provider_returns_none_when_not_verified(
    mock_repository,
    mock_factory,
):
    mock_repository.return_value.get_by_organization.return_value = {
        "is_enabled": True,
        "verification_status": "invalid",
    }

    service = OrganizationLLMService()

    assert service.get_provider(10) is None
    mock_factory.assert_not_called()


@patch("app.services.llm.runtime.get_llm_provider")
@patch("app.services.llm.runtime.decrypt_api_key")
@patch("app.services.llm.runtime.LLMConfigRepository")
def test_configured_provider_failure_does_not_fall_back_to_groq(
    mock_repository,
    mock_decrypt,
    mock_factory,
):
    config = {
        "provider": "openai",
        "model": "gpt-4.1-mini",
        "api_key_encrypted": "encrypted-key",
        "base_url": None,
        "is_enabled": True,
        "verification_status": "verified",
    }

    mock_repository.return_value.get_by_organization.return_value = config
    mock_decrypt.return_value = "actual-api-key"
    mock_factory.side_effect = RuntimeError("OpenAI initialization failed")

    service = OrganizationLLMService()

    with pytest.raises(RuntimeError, match="OpenAI initialization failed"):
        service.get_provider(10)

    mock_factory.assert_called_once_with(
        provider="openai",
        api_key="actual-api-key",
        model="gpt-4.1-mini",
        base_url=None,
    )
