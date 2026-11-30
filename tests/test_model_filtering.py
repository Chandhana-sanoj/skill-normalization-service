"""
Provider-wide model filtering tests.

Covers all six supported providers:
  - Groq
  - OpenAI
  - Google Gemini
  - Anthropic
  - Ollama
  - Custom OpenAI-compatible

Each provider section tests:
  - Active chat models are returned.
  - Inactive / deprecated models are excluded.
  - Embedding-only models are excluded.
  - Audio / image-only models are excluded.
  - Models without sufficient capability metadata.
  - Empty model lists.
  - Provider API failures.
"""

import httpx
import pytest
from unittest.mock import MagicMock, patch

from app.services.llm.providers.groq import GroqProvider
from app.services.llm.providers.openai import OpenAIProvider
from app.services.llm.providers.gemini import GeminiProvider
from app.services.llm.providers.anthropic import AnthropicProvider
from app.services.llm.providers.ollama import OllamaProvider
from app.services.llm.providers.custom import CustomProvider


# ══════════════════════════════════════════════════════════════════════════════
# GROQ
# ══════════════════════════════════════════════════════════════════════════════


@patch("app.services.llm.providers.groq.httpx.get")
class TestGroqFiltering:
    """Groq filters by active=False and known non-chat model ID segments."""

    def _make_response(self, models: list[dict]) -> MagicMock:
        resp = MagicMock()
        resp.json.return_value = {"data": models}
        return resp

    def test_active_chat_models_are_returned(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "llama-3.3-70b-versatile", "active": True},
                {"id": "mixtral-8x7b-32768", "active": True},
            ]
        )
        provider = GroqProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "llama-3.3-70b-versatile" in ids
        assert "mixtral-8x7b-32768" in ids
        assert all(m["provider"] == "groq" for m in models)

    def test_inactive_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "llama-3.3-70b-versatile", "active": True},
                {"id": "deprecated-model-v1", "active": False},
            ]
        )
        provider = GroqProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "llama-3.3-70b-versatile" in ids
        assert "deprecated-model-v1" not in ids

    def test_whisper_audio_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "llama-3.3-70b-versatile", "active": True},
                {"id": "whisper-large-v3-turbo", "active": True},
            ]
        )
        provider = GroqProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "whisper-large-v3-turbo" not in ids
        assert "llama-3.3-70b-versatile" in ids

    def test_guard_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "llama-guard-3-8b", "active": True},
                {"id": "mixtral-8x7b-32768", "active": True},
            ]
        )
        provider = GroqProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "llama-guard-3-8b" not in ids
        assert "mixtral-8x7b-32768" in ids

    def test_embedding_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [{"id": "some-embedding-model", "active": True}]
        )
        provider = GroqProvider(api_key="test-key")
        models = provider.list_models()
        assert models == []

    def test_model_without_active_field_is_included(self, mock_get):
        """Models with no active field should be included conservatively."""
        mock_get.return_value = self._make_response(
            [{"id": "llama-3.3-70b-versatile"}]
        )
        provider = GroqProvider(api_key="test-key")
        models = provider.list_models()
        assert len(models) == 1
        assert models[0]["id"] == "llama-3.3-70b-versatile"

    def test_empty_list_returns_empty(self, mock_get):
        mock_get.return_value = self._make_response([])
        provider = GroqProvider(api_key="test-key")
        assert provider.list_models() == []

    def test_api_failure_raises_runtime_error(self, mock_get):
        mock_get.side_effect = httpx.ConnectError("Connection failed")
        provider = GroqProvider(api_key="test-key")
        with pytest.raises(RuntimeError, match="Unable to connect"):
            provider.list_models()

    def test_http_error_raises_runtime_error(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_get.side_effect = httpx.HTTPStatusError(
            "Unauthorized", request=MagicMock(), response=mock_resp
        )
        provider = GroqProvider(api_key="test-key")
        with pytest.raises(RuntimeError, match="401"):
            provider.list_models()


# ══════════════════════════════════════════════════════════════════════════════
# OPENAI
# ══════════════════════════════════════════════════════════════════════════════


@patch("app.services.llm.providers.openai.httpx.get")
class TestOpenAIFiltering:
    """OpenAI filters by known chat ID prefixes and excludes non-chat segments."""

    def _make_response(self, models: list[dict]) -> MagicMock:
        resp = MagicMock()
        resp.json.return_value = {"data": models}
        return resp

    def test_gpt_chat_models_are_returned(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "gpt-4.1-mini"},
                {"id": "gpt-4o"},
                {"id": "chatgpt-4o-latest"},
            ]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "gpt-4.1-mini" in ids
        assert "gpt-4o" in ids
        assert "chatgpt-4o-latest" in ids

    def test_o_series_models_are_returned(self, mock_get):
        mock_get.return_value = self._make_response(
            [{"id": "o1-mini"}, {"id": "o3"}, {"id": "o4-mini"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "o1-mini" in ids
        assert "o3" in ids
        assert "o4-mini" in ids

    def test_embedding_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "gpt-4o"},
                {"id": "text-embedding-3-small"},
                {"id": "text-embedding-ada-002"},
            ]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "text-embedding-3-small" not in ids
        assert "text-embedding-ada-002" not in ids
        assert "gpt-4o" in ids

    def test_whisper_audio_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [{"id": "gpt-4o"}, {"id": "whisper-1"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "whisper-1" not in ids
        assert "gpt-4o" in ids

    def test_tts_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [{"id": "gpt-4o"}, {"id": "tts-1"}, {"id": "tts-1-hd"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "tts-1" not in ids
        assert "tts-1-hd" not in ids

    def test_dall_e_image_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [{"id": "gpt-4o"}, {"id": "dall-e-3"}, {"id": "dall-e-2"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "dall-e-3" not in ids
        assert "dall-e-2" not in ids

    def test_legacy_completion_models_are_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "gpt-4o"},
                {"id": "babbage-002"},
                {"id": "davinci-002"},
            ]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "babbage-002" not in ids
        assert "davinci-002" not in ids
        assert "gpt-4o" in ids

    def test_moderation_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [{"id": "gpt-4o"}, {"id": "omni-moderation-latest"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "omni-moderation-latest" not in ids

    def test_unknown_prefix_model_is_excluded(self, mock_get):
        """Models with no known chat prefix are excluded."""
        mock_get.return_value = self._make_response(
            [{"id": "gpt-4o"}, {"id": "ft:some-fine-tune"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "ft:some-fine-tune" not in ids

    def test_empty_list_returns_empty(self, mock_get):
        mock_get.return_value = self._make_response([])
        provider = OpenAIProvider(api_key="test-key")
        assert provider.list_models() == []

    def test_api_failure_raises_runtime_error(self, mock_get):
        mock_get.side_effect = httpx.ConnectError("Connection failed")
        provider = OpenAIProvider(api_key="test-key")
        with pytest.raises(RuntimeError, match="Unable to connect"):
            provider.list_models()


# ══════════════════════════════════════════════════════════════════════════════
# GEMINI
# ══════════════════════════════════════════════════════════════════════════════


@patch("app.services.llm.providers.gemini.httpx.get")
class TestGeminiFiltering:
    """Gemini filters by generateContent method, state != DEPRECATED and non-chat segments."""

    def _make_response(self, models: list[dict]) -> MagicMock:
        resp = MagicMock()
        resp.json.return_value = {"models": models}
        return resp

    def test_generate_content_models_are_returned(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {
                    "name": "models/gemini-2.5-flash",
                    "displayName": "Gemini 2.5 Flash",
                    "supportedGenerationMethods": ["generateContent"],
                    "state": "STABLE",
                },
                {
                    "name": "models/gemini-2.5-pro",
                    "displayName": "Gemini 2.5 Pro",
                    "supportedGenerationMethods": ["generateContent"],
                    "state": "PREVIEW",
                },
            ]
        )
        provider = GeminiProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "gemini-2.5-flash" in ids
        assert "gemini-2.5-pro" in ids
        assert all(m["provider"] == "gemini" for m in models)

    def test_embedding_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {
                    "name": "models/gemini-2.5-flash",
                    "displayName": "Gemini 2.5 Flash",
                    "supportedGenerationMethods": ["generateContent"],
                    "state": "STABLE",
                },
                {
                    "name": "models/text-embedding-004",
                    "displayName": "Text Embedding 004",
                    "supportedGenerationMethods": ["embedContent"],
                },
            ]
        )
        provider = GeminiProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "text-embedding-004" not in ids
        assert "gemini-2.5-flash" in ids

    def test_deprecated_model_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {
                    "name": "models/gemini-2.5-flash",
                    "displayName": "Gemini 2.5 Flash",
                    "supportedGenerationMethods": ["generateContent"],
                    "state": "STABLE",
                },
                {
                    "name": "models/gemini-1.0-pro",
                    "displayName": "Gemini 1.0 Pro (Deprecated)",
                    "supportedGenerationMethods": ["generateContent"],
                    "state": "DEPRECATED",
                },
            ]
        )
        provider = GeminiProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "gemini-1.0-pro" not in ids
        assert "gemini-2.5-flash" in ids

    def test_aqa_model_is_excluded(self, mock_get):
        """AQA model supports generateContent but is not a chat model."""
        mock_get.return_value = self._make_response(
            [
                {
                    "name": "models/gemini-2.5-flash",
                    "displayName": "Gemini 2.5 Flash",
                    "supportedGenerationMethods": ["generateContent"],
                    "state": "STABLE",
                },
                {
                    "name": "models/aqa",
                    "displayName": "Attributed Question Answering",
                    "supportedGenerationMethods": ["generateAnswer"],
                },
            ]
        )
        provider = GeminiProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "aqa" not in ids

    def test_model_without_state_is_included(self, mock_get):
        """Models without state field default to included."""
        mock_get.return_value = self._make_response(
            [
                {
                    "name": "models/gemini-2.5-flash",
                    "displayName": "Gemini 2.5 Flash",
                    "supportedGenerationMethods": ["generateContent"],
                    # no state field
                },
            ]
        )
        provider = GeminiProvider(api_key="test-key")
        models = provider.list_models()
        assert len(models) == 1
        assert models[0]["id"] == "gemini-2.5-flash"

    def test_model_supporting_only_embed_content_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {
                    "name": "models/embedding-001",
                    "displayName": "Embedding 001",
                    "supportedGenerationMethods": ["embedContent"],
                },
            ]
        )
        provider = GeminiProvider(api_key="test-key")
        models = provider.list_models()
        assert models == []

    def test_empty_list_returns_empty(self, mock_get):
        mock_get.return_value = self._make_response([])
        provider = GeminiProvider(api_key="test-key")
        assert provider.list_models() == []

    def test_api_failure_raises_runtime_error(self, mock_get):
        mock_get.side_effect = httpx.ConnectError("Connection failed")
        provider = GeminiProvider(api_key="test-key")
        with pytest.raises(RuntimeError, match="Unable to connect"):
            provider.list_models()

    def test_http_error_raises_runtime_error(self, mock_get):
        mock_resp = MagicMock()
        mock_resp.status_code = 403
        mock_get.side_effect = httpx.HTTPStatusError(
            "Forbidden", request=MagicMock(), response=mock_resp
        )
        provider = GeminiProvider(api_key="test-key")
        with pytest.raises(RuntimeError, match="403"):
            provider.list_models()


# ══════════════════════════════════════════════════════════════════════════════
# ANTHROPIC
# ══════════════════════════════════════════════════════════════════════════════


@patch("app.services.llm.providers.anthropic.httpx.get")
class TestAnthropicFiltering:
    """Anthropic filters by type == model and excludes deprecated Claude generations."""

    def _make_response(self, models: list[dict]) -> MagicMock:
        resp = MagicMock()
        resp.json.return_value = {"data": models}
        return resp

    def test_current_claude_models_are_returned(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"},
                {"id": "claude-sonnet-4-5", "display_name": "Claude Sonnet 4.5", "type": "model"},
                {"id": "claude-3-5-haiku-latest", "display_name": "Claude 3.5 Haiku", "type": "model"},
            ]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "claude-opus-4-5" in ids
        assert "claude-sonnet-4-5" in ids
        assert "claude-3-5-haiku-latest" in ids
        assert all(m["provider"] == "anthropic" for m in models)

    def test_claude_instant_is_excluded(self, mock_get):
        """Claude Instant is deprecated and should be excluded."""
        mock_get.return_value = self._make_response(
            [
                {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"},
                {"id": "claude-instant-1.2", "display_name": "Claude Instant", "type": "model"},
            ]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "claude-instant-1.2" not in ids
        assert "claude-opus-4-5" in ids

    def test_claude_1_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"},
                {"id": "claude-1.3", "display_name": "Claude 1.3", "type": "model"},
            ]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "claude-1.3" not in ids

    def test_claude_2_is_excluded(self, mock_get):
        mock_get.return_value = self._make_response(
            [
                {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"},
                {"id": "claude-2.0", "display_name": "Claude 2", "type": "model"},
                {"id": "claude-2.1", "display_name": "Claude 2.1", "type": "model"},
            ]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "claude-2.0" not in ids
        assert "claude-2.1" not in ids
        assert "claude-opus-4-5" in ids

    def test_non_model_type_is_excluded(self, mock_get):
        """Items with type != 'model' should be excluded."""
        mock_get.return_value = self._make_response(
            [
                {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"},
                {"id": "some-non-model-id", "type": "other"},
            ]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "some-non-model-id" not in ids
        assert "claude-opus-4-5" in ids

    def test_model_without_type_field_is_included(self, mock_get):
        """Models with no type field should be included conservatively."""
        mock_get.return_value = self._make_response(
            [{"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5"}]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        assert len(models) == 1

    def test_display_name_is_used_when_available(self, mock_get):
        mock_get.return_value = self._make_response(
            [{"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"}]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        assert models[0]["name"] == "Claude Opus 4.5"

    def test_empty_list_returns_empty(self, mock_get):
        mock_get.return_value = self._make_response([])
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        assert provider.list_models() == []

    def test_api_failure_raises_runtime_error(self, mock_get):
        mock_get.side_effect = httpx.ConnectError("Connection failed")
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        with pytest.raises(RuntimeError, match="Unable to connect"):
            provider.list_models()


# ══════════════════════════════════════════════════════════════════════════════
# OLLAMA
# ══════════════════════════════════════════════════════════════════════════════


@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
class TestOllamaFiltering:
    """Ollama filters by /api/show capabilities field; embedding-only models are excluded.

    The class-level @patch decorators supply mock_get (GET /api/tags) and
    mock_post (POST /api/show) to every test method in the order they are
    applied — innermost decorator is the first argument after self, so the
    signature is (self, mock_get, mock_post).
    """

    def _make_tags_response(self, models: list[dict]) -> MagicMock:
        resp = MagicMock()
        resp.json.return_value = {"models": models}
        return resp

    def _make_show_response(self, capabilities: list[str] | None) -> MagicMock:
        """Build a mock /api/show response.

        capabilities=None → response body has no "capabilities" key (unknown).
        capabilities=[...]  → body has that list.
        """
        resp = MagicMock()
        resp.raise_for_status.return_value = None
        body = {}
        if capabilities is not None:
            body["capabilities"] = capabilities
        resp.json.return_value = body
        return resp

    # Alias for backward-compat within this class
    def _make_response(self, models):
        return self._make_tags_response(models)

    def test_chat_models_are_returned(self, mock_get, mock_post):
        mock_get.return_value = self._make_tags_response(
            [
                {"name": "llama3.2:latest", "size": 2000000, "modified_at": "2026-11-24T10:00:00Z"},
                {"name": "mistral:latest", "size": 3000000, "modified_at": "2026-11-23T10:00:00Z"},
                {"name": "gemma3:9b", "size": 4000000, "modified_at": "2026-11-22T10:00:00Z"},
            ]
        )
        # All three models report completion capability.
        mock_post.return_value = self._make_show_response(["completion"])
        provider = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "llama3.2:latest" in ids
        assert "mistral:latest" in ids
        assert "gemma3:9b" in ids
        assert all(m["provider"] == "ollama" for m in models)

    def test_embed_suffix_model_is_excluded(self, mock_get, mock_post):
        """nomic-embed-text reports capabilities=["embedding"] → excluded."""
        mock_get.return_value = self._make_tags_response(
            [
                {"name": "llama3.2:latest"},
                {"name": "nomic-embed-text:latest"},
            ]
        )
        # /api/show returns different capabilities per model.
        mock_post.side_effect = [
            self._make_show_response(["completion"]),   # llama3.2
            self._make_show_response(["embedding"]),    # nomic-embed-text → excluded
        ]
        provider = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "nomic-embed-text:latest" not in ids
        assert "llama3.2:latest" in ids

    def test_mxbai_embed_model_is_excluded(self, mock_get, mock_post):
        """mxbai-embed-large reports capabilities=["embedding"] → excluded."""
        mock_get.return_value = self._make_tags_response(
            [
                {"name": "llama3.2:latest"},
                {"name": "mxbai-embed-large:latest"},
            ]
        )
        mock_post.side_effect = [
            self._make_show_response(["completion"]),   # llama3.2
            self._make_show_response(["embedding"]),    # mxbai-embed-large → excluded
        ]
        provider = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "mxbai-embed-large:latest" not in ids

    def test_all_minilm_embedding_model_is_excluded(self, mock_get, mock_post):
        """all-minilm reports capabilities=["embedding"] → excluded."""
        mock_get.return_value = self._make_tags_response(
            [
                {"name": "llama3.2:latest"},
                {"name": "all-minilm:l6-v2"},
            ]
        )
        mock_post.side_effect = [
            self._make_show_response(["completion"]),   # llama3.2
            self._make_show_response(["embedding"]),    # all-minilm → excluded
        ]
        provider = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "all-minilm:l6-v2" not in ids

    def test_model_without_capability_metadata_is_included(self, mock_get, mock_post):
        """/api/show returns no capabilities field → model is included with compatibility=unknown."""
        mock_get.return_value = self._make_tags_response(
            [{"name": "unknown-model:latest"}]
        )
        mock_post.return_value = self._make_show_response(None)  # no capabilities key
        provider = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")
        models = provider.list_models()
        assert len(models) == 1
        assert models[0]["id"] == "unknown-model:latest"
        assert models[0]["compatibility"] == "unknown"

    def test_size_and_modified_at_preserved(self, mock_get, mock_post):
        mock_get.return_value = self._make_tags_response(
            [{"name": "llama3.2:latest", "size": 2000000, "modified_at": "2026-11-24T10:00:00Z"}]
        )
        mock_post.return_value = self._make_show_response(["completion"])
        provider = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")
        models = provider.list_models()
        assert models[0]["size"] == 2000000
        assert models[0]["modified_at"] == "2026-11-24T10:00:00Z"

    def test_empty_list_returns_empty(self, mock_get, mock_post):
        mock_get.return_value = self._make_tags_response([])
        provider = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")
        assert provider.list_models() == []
        mock_post.assert_not_called()

    def test_api_failure_raises_runtime_error(self, mock_get, mock_post):
        mock_get.side_effect = httpx.ConnectError("Connection failed")
        provider = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")
        with pytest.raises(RuntimeError, match="Unable to connect"):
            provider.list_models()

    def test_http_error_raises_runtime_error(self, mock_get, mock_post):
        mock_resp = MagicMock()
        mock_resp.status_code = 404
        mock_get.side_effect = httpx.HTTPStatusError(
            "Not Found", request=MagicMock(), response=mock_resp
        )
        provider = OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")
        with pytest.raises(RuntimeError, match="404"):
            provider.list_models()


# ══════════════════════════════════════════════════════════════════════════════
# CUSTOM
# ══════════════════════════════════════════════════════════════════════════════


class TestCustomFiltering:
    """Custom provider filters by object field and non-chat segments; flags unknown capability.

    CustomProvider.__init__ calls validate_provider_url which does live DNS
    resolution.  All tests in this class patch it to return the URL unchanged
    so no network access is needed during construction.
    """

    BASE_URL = "https://example.com/v1"
    _URL_SECURITY_PATH = "app.services.llm.providers.custom.validate_provider_url"
    _HTTPX_PATH = "app.services.llm.providers.custom.httpx.get"

    def _make_provider(self, api_key="test-key"):
        """Construct a CustomProvider with URL validation bypassed."""
        with patch(self._URL_SECURITY_PATH, return_value=self.BASE_URL):
            return CustomProvider(api_key=api_key, model="test-model", base_url=self.BASE_URL)

    def _mock_response(self, models: list[dict]) -> MagicMock:
        resp = MagicMock()
        resp.json.return_value = {"data": models}
        return resp

    def test_model_object_type_included_capability_confirmed(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [{"id": "meta-llama-3.1-8b", "object": "model"}]
        )):
            models = provider.list_models()
        assert len(models) == 1
        assert models[0]["id"] == "meta-llama-3.1-8b"
        # object == "model" → capability confirmed
        assert models[0]["compatibility"] == "compatible"
        assert models[0]["json_mode"] is True

    def test_model_without_object_field_flagged_as_unknown(self):
        """Models with no object field are included but flagged capability unknown."""
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [{"id": "some-model"}]
        )):
            models = provider.list_models()
        assert len(models) == 1
        assert models[0]["compatibility"] == "unknown"
        assert models[0]["json_mode"] is None

    def test_non_model_object_is_excluded(self):
        """Items with object != 'model' (e.g. 'list', 'file') are excluded."""
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [
                {"id": "chat-model", "object": "model"},
                {"id": "some-list-object", "object": "list"},
            ]
        )):
            models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "some-list-object" not in ids
        assert "chat-model" in ids

    def test_embedding_model_is_excluded(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [
                {"id": "chat-model", "object": "model"},
                {"id": "text-embedding-3-small", "object": "model"},
            ]
        )):
            models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "text-embedding-3-small" not in ids
        assert "chat-model" in ids

    def test_tts_model_is_excluded(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [
                {"id": "chat-model", "object": "model"},
                {"id": "tts-custom", "object": "model"},
            ]
        )):
            models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "tts-custom" not in ids

    def test_whisper_audio_model_is_excluded(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [
                {"id": "chat-model", "object": "model"},
                {"id": "whisper-large-v3", "object": "model"},
            ]
        )):
            models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "whisper-large-v3" not in ids

    def test_reranker_model_is_excluded(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [
                {"id": "chat-model", "object": "model"},
                {"id": "bge-reranker-v2", "object": "model"},
            ]
        )):
            models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "bge-reranker-v2" not in ids

    def test_no_api_key_excludes_auth_header(self):
        with patch(self._URL_SECURITY_PATH, return_value=self.BASE_URL):
            provider = CustomProvider(api_key=None, model="open-model", base_url=self.BASE_URL)

        captured_headers = {}

        def mock_get(url, headers, timeout, follow_redirects):
            captured_headers.update(headers)
            resp = MagicMock()
            resp.json.return_value = {"data": [{"id": "open-model", "object": "model"}]}
            return resp

        with patch(self._HTTPX_PATH, side_effect=mock_get):
            models = provider.list_models()

        assert "Authorization" not in captured_headers
        assert len(models) == 1

    def test_name_field_used_when_available(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [{"id": "chat-model", "name": "Chat Model Display", "object": "model"}]
        )):
            models = provider.list_models()
        assert models[0]["name"] == "Chat Model Display"

    def test_empty_list_returns_empty(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response([])):
            assert provider.list_models() == []

    def test_api_failure_raises_runtime_error(self):
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, side_effect=httpx.ConnectError("Connection failed")):
            with pytest.raises(RuntimeError, match="Could not connect"):
                provider.list_models()

    def test_http_error_raises_runtime_error(self):
        provider = self._make_provider()
        mock_req = httpx.Request("GET", self.BASE_URL + "/models")
        mock_resp = httpx.Response(403, request=mock_req)
        with patch(self._HTTPX_PATH, side_effect=httpx.HTTPStatusError(
            "Forbidden", request=mock_req, response=mock_resp
        )):
            with pytest.raises(RuntimeError, match="rejected"):
                provider.list_models()

    # ── Regression tests for review findings ─────────────────────────────────

    def test_multimodal_image_chat_model_is_included(self):
        """meta-llama-3.2-11b-image-text is a multimodal chat model, not image-only.

        Before the fix, 'image' in _NON_CHAT_SEGMENTS would exclude it (false negative).
        After removing 'image', it passes through correctly.
        """
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [{"id": "meta-llama-3.2-11b-image-text", "object": "model"}]
        )):
            models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "meta-llama-3.2-11b-image-text" in ids

    def test_dall_e_still_excluded_after_image_removal(self):
        """dall-e-3 must still be excluded even though 'image' was removed.

        It is covered by the 'dall-e' segment.
        """
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [
                {"id": "chat-model", "object": "model"},
                {"id": "dall-e-3", "object": "model"},
            ]
        )):
            models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "dall-e-3" not in ids
        assert "chat-model" in ids

    def test_vision_only_model_still_excluded(self):
        """The specific 'vision-only' segment must remain effective."""
        provider = self._make_provider()
        with patch(self._HTTPX_PATH, return_value=self._mock_response(
            [
                {"id": "chat-model", "object": "model"},
                {"id": "some-vision-only-pipeline", "object": "model"},
            ]
        )):
            models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "some-vision-only-pipeline" not in ids
        assert "chat-model" in ids

    def test_capability_unknown_not_in_model_dict_when_object_present(self):
        """When object=='model', _classify returns compatibility='compatible'.
        When object is absent, _classify returns compatibility='unknown'.
        The internal _capability_confirmed flag must be stripped by list_models().
        """
        provider = self._make_provider()
        # _classify is a classmethod; call it directly.
        result = CustomProvider._classify({"id": "some-model", "object": "model"})
        assert result is not None
        # object == "model" → capability confirmed → compatible
        assert result["compatibility"] == "compatible"
        assert result["json_mode"] is True
        # Internal helper flag present at _classify level, stripped by list_models
        assert result.get("_capability_confirmed") is True

        result_no_obj = CustomProvider._classify({"id": "other-model"})
        assert result_no_obj is not None
        assert result_no_obj["compatibility"] == "unknown"
        assert result_no_obj["json_mode"] is None
        assert result_no_obj.get("_capability_confirmed") is False


