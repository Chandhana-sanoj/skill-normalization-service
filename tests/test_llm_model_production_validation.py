"""
Tests for the production-ready model discovery and compatibility validation.

Covers:
  - ModelInfo dataclass schema and to_dict() serialisation
  - Lifecycle status per provider (available / preview / deprecated / unknown)
  - Compatibility and json_mode fields per provider
  - Verification service: timeout, rate_limited, auth-failure, not-found,
    invalid schema, 5xx unavailable, successful execution
  - Route field allowlist — internal fields must never reach callers
  - Provider-specific edge cases for all six providers
"""

import httpx
import pytest
from unittest.mock import MagicMock, patch, call

from app.services.llm.model_status import ModelInfo
from app.services.llm.providers.groq import GroqProvider
from app.services.llm.providers.openai import OpenAIProvider
from app.services.llm.providers.gemini import GeminiProvider
from app.services.llm.providers.anthropic import AnthropicProvider
from app.services.llm.providers.ollama import OllamaProvider
from app.services.llm.providers.custom import CustomProvider


# ══════════════════════════════════════════════════════════════════════════════
# ModelInfo schema
# ══════════════════════════════════════════════════════════════════════════════

class TestModelInfoSchema:
    """ModelInfo dataclass: defaults, serialisation, field presence."""

    def test_required_fields_present_in_to_dict(self):
        info = ModelInfo(id="gpt-4o", name="GPT-4o", provider="openai")
        d = info.to_dict()
        assert d["id"] == "gpt-4o"
        assert d["name"] == "GPT-4o"
        assert d["provider"] == "openai"

    def test_lifecycle_defaults_to_unknown(self):
        info = ModelInfo(id="x", name="x", provider="custom")
        assert info.lifecycle == "unknown"
        assert info.to_dict()["lifecycle"] == "unknown"

    def test_compatibility_defaults_to_unknown(self):
        info = ModelInfo(id="x", name="x", provider="ollama")
        assert info.compatibility == "unknown"
        assert info.to_dict()["compatibility"] == "unknown"

    def test_json_mode_defaults_to_none_serialises(self):
        info = ModelInfo(id="x", name="x", provider="custom")
        d = info.to_dict()
        assert "json_mode" in d
        assert d["json_mode"] is None

    def test_recommended_defaults_to_none_serialises(self):
        info = ModelInfo(id="x", name="x", provider="groq")
        d = info.to_dict()
        assert "recommended" in d
        assert d["recommended"] is None

    def test_ollama_size_and_modified_at_included_when_set(self):
        info = ModelInfo(
            id="llama3.2:latest", name="llama3.2:latest", provider="ollama",
            size=2_000_000, modified_at="2026-11-24T10:00:00Z",
        )
        d = info.to_dict()
        assert d["size"] == 2_000_000
        assert d["modified_at"] == "2026-11-24T10:00:00Z"

    def test_ollama_size_absent_when_none(self):
        """size=None → not serialised (None fields except always-serialised ones are dropped)."""
        info = ModelInfo(id="m", name="m", provider="ollama", size=None)
        d = info.to_dict()
        assert "size" not in d

    def test_full_compatible_model(self):
        info = ModelInfo(
            id="gpt-4o", name="GPT-4o", provider="openai",
            lifecycle="available", compatibility="compatible",
            json_mode=True, recommended=None,
        )
        d = info.to_dict()
        assert d["lifecycle"] == "available"
        assert d["compatibility"] == "compatible"
        assert d["json_mode"] is True

    def test_preview_lifecycle(self):
        info = ModelInfo(id="m", name="m", provider="gemini", lifecycle="preview")
        assert info.to_dict()["lifecycle"] == "preview"

    def test_deprecated_lifecycle(self):
        info = ModelInfo(id="m", name="m", provider="anthropic", lifecycle="deprecated")
        assert info.to_dict()["lifecycle"] == "deprecated"

    def test_incompatible_compatibility(self):
        info = ModelInfo(id="m", name="m", provider="custom", compatibility="incompatible")
        assert info.to_dict()["compatibility"] == "incompatible"


# ══════════════════════════════════════════════════════════════════════════════
# Groq — lifecycle fields
# ══════════════════════════════════════════════════════════════════════════════

