"""
Regression tests for:
1. Groq model filtering — canopylabs speech-synthesis models excluded.
2. Backend _verification_error_message() helper — clean strings, no JSON blobs.
3. Save route returns a plain string detail on verification failure (not a dict).
"""

from unittest.mock import MagicMock, patch

import pytest


# ─────────────────────────────────────────────────────────────────────────────
# 1. Groq canopylabs exclusion
# ─────────────────────────────────────────────────────────────────────────────

CANOPYLABS_MODELS = [
    "canopylabs/orpheus-v1-english",
    "canopylabs/orpheus-arabic-saudi",
]

CHAT_MODEL_IDS = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "mixtral-8x7b-32768",
    "gemma2-9b-it",
]


def _make_groq_response(model_ids: list[str]) -> dict:
    return {"data": [{"id": mid, "active": True} for mid in model_ids]}


@patch("app.services.llm.providers.groq.httpx.get")
def test_canopylabs_orpheus_v1_english_excluded(mock_get):
    """canopylabs/orpheus-v1-english must not appear in Groq model list."""
    from app.services.llm.providers.groq import GroqProvider

    mock_response = MagicMock()
    mock_response.json.return_value = _make_groq_response(CANOPYLABS_MODELS + CHAT_MODEL_IDS)
    mock_get.return_value = mock_response

    provider = GroqProvider(api_key="test-key")
    models = provider.list_models()
    ids = [m["id"] for m in models]

    assert "canopylabs/orpheus-v1-english" not in ids


@patch("app.services.llm.providers.groq.httpx.get")
def test_canopylabs_orpheus_arabic_saudi_excluded(mock_get):
    """canopylabs/orpheus-arabic-saudi must not appear in Groq model list."""
    from app.services.llm.providers.groq import GroqProvider

    mock_response = MagicMock()
    mock_response.json.return_value = _make_groq_response(CANOPYLABS_MODELS + CHAT_MODEL_IDS)
    mock_get.return_value = mock_response

    provider = GroqProvider(api_key="test-key")
    models = provider.list_models()
    ids = [m["id"] for m in models]

    assert "canopylabs/orpheus-arabic-saudi" not in ids


@patch("app.services.llm.providers.groq.httpx.get")
def test_canopylabs_prefix_blanket_exclusion(mock_get):
    """Any model whose ID starts with 'canopylabs/' is excluded."""
    from app.services.llm.providers.groq import GroqProvider

    extra_canopy = ["canopylabs/future-model-x", "canopylabs/tts-v2"]
    mock_response = MagicMock()
    mock_response.json.return_value = _make_groq_response(extra_canopy + CHAT_MODEL_IDS)
    mock_get.return_value = mock_response

    provider = GroqProvider(api_key="test-key")
    models = provider.list_models()
    ids = [m["id"] for m in models]

    for m_id in extra_canopy:
        assert m_id not in ids, f"{m_id!r} should have been excluded"


@patch("app.services.llm.providers.groq.httpx.get")
def test_canopylabs_exclusion_does_not_drop_chat_models(mock_get):
    """Regular chat models are still returned after canopylabs exclusion."""
    from app.services.llm.providers.groq import GroqProvider

    mock_response = MagicMock()
    mock_response.json.return_value = _make_groq_response(CANOPYLABS_MODELS + CHAT_MODEL_IDS)
    mock_get.return_value = mock_response

    provider = GroqProvider(api_key="test-key")
    models = provider.list_models()
    ids = [m["id"] for m in models]

    for chat_id in CHAT_MODEL_IDS:
        assert chat_id in ids, f"Chat model {chat_id!r} was incorrectly excluded"


@patch("app.services.llm.providers.groq.httpx.get")
def test_canopylabs_only_list_returns_empty(mock_get):
    """A Groq response containing only canopylabs models returns an empty list."""
    from app.services.llm.providers.groq import GroqProvider

    mock_response = MagicMock()
    mock_response.json.return_value = _make_groq_response(CANOPYLABS_MODELS)
    mock_get.return_value = mock_response

    provider = GroqProvider(api_key="test-key")
    models = provider.list_models()

    assert models == []


# ─────────────────────────────────────────────────────────────────────────────
# 2. _verification_error_message() helper produces clean strings
# ─────────────────────────────────────────────────────────────────────────────

class TestVerificationErrorMessageHelper:

    def _call(self, verification: dict) -> str:
        from app.api.routes.llm_config import _verification_error_message
        return _verification_error_message(verification)

    def test_invalid_key_returns_clean_string(self):
        result = self._call({"status": "invalid", "message": "Authentication failed. Check that the API key is correct.", "model": "gpt-4"})
        assert isinstance(result, str)
        assert "{" not in result, "Result must not contain JSON object syntax"
        assert "api_key" not in result.lower()

    def test_rate_limited_returns_clean_string(self):
        result = self._call({"status": "rate_limited", "message": "The provider is rate-limiting this account.", "model": "gpt-4"})
        assert isinstance(result, str)
        assert "rate" in result.lower() or "request" in result.lower() or "try again" in result.lower()
        assert "{" not in result

    def test_timeout_returns_clean_string(self):
        result = self._call({"status": "timeout", "message": "The provider did not respond in time.", "model": "gpt-4"})
        assert isinstance(result, str)
        assert "time" in result.lower() or "slow" in result.lower() or "try again" in result.lower()
        assert "{" not in result

    def test_unavailable_returns_clean_string(self):
        result = self._call({"status": "unavailable", "message": "Provider or model is currently unavailable.", "model": "gpt-4"})
        assert isinstance(result, str)
        assert "{" not in result

    def test_unable_to_verify_returns_clean_string(self):
        result = self._call({"status": "unable_to_verify", "message": "Provider verification could not be completed.", "model": "gpt-4"})
        assert isinstance(result, str)
        assert "{" not in result

    def test_unknown_status_falls_back_to_safe_message(self):
        result = self._call({"status": "completely_unknown_status", "message": "Some obscure error.", "model": "gpt-4"})
        assert isinstance(result, str)
        assert len(result) > 0
        assert "{" not in result

    def test_result_never_contains_model_key_text(self):
        """The helper must not echo 'model' field value or key fragments."""
        result = self._call({"status": "invalid", "message": "Bad auth.", "model": "sk-secret-key"})
        assert "sk-secret-key" not in result

    def test_missing_status_returns_fallback(self):
        result = self._call({"message": "No status field."})
        assert isinstance(result, str)
        assert len(result) > 0

    def test_empty_dict_returns_fallback(self):
        result = self._call({})
        assert isinstance(result, str)
        assert len(result) > 0


