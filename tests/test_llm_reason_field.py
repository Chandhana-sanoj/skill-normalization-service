"""
Tests for the optional reason field on LLM configuration create/update actions.

Covers:
- Create with a reason (org admin and super admin).
- Update with a reason (org admin and super admin).
- Create / update without a reason (reason stored as None).
- Reset to default retains its automatic reason; does not expose the reason field.
- save_with_history persists the reason in llm_config_history.
- Reason field is bounded at 500 characters (Pydantic validation).
- Reason is stripped of leading/trailing whitespace before persistence.
- Blank-only reason is treated as None (not stored as empty string).
- API key is never included in the reason field.
"""

from unittest.mock import MagicMock, patch, call

import pytest
from pydantic import ValidationError


# ─────────────────────────────────────────────────────────────────────────────
# Shared fixtures
# ─────────────────────────────────────────────────────────────────────────────

ORG_ADMIN_USER = {
    "user_id": 1,
    "organization_id": 42,
    "role": "org_admin",
}

SA_ADMIN = {"admin_id": 99}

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

SAVED_ROW = {
    "id": 2,
    "organization_id": 42,
    "provider": "openai",
    "model": "gpt-4.1-mini",
    "base_url": None,
    "verification_status": "verified",
    "is_enabled": True,
    "verified_at": None,
    "updated_at": None,
}


def _make_save_mock(repo_mock, previous=None, saved=None):
    """Configure a repository mock for save_with_history calls."""
    repo_mock.get_by_organization.return_value = previous
    repo_mock.save_with_history.return_value = saved or SAVED_ROW


# ─────────────────────────────────────────────────────────────────────────────
# Pydantic: LLMConfigRequest reason field validation
# ─────────────────────────────────────────────────────────────────────────────

class TestLLMConfigRequestReasonField:

    def test_reason_is_optional(self):
        from app.api.routes.llm_config import LLMConfigRequest
        req = LLMConfigRequest(provider="groq", model="llama3")
        assert req.reason is None

    def test_reason_accepted_when_provided(self):
        from app.api.routes.llm_config import LLMConfigRequest
        req = LLMConfigRequest(provider="groq", model="llama3", reason="Testing a new model.")
        assert req.reason == "Testing a new model."

    def test_reason_max_500_chars_accepted(self):
        from app.api.routes.llm_config import LLMConfigRequest
        long_reason = "x" * 500
        req = LLMConfigRequest(provider="groq", model="llama3", reason=long_reason)
        assert len(req.reason) == 500

    def test_reason_over_500_chars_raises_validation_error(self):
        from app.api.routes.llm_config import LLMConfigRequest
        too_long = "x" * 501
        with pytest.raises(ValidationError):
            LLMConfigRequest(provider="groq", model="llama3", reason=too_long)

    def test_reason_none_explicit(self):
        from app.api.routes.llm_config import LLMConfigRequest
        req = LLMConfigRequest(provider="groq", model="llama3", reason=None)
        assert req.reason is None


# ─────────────────────────────────────────────────────────────────────────────
# Org Admin: save_org_llm_config passes reason
# ─────────────────────────────────────────────────────────────────────────────

class TestOrgAdminSaveWithReason:

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_create_with_reason_stored(self, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest

        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=None)

        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            api_key="sk-test",
            reason="Switching to OpenAI for better accuracy.",
        )

        save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        assert call_kwargs["reason"] == "Switching to OpenAI for better accuracy."
        assert call_kwargs["change_type"] == "create"

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.decrypt_api_key", return_value="sk-existing")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_update_with_reason_stored(self, mock_repo_cls, mock_decrypt, mock_verify):
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest

        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=SAMPLE_CONFIG)

        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            reason="Updating model to latest version.",
        )

        save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        assert call_kwargs["reason"] == "Updating model to latest version."
        assert call_kwargs["change_type"] == "update"

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_create_without_reason_stores_none(self, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest

        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=None)

        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            api_key="sk-test",
        )

        save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        assert call_kwargs["reason"] is None

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_blank_reason_stored_as_none(self, mock_repo_cls, mock_enc, mock_verify):
        """A whitespace-only reason must not be persisted."""
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest

        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=None)

        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            api_key="sk-test",
            reason="   ",
        )

        save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        assert call_kwargs["reason"] is None

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_reason_is_stripped_of_whitespace(self, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest

        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=None)

        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            api_key="sk-test",
            reason="  trimmed reason  ",
        )

        save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        assert call_kwargs["reason"] == "trimmed reason"