@patch("app.services.llm.providers.groq.httpx.get")
class TestGroqLifecycle:
    """Groq list_models() emits lifecycle and compatibility metadata."""

    def _resp(self, models):
        m = MagicMock()
        m.json.return_value = {"data": models}
        return m

    def test_active_model_has_available_lifecycle(self, mock_get):
        mock_get.return_value = self._resp([{"id": "llama-3.3-70b-versatile", "active": True}])
        models = GroqProvider(api_key="k").list_models()
        assert models[0]["lifecycle"] == "available"

    def test_active_model_has_compatible_compatibility(self, mock_get):
        mock_get.return_value = self._resp([{"id": "llama-3.3-70b-versatile", "active": True}])
        models = GroqProvider(api_key="k").list_models()
        assert models[0]["compatibility"] == "compatible"

    def test_active_model_json_mode_true(self, mock_get):
        mock_get.return_value = self._resp([{"id": "mixtral-8x7b-32768", "active": True}])
        models = GroqProvider(api_key="k").list_models()
        assert models[0]["json_mode"] is True

    def test_preview_model_has_preview_lifecycle(self, mock_get):
        mock_get.return_value = self._resp([{"id": "llama-3.1-70b-preview", "active": True}])
        models = GroqProvider(api_key="k").list_models()
        assert models[0]["lifecycle"] == "preview"

    def test_beta_model_has_preview_lifecycle(self, mock_get):
        mock_get.return_value = self._resp([{"id": "some-model-beta", "active": True}])
        models = GroqProvider(api_key="k").list_models()
        assert models[0]["lifecycle"] == "preview"

    def test_inactive_model_excluded_entirely(self, mock_get):
        mock_get.return_value = self._resp([{"id": "old-model", "active": False}])
        assert GroqProvider(api_key="k").list_models() == []

    def test_no_internal_fields_exposed(self, mock_get):
        mock_get.return_value = self._resp([{"id": "llama-3.3-70b-versatile", "active": True}])
        models = GroqProvider(api_key="k").list_models()
        assert "_capability_confirmed" not in models[0]
        assert "capability_unknown" not in models[0]


# ══════════════════════════════════════════════════════════════════════════════
# OpenAI — lifecycle fields
# ══════════════════════════════════════════════════════════════════════════════

@patch("app.services.llm.providers.openai.httpx.get")
class TestOpenAILifecycle:
    """OpenAI list_models() emits lifecycle and compatibility metadata."""

    def _resp(self, models):
        m = MagicMock()
        m.json.return_value = {"data": models}
        return m

    def test_stable_gpt_model_has_available_lifecycle(self, mock_get):
        mock_get.return_value = self._resp([{"id": "gpt-4o"}])
        models = OpenAIProvider(api_key="k").list_models()
        assert models[0]["lifecycle"] == "available"

    def test_preview_model_has_preview_lifecycle(self, mock_get):
        mock_get.return_value = self._resp([{"id": "gpt-4-preview"}])
        models = OpenAIProvider(api_key="k").list_models()
        assert models[0]["lifecycle"] == "preview"

    def test_chat_model_compatibility_compatible(self, mock_get):
        mock_get.return_value = self._resp([{"id": "gpt-4o"}])
        models = OpenAIProvider(api_key="k").list_models()
        assert models[0]["compatibility"] == "compatible"
        assert models[0]["json_mode"] is True

    def test_no_internal_fields_exposed(self, mock_get):
        mock_get.return_value = self._resp([{"id": "gpt-4o"}])
        models = OpenAIProvider(api_key="k").list_models()
        assert "capability_unknown" not in models[0]


# ══════════════════════════════════════════════════════════════════════════════
# Gemini — lifecycle fields
# ══════════════════════════════════════════════════════════════════════════════