# ══════════════════════════════════════════════════════════════════════════════
# REGRESSION — OPENAI prefix / segment fixes
# ══════════════════════════════════════════════════════════════════════════════


@patch("app.services.llm.providers.openai.httpx.get")
class TestOpenAIRegressions:
    """Regression tests for the prefix/segment review fixes."""

    def _make_response(self, models: list[dict]) -> MagicMock:
        resp = MagicMock()
        resp.json.return_value = {"data": models}
        return resp

    def test_gpt_instruct_variant_is_now_included(self, mock_get):
        """A hypothetical gpt-4-instruct should now pass through.

        Before fix: blocked by 'instruct' in _NON_CHAT_SEGMENTS (false negative).
        After fix: 'instruct' removed; model passes prefix check on 'gpt-'.
        """
        mock_get.return_value = self._make_response(
            [{"id": "gpt-4-instruct"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "gpt-4-instruct" in ids

    def test_gpt_ada_variant_is_now_included(self, mock_get):
        """A hypothetical gpt-4-ada should now pass through.

        Before fix: blocked by 'ada' in _NON_CHAT_SEGMENTS (false negative).
        After fix: 'ada' removed; model passes prefix check on 'gpt-'.
        Note: text-embedding-ada-002 is still blocked by 'text-embedding'.
        """
        mock_get.return_value = self._make_response(
            [{"id": "gpt-4-ada"}, {"id": "text-embedding-ada-002"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "gpt-4-ada" in ids
        assert "text-embedding-ada-002" not in ids  # still blocked by text-embedding

    def test_bare_o1_model_is_included(self, mock_get):
        """Bare 'o1' (no dash suffix) must be in EXACT_CHAT_IDS and pass."""
        mock_get.return_value = self._make_response([{"id": "o1"}])
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "o1" in ids

    def test_bare_o3_model_is_included(self, mock_get):
        """Bare 'o3' is a real OpenAI model and must be included."""
        mock_get.return_value = self._make_response([{"id": "o3"}])
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "o3" in ids

    def test_bare_o4_model_is_included(self, mock_get):
        """Bare 'o4' should be included via EXACT_CHAT_IDS."""
        mock_get.return_value = self._make_response([{"id": "o4"}])
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "o4" in ids

    def test_o1_dash_prefix_model_is_included(self, mock_get):
        """o1-mini and o1-preview pass via the 'o1-' prefix."""
        mock_get.return_value = self._make_response(
            [{"id": "o1-mini"}, {"id": "o1-preview"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "o1-mini" in ids
        assert "o1-preview" in ids

    def test_o10_hypothetical_not_included(self, mock_get):
        """A hypothetical 'o10-something' must NOT match the 'o1-' prefix.

        Before fix: startswith('o1') would include 'o10-something' (false positive).
        After fix: prefix is 'o1-' so 'o10-' does not match; and 'o10' is not
        in EXACT_CHAT_IDS, so it is correctly excluded.
        """
        mock_get.return_value = self._make_response([{"id": "o10-something"}])
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "o10-something" not in ids

    def test_o3d_hypothetical_not_included(self, mock_get):
        """A hypothetical 'o3d-something' must NOT match the 'o3-' prefix."""
        mock_get.return_value = self._make_response([{"id": "o3d-something"}])
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "o3d-something" not in ids

    def test_legacy_text_davinci_instruct_still_excluded(self, mock_get):
        """text-davinci-instruct must still be blocked (via 'davinci' segment)."""
        mock_get.return_value = self._make_response(
            [{"id": "gpt-4o"}, {"id": "text-davinci-instruct"}]
        )
        provider = OpenAIProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "text-davinci-instruct" not in ids
        assert "gpt-4o" in ids


# ══════════════════════════════════════════════════════════════════════════════
# REGRESSION — GROQ vision models
# ══════════════════════════════════════════════════════════════════════════════


@patch("app.services.llm.providers.groq.httpx.get")
class TestGroqRegressions:
    """Regression tests for the Groq 'vision' false-negative fix."""

    def _make_response(self, models: list[dict]) -> MagicMock:
        resp = MagicMock()
        resp.json.return_value = {"data": models}
        return resp

    def test_vision_model_is_now_included(self, mock_get):
        """llama-3.2-11b-vision-preview is a multimodal chat model on Groq.

        Before fix: excluded by 'vision' in _NON_CHAT_SEGMENTS (false negative).
        After fix: 'vision' removed; active vision models pass through.
        """
        mock_get.return_value = self._make_response(
            [
                {"id": "llama-3.3-70b-versatile", "active": True},
                {"id": "llama-3.2-11b-vision-preview", "active": True},
            ]
        )
        provider = GroqProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "llama-3.2-11b-vision-preview" in ids
        assert "llama-3.3-70b-versatile" in ids

    def test_inactive_vision_model_still_excluded(self, mock_get):
        """An inactive vision model must still be excluded by active=False."""
        mock_get.return_value = self._make_response(
            [{"id": "llama-3.2-11b-vision-preview", "active": False}]
        )
        provider = GroqProvider(api_key="test-key")
        models = provider.list_models()
        assert models == []

    def test_whisper_still_excluded_after_vision_removal(self, mock_get):
        """whisper is still excluded; only 'vision' was removed from the set."""
        mock_get.return_value = self._make_response(
            [
                {"id": "llama-3.3-70b-versatile", "active": True},
                {"id": "whisper-large-v3", "active": True},
            ]
        )
        provider = GroqProvider(api_key="test-key")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "whisper-large-v3" not in ids
        assert "llama-3.3-70b-versatile" in ids


# ══════════════════════════════════════════════════════════════════════════════
# REGRESSION — ANTHROPIC deprecated segment simplification
# ══════════════════════════════════════════════════════════════════════════════


@patch("app.services.llm.providers.anthropic.httpx.get")
class TestAnthropicRegressions:
    """Regression tests for the Anthropic deprecated-segment simplification."""

    def _make_response(self, models: list[dict]) -> MagicMock:
        resp = MagicMock()
        resp.json.return_value = {"data": models}
        return resp

    def test_bare_claude_2_is_now_excluded(self, mock_get):
        """Bare 'claude-2' (no .0 or .1 suffix) was previously not covered.

        Before fix: neither 'claude-2.0' nor 'claude-2.1' matches 'claude-2'
        as a substring (they are equal-length variants), so bare 'claude-2'
        would slip through.  After simplifying to 'claude-2', all three are
        caught as substrings.
        """
        mock_get.return_value = self._make_response(
            [
                {"id": "claude-opus-4-5", "display_name": "Claude Opus 4.5", "type": "model"},
                {"id": "claude-2", "display_name": "Claude 2", "type": "model"},
            ]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "claude-2" not in ids
        assert "claude-opus-4-5" in ids

    def test_claude_2_0_still_excluded_after_simplification(self, mock_get):
        """claude-2.0 must still be excluded — 'claude-2' subsumes 'claude-2.0'."""
        mock_get.return_value = self._make_response(
            [
                {"id": "claude-opus-4-5", "type": "model"},
                {"id": "claude-2.0", "type": "model"},
            ]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "claude-2.0" not in ids
        assert "claude-opus-4-5" in ids

    def test_claude_2_1_still_excluded_after_simplification(self, mock_get):
        """claude-2.1 must still be excluded — 'claude-2' subsumes 'claude-2.1'."""
        mock_get.return_value = self._make_response(
            [
                {"id": "claude-opus-4-5", "type": "model"},
                {"id": "claude-2.1", "type": "model"},
            ]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-opus-4-5")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "claude-2.1" not in ids
        assert "claude-opus-4-5" in ids

    def test_claude_3_haiku_not_excluded_by_claude_2_segment(self, mock_get):
        """claude-3-5-haiku does NOT contain 'claude-2', so it must not be excluded."""
        mock_get.return_value = self._make_response(
            [{"id": "claude-3-5-haiku-latest", "display_name": "Claude 3.5 Haiku", "type": "model"}]
        )
        provider = AnthropicProvider(api_key="test-key", model="claude-3-5-haiku-latest")
        models = provider.list_models()
        ids = [m["id"] for m in models]
        assert "claude-3-5-haiku-latest" in ids