# ─────────────────────────────────────────────────────────────────────────────
# Super Admin: save_super_admin_llm_config passes reason
# ─────────────────────────────────────────────────────────────────────────────

class TestSuperAdminSaveWithReason:

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.OrganizationRepository")
    def test_sa_create_with_reason_stored(self, mock_org_cls, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_super_admin_llm_config, LLMConfigRequest

        mock_org_cls.return_value.is_active.return_value = True
        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=None)

        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            api_key="sk-test",
            reason="Org onboarding — initial LLM setup.",
        )

        save_super_admin_llm_config(organization_id=42, payload=payload, admin=SA_ADMIN)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        assert call_kwargs["reason"] == "Org onboarding — initial LLM setup."
        assert call_kwargs["changed_by_role"] == "super_admin"
        assert call_kwargs["changed_by_user_id"] == 99

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.decrypt_api_key", return_value="sk-existing")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.OrganizationRepository")
    def test_sa_update_with_reason_stored(self, mock_org_cls, mock_repo_cls, mock_decrypt, mock_verify):
        from app.api.routes.llm_config import save_super_admin_llm_config, LLMConfigRequest

        mock_org_cls.return_value.is_active.return_value = True
        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=SAMPLE_CONFIG)

        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            reason="Compliance review required model downgrade.",
        )

        save_super_admin_llm_config(organization_id=42, payload=payload, admin=SA_ADMIN)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        assert call_kwargs["reason"] == "Compliance review required model downgrade."
        assert call_kwargs["change_type"] == "update"

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.OrganizationRepository")
    def test_sa_create_without_reason_stores_none(self, mock_org_cls, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_super_admin_llm_config, LLMConfigRequest

        mock_org_cls.return_value.is_active.return_value = True
        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=None)

        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            api_key="sk-test",
        )

        save_super_admin_llm_config(organization_id=42, payload=payload, admin=SA_ADMIN)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        assert call_kwargs["reason"] is None


# ─────────────────────────────────────────────────────────────────────────────
# Reset: automatic reason is preserved; not user-supplied
# ─────────────────────────────────────────────────────────────────────────────

class TestResetPreservesAutomaticReason:

    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_org_admin_reset_uses_automatic_reason(self, mock_repo_cls):
        from app.api.routes.llm_config import reset_org_llm_config

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = SAMPLE_CONFIG
        mock_repo.delete_with_history.return_value = True

        reset_org_llm_config(current_user=ORG_ADMIN_USER)

        call_kwargs = mock_repo.delete_with_history.call_args.kwargs
        # The automatic reason must be set, not None
        assert call_kwargs["reason"] is not None
        assert isinstance(call_kwargs["reason"], str)
        assert len(call_kwargs["reason"]) > 0
        # The automatic reason should reference reset / system default
        assert any(word in call_kwargs["reason"].lower() for word in ("reset", "default", "system"))

    @patch("app.api.routes.llm_config.OrganizationRepository")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_sa_reset_uses_automatic_reason(self, mock_repo_cls, mock_org_cls):
        from app.api.routes.llm_config import reset_super_admin_llm_config

        mock_org_cls.return_value.is_active.return_value = True
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = SAMPLE_CONFIG
        mock_repo.delete_with_history.return_value = True

        reset_super_admin_llm_config(organization_id=42, admin=SA_ADMIN)

        call_kwargs = mock_repo.delete_with_history.call_args.kwargs
        assert call_kwargs["reason"] is not None
        assert isinstance(call_kwargs["reason"], str)
        assert any(word in call_kwargs["reason"].lower() for word in ("reset", "default", "system"))

    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.GROQ_DEFAULT_MODEL", "openai/gpt-oss-120b")
    def test_reset_does_not_call_save_with_history(self, mock_repo_cls):
        """Reset uses delete_with_history, never save_with_history."""
        from app.api.routes.llm_config import reset_org_llm_config

        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = SAMPLE_CONFIG
        mock_repo.delete_with_history.return_value = True

        reset_org_llm_config(current_user=ORG_ADMIN_USER)

        mock_repo.save_with_history.assert_not_called()
        mock_repo.delete_with_history.assert_called_once()


# ─────────────────────────────────────────────────────────────────────────────
# Repository: save_with_history persists reason
# ─────────────────────────────────────────────────────────────────────────────