@patch("app.services.llm.providers.gemini.httpx.get")
class TestGeminiLifecycle:
    """Gemini list_models() maps API state to lifecycle field."""

    def _resp(self, models):
        m = MagicMock()
        m.json.return_value = {"models": models}
        return m

    def _model(self, name, state=None, methods=None):
        return {
            "name": f"models/{name}",
            "displayName": name,
            "supportedGenerationMethods": methods or ["generateContent"],
            **({"state": state} if state else {}),
        }

    def test_stable_model_has_available_lifecycle(self, mock_get):
        mock_get.return_value = self._resp([self._model("gemini-2.5-flash", state="STABLE")])
        models = GeminiProvider(api_key="k").list_models()
        assert models[0]["lifecycle"] == "available"

    def test_preview_model_has_preview_lifecycle(self, mock_get):
        mock_get.return_value = self._resp([self._model("gemini-2.5-pro", state="PREVIEW")])
        models = GeminiProvider(api_key="k").list_models()
        assert models[0]["lifecycle"] == "preview"

    def test_absent_state_treated_as_available(self, mock_get):
        mock_get.return_value = self._resp([self._model("gemini-2.5-flash")])  # no state
        models = GeminiProvider(api_key="k").list_models()
        assert models[0]["lifecycle"] == "available"

    def test_deprecated_model_excluded(self, mock_get):
        mock_get.return_value = self._resp([self._model("gemini-1.0-pro", state="DEPRECATED")])
        assert GeminiProvider(api_key="k").list_models() == []

    def test_gemini_model_json_mode_true(self, mock_get):
        mock_get.return_value = self._resp([self._model("gemini-2.5-flash", state="STABLE")])
        models = GeminiProvider(api_key="k").list_models()
        assert models[0]["compatibility"] == "compatible"
        assert models[0]["json_mode"] is True

    def test_name_field_is_display_name(self, mock_get):
        mock_get.return_value = self._resp([self._model("gemini-2.5-flash", state="STABLE")])
        models = GeminiProvider(api_key="k").list_models()
        assert models[0]["name"] == "gemini-2.5-flash"


# ══════════════════════════════════════════════════════════════════════════════
# Anthropic — lifecycle fields
# ══════════════════════════════════════════════════════════════════════════════

