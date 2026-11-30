
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException

from app.api.routes.llm_config import (
    get_super_admin_llm_config,
    resolve_provider_credentials,
    LLMConfigRequest,
)


@patch("app.api.routes.llm_config.LLMConfigRepository")
@patch("app.api.routes.llm_config.OrganizationRepository")
def test_super_admin_config_rejects_inactive_organization(
    mock_org_repository,
    mock_llm_repository,
):
    mock_org_repository.return_value.is_active.return_value = False

    with pytest.raises(HTTPException) as exc:
        get_super_admin_llm_config(organization_id=10, admin={})

    assert exc.value.status_code == 404
    mock_llm_repository.return_value.get_by_organization.assert_not_called()


@patch("app.api.routes.llm_config.LLMConfigRepository")
@patch("app.api.routes.llm_config.OrganizationRepository")
def test_super_admin_config_returns_sanitized_configuration(
    mock_org_repository,
    mock_llm_repository,
):
    mock_org_repository.return_value.is_active.return_value = True

    mock_llm_repository.return_value.get_by_organization.return_value = {
        "provider": "openai",
        "model": "gpt-4.1-mini",
        "api_key_encrypted": "secret-encrypted-value",
        "base_url": None,
        "verification_status": "verified",
        "is_enabled": True,
        "verified_at": None,
        "updated_at": None,
    }

    result = get_super_admin_llm_config(organization_id=10, admin={})

    assert result["configured"] is True
    assert result["config"]["provider"] == "openai"
    assert result["config"]["has_api_key"] is True
    assert "api_key_encrypted" not in result["config"]
    assert "secret-encrypted-value" not in str(result)


@patch("app.api.routes.llm_config.encrypt_api_key")
def test_ollama_ignores_supplied_api_key(mock_encrypt):
    payload = LLMConfigRequest(
        provider="ollama",
        model="llama3",
        api_key="unnecessary-secret",
    )

    api_key, encrypted_key = resolve_provider_credentials(
        payload,
        previous=None,
    )

    assert api_key is None
    assert encrypted_key is None
    mock_encrypt.assert_not_called()


@patch("app.api.routes.llm_config.decrypt_api_key")
def test_credentials_are_not_reused_when_provider_changes(mock_decrypt):
    payload = LLMConfigRequest(
        provider="openai",
        model="gpt-4.1-mini",
    )

    previous = {
        "provider": "groq",
        "api_key_encrypted": "old-encrypted-key",
    }

    api_key, encrypted_key = resolve_provider_credentials(
        payload,
        previous,
    )

    assert api_key is None
    assert encrypted_key is None
    mock_decrypt.assert_not_called()


@patch("app.api.routes.llm_config.decrypt_api_key")
def test_custom_key_is_not_reused_when_endpoint_changes(mock_decrypt):
    payload = LLMConfigRequest(
        provider="custom",
        model="custom-model",
        base_url="https://new.example.com/v1",
    )

    previous = {
        "provider": "custom",
        "api_key_encrypted": "old-encrypted-key",
        "base_url": "https://old.example.com/v1",
    }

    api_key, encrypted_key = resolve_provider_credentials(
        payload,
        previous,
    )

    assert api_key is None
    assert encrypted_key is None
    mock_decrypt.assert_not_called()
