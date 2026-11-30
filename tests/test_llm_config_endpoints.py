"""
Tests for LLM Configuration API endpoints.

Covers:
- System default endpoint
- Model discovery (all 6 providers, missing/invalid credentials, Ollama,
  custom security, error sanitization, key secrecy)
- Reset to default (org admin, super admin, already-default, transactional)
- History recording change_type='reset_to_default'
- Runtime fallback after reset
"""

from unittest.mock import MagicMock, patch, call

import pytest


# ─────────────────────────────────────────────────────────────────────────────
# Helpers
# ─────────────────────────────────────────────────────────────────────────────

ORG_ADMIN_USER = {
    "user_id": 1,
    "organization_id": 42,
    "role": "org_admin",
}

SA_ADMIN = {
    "admin_id": 99,
}

SAMPLE_CONFIG = {
    "id": 1,
    "organization_id": 42,
    "provider": "openai",
    "model": "gpt-4.1-mini",
    "api_key_encrypted": "enc-key",
    "base_url": None,
    "verification_status": "verified",
    "is_enabled": True,
    "verified_at": None,
    "created_at": None,
    "updated_at": None,
}


# ─────────────────────────────────────────────────────────────────────────────
# System default
# ─────────────────────────────────────────────────────────────────────────────

class TestSystemDefault:

    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    @patch("app.api.routes.llm_config.get_current_user", return_value=ORG_ADMIN_USER)
    def test_org_admin_system_default_returns_groq(self, _mock_user):
        from app.api.routes.llm_config import get_system_default
        result = get_system_default(current_user=ORG_ADMIN_USER)
        assert result["provider"] == "groq"
        assert result["model"] == "openai/gpt-oss-120b"
        assert "api_key" not in result

    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    @patch("app.api.routes.llm_config.get_current_super_admin", return_value=SA_ADMIN)
    def test_sa_system_default_returns_groq(self, _mock_sa):
        from app.api.routes.llm_config import get_system_default_sa
        result = get_system_default_sa(admin=SA_ADMIN)
        assert result["provider"] == "groq"
        assert result["model"] == "openai/gpt-oss-120b"
        assert "api_key" not in result

    @patch("app.api.routes.llm_config.get_current_user", return_value=ORG_ADMIN_USER)
    def test_org_admin_only_role_check(self, _):
        from app.api.routes.llm_config import get_system_default
        from fastapi import HTTPException
        with pytest.raises(HTTPException) as exc_info:
            get_system_default(current_user={"role": "member", "organization_id": 1})
        assert exc_info.value.status_code == 403


# ─────────────────────────────────────────────────────────────────────────────
# Model discovery – _discover_models helper
# ─────────────────────────────────────────────────────────────────────────────