@patch("app.services.llm.providers.anthropic.httpx.get")
class TestAnthropicLifecycle:
    """Anthropic list_models() marks all returned models as available.
    Anthropic does not use json_object mode — json_mode is False.
    """

    def _resp(self, models):
        m = MagicMock()
        m.json.return_value = {"data": models}
        return m

    def test_current_model_has_available_lifecycle(self, mock_get):
        mock_get.return_value = self._resp([
            {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"}
        ])
        models = AnthropicProvider(api_key="k", model="claude-opus-4-5").list_models()
        assert models[0]["lifecycle"] == "available"

    def test_anthropic_json_mode_false(self, mock_get):
        """Anthropic uses free-text JSON parsing, not a structured-output param."""
        mock_get.return_value = self._resp([
            {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"}
        ])
        models = AnthropicProvider(api_key="k", model="claude-opus-4-5").list_models()
        assert models[0]["json_mode"] is False

    def test_anthropic_compatibility_compatible(self, mock_get):
        """Despite json_mode=False, Anthropic models are compatible with Skillbase."""
        mock_get.return_value = self._resp([
            {"id": "claude-sonnet-4-5", "display_name": "Claude Sonnet 4.5", "type": "model"}
        ])
        models = AnthropicProvider(api_key="k", model="claude-sonnet-4-5").list_models()
        assert models[0]["compatibility"] == "compatible"

    def test_deprecated_claude2_excluded_no_lifecycle_field(self, mock_get):
        """claude-2 is excluded entirely — no lifecycle field leaks out."""
        mock_get.return_value = self._resp([
            {"id": "claude-2", "display_name": "Claude 2", "type": "model"},
            {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"},
        ])
        models = AnthropicProvider(api_key="k", model="claude-opus-4-5").list_models()
        ids = [m["id"] for m in models]
        assert "claude-2" not in ids
        assert "claude-opus-4-5" in ids

    def test_no_internal_fields_exposed(self, mock_get):
        mock_get.return_value = self._resp([
            {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"}
        ])
        models = AnthropicProvider(api_key="k", model="claude-opus-4-5").list_models()
        assert "capability_unknown" not in models[0]
        assert "_capability_confirmed" not in models[0]


# ══════════════════════════════════════════════════════════════════════════════
# Ollama — lifecycle fields
# ══════════════════════════════════════════════════════════════════════════════

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
class TestOllamaLifecycle:
    """Ollama list_models(): lifecycle=available, compatibility determined by /api/show."""

    def _resp(self, models):
        m = MagicMock()
        m.json.return_value = {"models": models}
        return m

    def _show_resp(self, capabilities) -> MagicMock:
        """Build a mock /api/show response (capabilities=None → field absent)."""
        m = MagicMock()
        m.raise_for_status.return_value = None
        body = {}
        if capabilities is not None:
            body["capabilities"] = capabilities
        m.json.return_value = body
        return m

    def test_installed_model_has_available_lifecycle(self, mock_get, mock_post):
        mock_get.return_value = self._resp([{"name": "llama3.2:latest", "size": 2000000}])
        mock_post.return_value = self._show_resp(["completion"])
        models = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434").list_models()
        assert models[0]["lifecycle"] == "available"

    def test_ollama_compatibility_unknown(self, mock_get, mock_post):
        """/api/show returns no capabilities field → compatibility=unknown."""
        mock_get.return_value = self._resp([{"name": "unknown-local:latest"}])
        mock_post.return_value = self._show_resp(None)  # no capabilities key
        models = OllamaProvider(model="unknown-local:latest", base_url="http://localhost:11434").list_models()
        assert models[0]["compatibility"] == "unknown"

    def test_ollama_json_mode_true(self, mock_get, mock_post):
        """When /api/show confirms completion capability, json_mode=True."""
        mock_get.return_value = self._resp([{"name": "llama3.2:latest", "size": 2000000}])
        mock_post.return_value = self._show_resp(["completion"])
        models = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434").list_models()
        assert models[0]["json_mode"] is True

    def test_ollama_embedding_excluded_has_no_lifecycle(self, mock_get, mock_post):
        """Embedding-only model (capabilities=["embedding"]) is excluded entirely."""
        mock_get.return_value = self._resp([
            {"name": "nomic-embed-text:latest"},
            {"name": "llama3.2:latest", "size": 2000000},
        ])
        mock_post.side_effect = [
            self._show_resp(["embedding"]),    # nomic-embed-text → excluded
            self._show_resp(["completion"]),   # llama3.2 → included
        ]
        models = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434").list_models()
        ids = [m["id"] for m in models]
        assert "nomic-embed-text:latest" not in ids
        assert "llama3.2:latest" in ids

    def test_size_and_modified_at_preserved(self, mock_get, mock_post):
        mock_get.return_value = self._resp([
            {"name": "llama3.2:latest", "size": 2000000, "modified_at": "2026-11-24T10:00:00Z"}
        ])
        mock_post.return_value = self._show_resp(["completion"])
        models = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434").list_models()
        assert models[0]["size"] == 2000000
        assert models[0]["modified_at"] == "2026-11-24T10:00:00Z"


# ══════════════════════════════════════════════════════════════════════════════
# Custom — lifecycle fields
# ══════════════════════════════════════════════════════════════════════════════

class TestCustomLifecycle:
    """Custom provider: lifecycle=unknown always; compatibility depends on object field."""

    BASE_URL = "https://example.com/v1"
    _URL_SECURITY_PATH = "app.services.llm.providers.custom.validate_provider_url"
    _HTTPX_PATH = "app.services.llm.providers.custom.httpx.get"

    def _make_provider(self):
        with patch(self._URL_SECURITY_PATH, return_value=self.BASE_URL):
            return CustomProvider(api_key="k", model="m", base_url=self.BASE_URL)

    def _mock_response(self, models):
        resp = MagicMock()
        resp.json.return_value = {"data": models}
        return resp

    def test_custom_lifecycle_always_unknown(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [{"id": "chat-model", "object": "model"}]
        )):
            models = provider.list_models()
        assert models[0]["lifecycle"] == "unknown"

    def test_object_model_gives_compatible(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [{"id": "chat-model", "object": "model"}]
        )):
            models = provider.list_models()
        assert models[0]["compatibility"] == "compatible"
        assert models[0]["json_mode"] is True

    def test_no_object_field_gives_unknown_compatibility(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [{"id": "some-model"}]
        )):
            models = provider.list_models()
        assert models[0]["compatibility"] == "unknown"
        assert models[0]["json_mode"] is None

    def test_internal_capability_flag_stripped_by_list_models(self):
        """_capability_confirmed must be stripped before list_models() returns."""
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [{"id": "chat-model", "object": "model"}]
        )):
            models = provider.list_models()
        assert "_capability_confirmed" not in models[0]

    def test_non_model_object_still_excluded(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [
                {"id": "chat-model", "object": "model"},
                {"id": "list-object", "object": "list"},
            ]
        )):
            models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "list-object" not in ids


# ══════════════════════════════════════════════════════════════════════════════
# Verification service — richer error classification
# ══════════════════════════════════════════════════════════════════════════════