# ─────────────────────────────────────────────────────────────────────────────
# 3. Save routes raise HTTPException with a plain string detail on failure
# ─────────────────────────────────────────────────────────────────────────────

ORG_ADMIN_USER = {"user_id": 1, "organization_id": 42, "role": "org_admin"}
SA_ADMIN = {"admin_id": 99}

SAMPLE_CONFIG = {
    "id": 1, "organization_id": 42, "provider": "openai", "model": "gpt-4.1-mini",
    "api_key_encrypted": "enc-key", "base_url": None,
    "verification_status": "verified", "is_enabled": True,
    "verified_at": None, "created_at": None, "updated_at": None,
}


class TestSaveRouteVerificationErrorFormat:

    def _simulate_failed_verify(self, status: str) -> dict:
        return {
            "status": status,
            "message": "Some provider-level explanation.",
            "model": "gpt-4.1-mini",
        }

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_org_save_verification_failure_detail_is_string(self, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest
        from fastapi import HTTPException

        mock_verify.return_value = self._simulate_failed_verify("invalid")
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None

        payload = LLMConfigRequest(provider="openai", model="gpt-4.1-mini", api_key="sk-bad")

        with pytest.raises(HTTPException) as exc_info:
            save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        detail = exc_info.value.detail
        assert isinstance(detail, str), f"Expected str detail, got {type(detail).__name__}: {detail!r}"
        assert "{" not in detail, "Detail must not be a JSON blob"
        assert "verification" not in detail.lower() or "verify" not in detail.lower()

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_org_save_rate_limited_detail_is_string(self, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest
        from fastapi import HTTPException

        mock_verify.return_value = self._simulate_failed_verify("rate_limited")
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None

        payload = LLMConfigRequest(provider="openai", model="gpt-4.1-mini", api_key="sk-test")

        with pytest.raises(HTTPException) as exc_info:
            save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        assert isinstance(exc_info.value.detail, str)
        assert "{" not in exc_info.value.detail

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_org_save_timeout_detail_is_string(self, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest
        from fastapi import HTTPException

        mock_verify.return_value = self._simulate_failed_verify("timeout")
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None

        payload = LLMConfigRequest(provider="openai", model="gpt-4.1-mini", api_key="sk-test")

        with pytest.raises(HTTPException) as exc_info:
            save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        assert isinstance(exc_info.value.detail, str)
        assert "{" not in exc_info.value.detail

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    def test_org_save_detail_does_not_expose_api_key(self, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_org_llm_config, LLMConfigRequest
        from fastapi import HTTPException

        mock_verify.return_value = self._simulate_failed_verify("unavailable")
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None

        payload = LLMConfigRequest(provider="openai", model="gpt-4.1-mini", api_key="sk-supersecret")

        with pytest.raises(HTTPException) as exc_info:
            save_org_llm_config(payload=payload, current_user=ORG_ADMIN_USER)

        assert "sk-supersecret" not in str(exc_info.value.detail)

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.OrganizationRepository")
    def test_sa_save_verification_failure_detail_is_string(self, mock_org_cls, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_super_admin_llm_config, LLMConfigRequest
        from fastapi import HTTPException

        mock_org_cls.return_value.is_active.return_value = True
        mock_verify.return_value = self._simulate_failed_verify("invalid")
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None

        payload = LLMConfigRequest(provider="openai", model="gpt-4.1-mini", api_key="sk-bad")

        with pytest.raises(HTTPException) as exc_info:
            save_super_admin_llm_config(organization_id=42, payload=payload, admin=SA_ADMIN)

        detail = exc_info.value.detail
        assert isinstance(detail, str), f"Expected str detail, got {type(detail).__name__}: {detail!r}"
        assert "{" not in detail

    @patch("app.api.routes.llm_config.verify_provider")
    @patch("app.api.routes.llm_config.encrypt_api_key", return_value="enc")
    @patch("app.api.routes.llm_config.LLMConfigRepository")
    @patch("app.api.routes.llm_config.OrganizationRepository")
    def test_sa_save_detail_does_not_expose_api_key(self, mock_org_cls, mock_repo_cls, mock_enc, mock_verify):
        from app.api.routes.llm_config import save_super_admin_llm_config, LLMConfigRequest
        from fastapi import HTTPException

        mock_org_cls.return_value.is_active.return_value = True
        mock_verify.return_value = self._simulate_failed_verify("timeout")
        mock_repo = MagicMock()
        mock_repo_cls.return_value = mock_repo
        mock_repo.get_by_organization.return_value = None

        payload = LLMConfigRequest(provider="openai", model="gpt-4.1-mini", api_key="sk-topsecret")

        with pytest.raises(HTTPException) as exc_info:
            save_super_admin_llm_config(organization_id=42, payload=payload, admin=SA_ADMIN)

        assert "sk-topsecret" not in str(exc_info.value.detail)