class TestSaveWithHistoryReason:

    def _run_save_with_history(self, mock_cur, reason=None):
        from app.repositories.llm_config_repository import LLMConfigRepository
        from psycopg.types.json import Jsonb

        repo = LLMConfigRepository()

        with patch("app.repositories.llm_config_repository.psycopg.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_connect.return_value.__enter__.return_value = mock_conn
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur

            repo.save_with_history(
                organization_id=42,
                provider="openai",
                model="gpt-4.1-mini",
                api_key_encrypted="enc",
                base_url=None,
                verification_status="verified",
                is_enabled=True,
                changed_by_user_id=1,
                changed_by_role="org_admin",
                previous_config=None,
                new_config={"provider": "openai", "model": "gpt-4.1-mini"},
                change_type="create",
                reason=reason,
            )

        return mock_cur.execute.call_args_list

    def test_reason_included_in_history_insert(self):
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = (1, 42, "openai", "gpt-4.1-mini", None, "verified", True, None, None)

        calls = self._run_save_with_history(mock_cur, reason="Initial configuration.")

        assert mock_cur.execute.call_count == 2
        # Second call is INSERT INTO llm_config_history
        history_args = mock_cur.execute.call_args_list[1][0][1]
        assert "Initial configuration." in history_args

    def test_reason_none_persisted_as_none(self):
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = (1, 42, "openai", "gpt-4.1-mini", None, "verified", True, None, None)

        calls = self._run_save_with_history(mock_cur, reason=None)

        history_args = mock_cur.execute.call_args_list[1][0][1]
        # Last element of the history INSERT args is reason (8th param: org_id, user_id, role, prev, new, type, status, reason)
        assert history_args[-1] is None

    def test_history_insert_includes_reason_column(self):
        """Verify the INSERT query references the reason column."""
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = (1, 42, "openai", "gpt-4.1-mini", None, "verified", True, None, None)

        self._run_save_with_history(mock_cur, reason="audit trail test")

        # The INSERT SQL for history (second execute call) should contain 'reason'
        history_sql = mock_cur.execute.call_args_list[1][0][0]
        assert "reason" in history_sql.lower()

    def test_both_config_and_history_written_in_one_connection(self):
        """save_with_history must write config + history in a single DB connection."""
        mock_cur = MagicMock()
        mock_cur.fetchone.return_value = (1, 42, "openai", "gpt-4.1-mini", None, "verified", True, None, None)

        with patch("app.repositories.llm_config_repository.psycopg.connect") as mock_connect:
            mock_conn = MagicMock()
            mock_connect.return_value.__enter__.return_value = mock_conn
            mock_conn.cursor.return_value.__enter__.return_value = mock_cur

            from app.repositories.llm_config_repository import LLMConfigRepository
            LLMConfigRepository().save_with_history(
                organization_id=42,
                provider="openai",
                model="gpt-4.1-mini",
                api_key_encrypted="enc",
                base_url=None,
                verification_status="verified",
                is_enabled=True,
                changed_by_user_id=1,
                changed_by_role="org_admin",
                previous_config=None,
                new_config={"provider": "openai", "model": "gpt-4.1-mini"},
                change_type="create",
                reason="same connection test",
            )

        # Both UPSERTs execute inside the same `connect()` context
        mock_connect.assert_called_once()
        assert mock_cur.execute.call_count == 2


# ─────────────────────────────────────────────────────────────────────────────
# Security: reason must not contain API key material
# ─────────────────────────────────────────────────────────────────────────────

class TestReasonSecurityBoundary:

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_api_key_not_echoed_in_stored_reason(self, mock_repo_cls, mock_enc, mock_verify):
        """The route must not reflect the API key back through the reason field."""
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest

        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=None)

        # Admin provides a reason that coincidentally contains the word "key" but not the actual secret
        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            api_key="sk-supersecret-9999",
            reason="Rotating API key per security policy.",
        )

        save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        # The reason stored is what the admin typed — it must not contain the actual secret
        assert "sk-supersecret-9999" not in (call_kwargs["reason"] or "")

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_encrypted_key_not_in_save_kwargs_reason(self, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest

        mock_verify.return_value = {"status": "verified", "model": "gpt-4.1-mini"}
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        _make_save_mock(mock_repo, previous=None)

        payload = LLMConfigRequest(
            provider="openai",
            model="gpt-4.1-mini",
            api_key="sk-test",
            reason="Routine rotation.",
        )

        save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        call_kwargs = mock_repo.save_with_history.call_args.kwargs
        # encrypted_key (from mock: "enc") must not bleed into reason
        assert call_kwargs["reason"] != "enc"
        assert "enc" not in (call_kwargs["reason"] or "")