class TestVerifyProviderEnhanced:
    """verify_provider() returns structured status with model echo, no key leak."""

    _FACTORY = "app.services.llm.verification.get_llm_provider"

    def _make_provider_mock(self, suggest_return=None, suggest_raises=None):
        m = MagicMock()
        if suggest_raises:
            m.suggest.side_effect = suggest_raises
        else:
            m.suggest.return_value = suggest_return or {
                "name": "Python",
                "description": "Programming language",
                "category": "Technology & Data",
                "aliases": ["Python"],
            }
        return m

    def test_verified_status_on_success(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock()):
            result = verify_provider("groq", "key", "llama-3.3-70b")
        assert result["status"] == "verified"
        assert result["model"] == "llama-3.3-70b"

    def test_model_echoed_in_result(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock()):
            result = verify_provider("openai", "key", "gpt-4o")
        assert result["model"] == "gpt-4o"

    def test_api_key_never_in_result(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock()):
            result = verify_provider("openai", "sk-secret-key-12345", "gpt-4o")
        result_str = str(result)
        assert "sk-secret-key-12345" not in result_str
        assert "secret" not in result_str.lower()

    def test_invalid_schema_returns_invalid_status(self):
        """Provider returns dict missing required fields → status=invalid."""
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_return={"unexpected": "field"}
        )):
            result = verify_provider("groq", "key", "model")
        assert result["status"] == "invalid"

    def test_timeout_returns_timeout_status(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_raises=RuntimeError("Groq API request timed out.")
        )):
            result = verify_provider("groq", "key", "model")
        assert result["status"] == "timeout"

    def test_rate_limit_returns_rate_limited_status(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_raises=RuntimeError("Groq API request failed with HTTP 429.")
        )):
            result = verify_provider("groq", "key", "model")
        assert result["status"] == "rate_limited"

    def test_auth_failure_401_returns_invalid_status(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_raises=RuntimeError("API returned HTTP 401.")
        )):
            result = verify_provider("openai", "bad-key", "gpt-4o")
        assert result["status"] == "invalid"
        assert "api_key" not in str(result).lower() or "bad-key" not in str(result)

    def test_auth_failure_403_returns_invalid_status(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_raises=RuntimeError("Forbidden: HTTP 403.")
        )):
            result = verify_provider("openai", "key", "gpt-4o")
        assert result["status"] == "invalid"

    def test_model_not_found_returns_invalid_status(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_raises=RuntimeError("API returned HTTP 404.")
        )):
            result = verify_provider("openai", "key", "nonexistent-model")
        assert result["status"] == "invalid"

    def test_server_error_5xx_returns_unavailable(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_raises=RuntimeError("API returned HTTP 500.")
        )):
            result = verify_provider("groq", "key", "model")
        assert result["status"] == "unavailable"

    def test_connection_error_returns_unavailable(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_raises=RuntimeError("Unable to connect to Groq API.")
        )):
            result = verify_provider("groq", "key", "model")
        assert result["status"] == "unavailable"

    def test_invalid_json_response_returns_invalid(self):
        """Provider raises ValueError for invalid JSON → status=invalid."""
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_raises=ValueError("Provider configuration or response is invalid.")
        )):
            result = verify_provider("anthropic", "key", "claude-opus-4-5")
        assert result["status"] == "invalid"

    def test_unexpected_exception_returns_unable_to_verify(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, side_effect=Exception("Completely unexpected")):
            result = verify_provider("groq", "key", "model")
        assert result["status"] == "unable_to_verify"

    def test_empty_model_id_still_returns_model_field(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock()):
            result = verify_provider("groq", "key", "  my-model  ")
        # model is stripped
        assert result["model"] == "my-model"

    def test_unsupported_structured_output_classify_as_invalid(self):
        """If the model returns non-JSON or missing fields, verify classifies it invalid."""
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._make_provider_mock(
            suggest_return={"name": "Python"}  # missing description/category/aliases
        )):
            result = verify_provider("ollama", None, "llama3")
        assert result["status"] == "invalid"


# ══════════════════════════════════════════════════════════════════════════════
# Route field allowlist — internal fields must not reach callers
# ══════════════════════════════════════════════════════════════════════════════