class TestDiscoverModels:

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_groq_uses_system_key_when_no_key_supplied(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        import app.api.routes.llm_config as mod
        mod.GROQ_API_KEY = "system-groq-key"

        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [{"id": "llama3", "name": "llama3", "provider": "groq"}]
        mock_factory.return_value = mock_provider

        models = _discover_models("groq", api_key=None, base_url=None, org_config=None)

        mock_factory.assert_called_once_with(
            provider="groq", api_key="system-groq-key", model=None, base_url=None
        )
        assert models[0]["id"] == "llama3"
        # Key must not appear in result
        assert "api_key" not in models[0]

    @patch("app.api.routes.llm_config.decrypt_api_key", return_value="org-groq-key")
    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_groq_prefers_org_key_over_system_key(self, mock_factory, mock_decrypt):
        from app.api.routes.llm_config import _discover_models
        import app.api.routes.llm_config as mod
        mod.GROQ_API_KEY = "system-groq-key"

        org_config = {"provider": "groq", "api_key_encrypted": "encrypted-org-key"}
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = []
        mock_factory.return_value = mock_provider

        _discover_models("groq", api_key=None, base_url=None, org_config=org_config)

        mock_factory.assert_called_once_with(
            provider="groq", api_key="org-groq-key", model=None, base_url=None
        )
        mock_decrypt.assert_called_once_with("encrypted-org-key")

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_openai_uses_supplied_key(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [{"id": "gpt-4", "name": "gpt-4", "provider": "openai"}]
        mock_factory.return_value = mock_provider

        models = _discover_models("openai", api_key="sk-openai", base_url=None, org_config=None)

        mock_factory.assert_called_once_with(
            provider="openai", api_key="sk-openai", model=None, base_url=None
        )
        assert len(models) == 1

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_gemini_uses_supplied_key(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [{"id": "gemini-flash", "name": "Gemini Flash", "provider": "gemini"}]
        mock_factory.return_value = mock_provider

        models = _discover_models("gemini", api_key="gm-key", base_url=None, org_config=None)

        mock_factory.assert_called_once_with(
            provider="gemini", api_key="gm-key", model=None, base_url=None
        )
        assert models[0]["provider"] == "gemini"

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_anthropic_uses_supplied_key(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [{"id": "claude-3", "name": "Claude 3", "provider": "anthropic"}]
        mock_factory.return_value = mock_provider

        models = _discover_models("anthropic", api_key="ant-key", base_url=None, org_config=None)
        assert models[0]["provider"] == "anthropic"

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_ollama_uses_base_url(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [{"id": "llama3:8b", "name": "llama3:8b", "provider": "ollama"}]
        mock_factory.return_value = mock_provider

        models = _discover_models("ollama", api_key=None, base_url="http://localhost:11434", org_config=None)
        mock_factory.assert_called_once_with(
            provider="ollama", api_key=None, model=None, base_url="http://localhost:11434"
        )
        assert models[0]["provider"] == "ollama"

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_custom_uses_supplied_base_url_and_optional_key(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [{"id": "custom-model", "name": "custom-model", "provider": "custom"}]
        mock_factory.return_value = mock_provider

        models = _discover_models("custom", api_key="c-key", base_url="https://my-llm.example.com/v1", org_config=None)
        mock_factory.assert_called_once_with(
            provider="custom", api_key="c-key", model=None, base_url="https://my-llm.example.com/v1"
        )
        assert models[0]["provider"] == "custom"

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_invalid_provider_raises_400(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        from fastapi import HTTPException
        mock_factory.side_effect = ValueError("Unsupported LLM provider: invalid")

        with pytest.raises(HTTPException) as exc_info:
            _discover_models("invalid", api_key=None, base_url=None, org_config=None)
        assert exc_info.value.status_code == 400

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_provider_runtime_error_raises_502(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        from fastapi import HTTPException
        mock_factory.return_value.list_models.side_effect = RuntimeError("Connection refused")
        with pytest.raises(HTTPException) as exc_info:
            _discover_models("groq", api_key="key", base_url=None, org_config=None)
        assert exc_info.value.status_code == 502
        # Error detail must not contain the api_key
        assert "key" not in str(exc_info.value.detail)

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_api_key_not_in_model_list_response(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [{"id": "m1", "name": "m1", "provider": "openai"}]
        mock_factory.return_value = mock_provider

        models = _discover_models("openai", api_key="secret-key", base_url=None, org_config=None)
        for m in models:
            assert "api_key" not in m
            assert "secret" not in str(m)

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_missing_credentials_for_keyed_provider_raises_400(self, mock_factory):
        """OpenAI without a key and without a saved org config should raise 400."""
        from app.api.routes.llm_config import _discover_models
        from fastapi import HTTPException
        mock_factory.side_effect = ValueError("OpenAI API key is missing.")
        with pytest.raises(HTTPException) as exc_info:
            _discover_models("openai", api_key=None, base_url=None, org_config=None)
        assert exc_info.value.status_code == 400


# ─────────────────────────────────────────────────────────────────────────────
# Reset to default – Org Admin
# ─────────────────────────────────────────────────────────────────────────────

class TestOrgAdminReset:

    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_reset_deletes_config_and_records_history(self, mock_repo_cls):
        from app.api.routes.llm_config import reset_org_llm_config

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = SAMPLE_CONFIG
        mock_repo.delete_with_history.return_value = True

        result = reset_org_llm_config(current_user=ORG_ADMIN_USER)

        mock_repo.delete_with_history.assert_called_once()
        call_kwargs = mock_repo.delete_with_history.call_args.kwargs
        assert call_kwargs["organization_id"] == 42
        assert call_kwargs["changed_by_role"] == "org_admin"
        assert call_kwargs["changed_by_user_id"] == 1
        assert call_kwargs["previous_config"]["provider"] == "openai"
        assert result["system_default"]["provider"] == "groq"

    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_reset_already_default_returns_safe_response(self, mock_repo_cls):
        from app.api.routes.llm_config import reset_org_llm_config

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None  # no custom config

        result = reset_org_llm_config(current_user=ORG_ADMIN_USER)

        mock_repo.delete_with_history.assert_not_called()
        assert "already using the system default" in result["message"]

    def test_reset_requires_org_admin_role(self):
        from app.api.routes.llm_config import reset_org_llm_config
        from fastapi import HTTPException

        with pytest.raises(HTTPException) as exc_info:
            reset_org_llm_config(current_user={"role": "member", "organization_id": 1, "user_id": 2})
        assert exc_info.value.status_code == 403

    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_reset_does_not_expose_api_key(self, mock_repo_cls):
        from app.api.routes.llm_config import reset_org_llm_config

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = SAMPLE_CONFIG
        mock_repo.delete_with_history.return_value = True

        result = reset_org_llm_config(current_user=ORG_ADMIN_USER)

        assert "api_key" not in str(result)
        assert "enc-key" not in str(result)


# ─────────────────────────────────────────────────────────────────────────────
# Reset to default – Super Admin
# ─────────────────────────────────────────────────────────────────────────────

class TestSuperAdminReset:

    @patch("app.api.routes.llm_config.OrganizationRepository")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_sa_reset_active_org(self, mock_repo_cls, mock_org_cls):
        from app.api.routes.llm_config import reset_super_admin_llm_config

        mock_org = MagicMock()
        mock_org_cls.return_value = mock_org
        mock_org.is_active.return_value = True

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = SAMPLE_CONFIG
        mock_repo.delete_with_history.return_value = True

        result = reset_super_admin_llm_config(organization_id=42, admin=SA_ADMIN)

        mock_repo.delete_with_history.assert_called_once()
        call_kwargs = mock_repo.delete_with_history.call_args.kwargs
        assert call_kwargs["changed_by_role"] == "super_admin"
        assert call_kwargs["changed_by_user_id"] == 99
        assert result["system_default"]["provider"] == "groq"

    @patch("app.api.routes.llm_config.OrganizationRepository")
    def test_sa_reset_inactive_org_raises_404(self, mock_org_cls):
        from app.api.routes.llm_config import reset_super_admin_llm_config
        from fastapi import HTTPException

        mock_org = MagicMock()
        mock_org_cls.return_value = mock_org
        mock_org.is_active.return_value = False

        with pytest.raises(HTTPException) as exc_info:
            reset_super_admin_llm_config(organization_id=99, admin=SA_ADMIN)
        assert exc_info.value.status_code == 404

    @patch("app.api.routes.llm_config.OrganizationRepository")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_sa_reset_already_default(self, mock_repo_cls, mock_org_cls):
        from app.api.routes.llm_config import reset_super_admin_llm_config

        mock_org = MagicMock()
        mock_org_cls.return_value = mock_org
        mock_org.is_active.return_value = True

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None

        result = reset_super_admin_llm_config(organization_id=42, admin=SA_ADMIN)
        mock_repo.delete_with_history.assert_not_called()
        assert "already using" in result["message"]


# ─────────────────────────────────────────────────────────────────────────────
# History records reset_to_default change_type
# ─────────────────────────────────────────────────────────────────────────────

class TestHistoryChangeType:

    def test_delete_with_history_uses_reset_to_default_change_type(self):
        """LLMConfigRepository.delete_with_history records change_type='reset_to_default'."""
        from app.repositories.llm_config_repository import LLMConfigRepository

        repo = LLMConfigRepository()

        with patch("app.repositories.llm_config_repository.psycopg.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_connect.return_value.__enter__.return_value = mock_conn
            mock_cur = MagicMock()
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur
            # Simulate a row being deleted
            mock_cur.fetchone.return_value = ("openai", "gpt-4.1-mini")

            repo.delete_with_history(
                organization_id=42,
                changed_by_user_id=1,
                changed_by_role="org_admin",
                previous_config={"provider": "openai", "model": "gpt-4.1-mini"},
            )

            # The DELETE and INSERT should both be called
            assert mock_cur.execute.call_count == 2
            # Second call is the INSERT into llm_config_history
            history_args = mock_cur.execute.call_args_list[1][0][1]
            # change_type is the 6th positional param (index 5): org_id, user_id, role, prev, new, change_type, ...
            assert "reset_to_default" in history_args

    def test_delete_with_history_no_delete_if_no_config(self):
        """delete_with_history does not insert history if no row was deleted."""
        from app.repositories.llm_config_repository import LLMConfigRepository

        repo = LLMConfigRepository()

        with patch("app.repositories.llm_config_repository.psycopg.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_connect.return_value.__enter__.return_value = mock_conn
            mock_cur = MagicMock()
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur
            mock_cur.fetchone.return_value = None  # No row deleted

            result = repo.delete_with_history(
                organization_id=42,
                changed_by_user_id=1,
                changed_by_role="org_admin",
                previous_config=None,
            )

            assert result is False
            # Only the DELETE was executed, not the INSERT
            assert mock_cur.execute.call_count == 1


# ─────────────────────────────────────────────────────────────────────────────
# Runtime fallback after reset
# ─────────────────────────────────────────────────────────────────────────────

class TestRuntimeFallbackAfterReset:

    @patch("app.services.llm.runtime.get_llm_provider")
    @patch("app.services.llm.runtime.LLMConfigRepository")
    def test_runtime_uses_default_groq_after_reset(self, mock_repo_cls, mock_factory):
        """After deletion, get_by_organization returns None → runtime uses Groq default."""
        from app.services.llm.runtime import OrganizationLLMService

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None  # config deleted

        mock_provider = MagicMock()
        mock_factory.return_value = mock_provider

        service = OrganizationLLMService()
        result = service.get_provider(42)

        assert result is mock_provider
        mock_factory.assert_called_once_with(provider="groq")


# ─────────────────────────────────────────────────────────────────────────────
# GET config: system_default field included
# ─────────────────────────────────────────────────────────────────────────────

class TestGetConfigIncludesSystemDefault:

    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_get_config_no_custom_includes_system_default(self, mock_repo_cls):
        from app.api.routes.llm_config import get_org_llm_config

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None

        result = get_org_llm_config(current_user=ORG_ADMIN_USER)

        assert result["configured"] is False
        assert result["config"] is None
        assert result["system_default"]["provider"] == "groq"
        assert result["system_default"]["model"] == "openai/gpt-oss-120b"
        assert "api_key" not in result["system_default"]

    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_get_config_with_custom_includes_system_default(self, mock_repo_cls):
        from app.api.routes.llm_config import get_org_llm_config

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = SAMPLE_CONFIG

        result = get_org_llm_config(current_user=ORG_ADMIN_USER)

        assert result["configured"] is True
        assert result["system_default"]["provider"] == "groq"
        assert "api_key" not in result
        assert "api_key_encrypted" not in result