class TestRouteFieldAllowlist:
    """_discover_models() must strip all internal fields before returning."""

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_lifecycle_field_passes_through(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [
            {"id": "gpt-4o", "name": "gpt-4o", "provider": "openai",
             "lifecycle": "available", "compatibility": "compatible",
             "json_mode": True, "recommended": None}
        ]
        mock_factory.return_value = mock_provider
        import app.api.routes.llm_config as mod
        mod.GROQ_API_KEY = "system-key"
        models = _discover_models("openai", api_key="key", base_url=None, org_config=None)
        assert models[0]["lifecycle"] == "available"
        assert models[0]["compatibility"] == "compatible"
        assert models[0]["json_mode"] is True

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_internal_capability_confirmed_stripped(self, mock_factory):
        """_capability_confirmed must never reach the API caller."""
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [
            {"id": "chat-model", "name": "chat-model", "provider": "custom",
             "lifecycle": "unknown", "compatibility": "compatible",
             "json_mode": True, "_capability_confirmed": True}
        ]
        mock_factory.return_value = mock_provider
        import app.api.routes.llm_config as mod
        mod.GROQ_API_KEY = "system-key"
        models = _discover_models("custom", api_key="key", base_url="https://x.com/v1", org_config=None)
        assert "_capability_confirmed" not in models[0]

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_api_key_never_in_model_response(self, mock_factory):
        """api_key must never appear in any model dict returned to the caller."""
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [
            {"id": "gpt-4o", "name": "gpt-4o", "provider": "openai",
             "api_key": "sk-should-not-be-here",  # simulate a bug
             "lifecycle": "available"}
        ]
        mock_factory.return_value = mock_provider
        import app.api.routes.llm_config as mod
        mod.GROQ_API_KEY = "system-key"
        models = _discover_models("openai", api_key="key", base_url=None, org_config=None)
        assert "api_key" not in models[0]

    @patch("app.api.routes.llm_config.get_llm_provider")
    def test_ollama_size_and_modified_at_pass_through(self, mock_factory):
        from app.api.routes.llm_config import _discover_models
        mock_provider = MagicMock()
        mock_provider.list_models.return_value = [
            {"id": "llama3.2:latest", "name": "llama3.2:latest", "provider": "ollama",
             "lifecycle": "available", "compatibility": "unknown", "json_mode": True,
             "recommended": None, "size": 2000000, "modified_at": "2026-11-24T10:00:00Z"}
        ]
        mock_factory.return_value = mock_provider
        import app.api.routes.llm_config as mod
        mod.GROQ_API_KEY = "system-key"
        models = _discover_models("ollama", api_key=None, base_url="http://localhost:11434", org_config=None)
        assert models[0]["size"] == 2000000
        assert models[0]["modified_at"] == "2026-11-24T10:00:00Z"


# ══════════════════════════════════════════════════════════════════════════════
# Verification — provider-specific Skillbase operation coverage
# ══════════════════════════════════════════════════════════════════════════════

class TestVerificationSkillbaseOperations:
    """
    Verify that each provider's suggest() uses the correct structured-output
    mechanism and that verify_provider catches format failures per provider.
    """

    _FACTORY = "app.services.llm.verification.get_llm_provider"

    def _mock_good(self):
        m = MagicMock()
        m.suggest.return_value = {
            "name": "Python",
            "description": "General-purpose programming language",
            "category": "Technology & Data",
            "aliases": ["Python"],
        }
        return m

    def test_groq_verified_success(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._mock_good()):
            r = verify_provider("groq", "key", "llama-3.3-70b-versatile")
        assert r["status"] == "verified"

    def test_openai_verified_success(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._mock_good()):
            r = verify_provider("openai", "key", "gpt-4o")
        assert r["status"] == "verified"

    def test_gemini_verified_success(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._mock_good()):
            r = verify_provider("gemini", "key", "gemini-2.5-flash")
        assert r["status"] == "verified"

    def test_anthropic_verified_success(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._mock_good()):
            r = verify_provider("anthropic", "key", "claude-opus-4-5")
        assert r["status"] == "verified"

    def test_ollama_verified_success(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._mock_good()):
            r = verify_provider("ollama", None, "llama3.2:latest")
        assert r["status"] == "verified"

    def test_custom_verified_success(self):
        from app.services.llm.verification import verify_provider
        with patch(self._FACTORY, return_value=self._mock_good()):
            r = verify_provider("custom", "key", "some-model")
        assert r["status"] == "verified"

    def test_missing_aliases_field_returns_invalid(self):
        """aliases is required; missing it makes the response invalid."""
        from app.services.llm.verification import verify_provider
        m = MagicMock()
        m.suggest.return_value = {
            "name": "Python",
            "description": "Programming language",
            "category": "Technology & Data",
            # aliases missing
        }
        with patch(self._FACTORY, return_value=m):
            r = verify_provider("groq", "key", "model")
        assert r["status"] == "invalid"

    def test_non_dict_response_returns_invalid(self):
        from app.services.llm.verification import verify_provider
        m = MagicMock()
        m.suggest.return_value = ["not", "a", "dict"]
        with patch(self._FACTORY, return_value=m):
            r = verify_provider("openai", "key", "gpt-4o")
        assert r["status"] == "invalid"
