"""
Comprehensive unit tests for OpenAIProvider.list_models() — capability-based filtering.

API facts
---------
OpenAI's /v1/models endpoint exposes:
  id            — model identifier (drives all filtering)
  object        — always "model"
  created       — Unix timestamp (not used for filtering)
  owned_by      — "openai", "system", etc. (not used for filtering)
  shutdown_date — string or null (non-null → lifecycle="deprecated")

There is NO capability field in the API response.  Filtering is therefore
done entirely via the well-known ID naming conventions implemented in
_is_chat_model() and _lifecycle_from_model().

Test scenarios
--------------
A  Valid current chat models (gpt-4o, gpt-4.1-mini, o3, o4-mini, chatgpt-*)
B  Newer/less-common valid chat models (gpt-4.1, o3-pro, o3-mini, o1-preview)
C  Multimodal chat models preserved (gpt-4o-audio-preview: chat completions API)
D  Embedding models excluded
E  Audio/speech-only models excluded (whisper, tts)
F  Image-generation models excluded (dall-e)
G  Moderation models excluded
H  Realtime models excluded (gpt-4o-realtime-* uses WebSocket API, not chat/completions)
I  Unknown / unrecognised model IDs excluded (fine-tune IDs, random strings)
J  shutdown_date → lifecycle="deprecated" (official API lifecycle signal)
K  shutdown_date=None → lifecycle determined by name alone
L  Preview naming → lifecycle="preview"
M  shutdown_date takes priority over preview naming
N  Legacy GPT-3 completion models excluded (babbage, davinci, curie)
O  Existing regression cases preserved (o10/o3d false-positive guards, bare o1/o3/o4)
P  Empty model list → empty result
Q  API connection failure → RuntimeError
R  HTTP error → RuntimeError
S  _is_chat_model unit tests (class-method tested directly, no HTTP calls)
T  _lifecycle_from_model unit tests (static-method tested directly)
"""

import httpx
import pytest
from unittest.mock import MagicMock, patch

from app.services.llm.providers.openai import OpenAIProvider


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _provider() -> OpenAIProvider:
    return OpenAIProvider(api_key="test-key")


def _resp(models: list[dict]) -> MagicMock:
    """Build a mock /v1/models GET response."""
    m = MagicMock()
    m.raise_for_status.return_value = None
    m.json.return_value = {"data": models}
    return m


def _model(model_id: str, shutdown_date=None) -> dict:
    """Build a minimal /v1/models entry."""
    entry = {"id": model_id, "object": "model", "owned_by": "openai"}
    if shutdown_date is not None:
        entry["shutdown_date"] = shutdown_date
    return entry


# ---------------------------------------------------------------------------
# A — Valid current chat models
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_4o_included(mock_get):
    mock_get.return_value = _resp([_model("gpt-4o")])
    models = _provider().list_models()
    assert len(models) == 1
    m = models[0]
    assert m["id"] == "gpt-4o"
    assert m["provider"] == "openai"
    assert m["compatibility"] == "compatible"
    assert m["json_mode"] is True


@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_4o_mini_included(mock_get):
    mock_get.return_value = _resp([_model("gpt-4o-mini")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "gpt-4o-mini" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_41_mini_included(mock_get):
    mock_get.return_value = _resp([_model("gpt-4.1-mini")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "gpt-4.1-mini" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_chatgpt_4o_latest_included(mock_get):
    mock_get.return_value = _resp([_model("chatgpt-4o-latest")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "chatgpt-4o-latest" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_o3_mini_included(mock_get):
    mock_get.return_value = _resp([_model("o3-mini")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "o3-mini" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_o4_mini_included(mock_get):
    mock_get.return_value = _resp([_model("o4-mini")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "o4-mini" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_bare_o1_o3_o4_included(mock_get):
    """Bare o1, o3, o4 (no dash suffix) are in EXACT_CHAT_IDS."""
    mock_get.return_value = _resp([_model("o1"), _model("o3"), _model("o4")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "o1" in ids
    assert "o3" in ids
    assert "o4" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_multiple_chat_models_all_returned(mock_get):
    """Full realistic batch — only chat models should come back."""
    mock_get.return_value = _resp([
        _model("gpt-4o"),
        _model("gpt-4o-mini"),
        _model("gpt-4.1-mini"),
        _model("o3-mini"),
        _model("o4-mini"),
        _model("chatgpt-4o-latest"),
        _model("text-embedding-3-small"),   # excluded
        _model("whisper-1"),                 # excluded
        _model("dall-e-3"),                  # excluded
    ])
    models = _provider().list_models()
    ids = [m["id"] for m in models]
    assert "gpt-4o" in ids
    assert "gpt-4.1-mini" in ids
    assert "o3-mini" in ids
    assert "text-embedding-3-small" not in ids
    assert "whisper-1" not in ids
    assert "dall-e-3" not in ids
    assert all(m["provider"] == "openai" for m in models)


# ---------------------------------------------------------------------------
# B — Newer / less common valid chat models
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_41_included(mock_get):
    """gpt-4.1 (bare, no mini/nano suffix) should pass the gpt- prefix."""
    mock_get.return_value = _resp([_model("gpt-4.1")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "gpt-4.1" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_o3_pro_included(mock_get):
    """o3-pro is a high-compute reasoning model — passes o3- prefix."""
    mock_get.return_value = _resp([_model("o3-pro")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "o3-pro" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_o1_preview_included(mock_get):
    """o1-preview passes o1- prefix; lifecycle should be preview."""
    mock_get.return_value = _resp([_model("o1-preview")])
    models = _provider().list_models()
    assert len(models) == 1
    assert models[0]["id"] == "o1-preview"
    assert models[0]["lifecycle"] == "preview"


@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_4_turbo_included(mock_get):
    mock_get.return_value = _resp([_model("gpt-4-turbo")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "gpt-4-turbo" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_4_instruct_variant_included(mock_get):
    """A hypothetical gpt-4-instruct passes (instruct not in NON_CHAT_SEGMENTS)."""
    mock_get.return_value = _resp([_model("gpt-4-instruct")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "gpt-4-instruct" in ids


# ---------------------------------------------------------------------------
# C — Multimodal chat models preserved
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_4o_audio_preview_included(mock_get):
    """gpt-4o-audio-preview uses /v1/chat/completions and supports json_object.

    It is a multimodal chat model (audio I/O + text), not a TTS or Whisper
    model.  'audio' is intentionally NOT in _NON_CHAT_SEGMENTS.
    """
    mock_get.return_value = _resp([_model("gpt-4o-audio-preview")])
    models = _provider().list_models()
    assert len(models) == 1
    m = models[0]
    assert m["id"] == "gpt-4o-audio-preview"
    assert m["compatibility"] == "compatible"
    # audio-preview contains "preview" → lifecycle=preview
    assert m["lifecycle"] == "preview"


@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_4o_vision_snapshot_included(mock_get):
    """Vision-capable gpt-4o snapshots (e.g. gpt-4o-2024-11-20) are valid chat models."""
    mock_get.return_value = _resp([_model("gpt-4o-2024-11-20")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "gpt-4o-2024-11-20" in ids


# ---------------------------------------------------------------------------
# D — Embedding models excluded
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_text_embedding_3_small_excluded(mock_get):
    mock_get.return_value = _resp([_model("gpt-4o"), _model("text-embedding-3-small")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "text-embedding-3-small" not in ids
    assert "gpt-4o" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_text_embedding_3_large_excluded(mock_get):
    mock_get.return_value = _resp([_model("text-embedding-3-large")])
    assert _provider().list_models() == []


@patch("app.services.llm.providers.openai.httpx.get")
def test_text_embedding_ada_002_excluded(mock_get):
    mock_get.return_value = _resp([_model("text-embedding-ada-002")])
    assert _provider().list_models() == []


# ---------------------------------------------------------------------------
# E — Audio / speech-only models excluded
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_whisper_1_excluded(mock_get):
    """whisper-1 is a speech-to-text model, not a chat model."""
    mock_get.return_value = _resp([_model("gpt-4o"), _model("whisper-1")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "whisper-1" not in ids
    assert "gpt-4o" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_tts_1_excluded(mock_get):
    mock_get.return_value = _resp([_model("tts-1")])
    assert _provider().list_models() == []


@patch("app.services.llm.providers.openai.httpx.get")
def test_tts_1_hd_excluded(mock_get):
    mock_get.return_value = _resp([_model("tts-1-hd")])
    assert _provider().list_models() == []


# ---------------------------------------------------------------------------
# F — Image-generation models excluded
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_dall_e_3_excluded(mock_get):
    mock_get.return_value = _resp([_model("gpt-4o"), _model("dall-e-3")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "dall-e-3" not in ids
    assert "gpt-4o" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_dall_e_2_excluded(mock_get):
    mock_get.return_value = _resp([_model("dall-e-2")])
    assert _provider().list_models() == []


# ---------------------------------------------------------------------------
# G — Moderation models excluded
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_omni_moderation_latest_excluded(mock_get):
    mock_get.return_value = _resp([_model("gpt-4o"), _model("omni-moderation-latest")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "omni-moderation-latest" not in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_text_moderation_latest_excluded(mock_get):
    mock_get.return_value = _resp([_model("text-moderation-latest")])
    assert _provider().list_models() == []


# ---------------------------------------------------------------------------
# H — Realtime models excluded
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_4o_realtime_preview_excluded(mock_get):
    """gpt-4o-realtime-preview uses the WebSocket Realtime API, not chat/completions.

    It starts with 'gpt-' but 'realtime' is in _NON_CHAT_SEGMENTS.
    """
    mock_get.return_value = _resp([_model("gpt-4o"), _model("gpt-4o-realtime-preview")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "gpt-4o-realtime-preview" not in ids
    assert "gpt-4o" in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_4o_realtime_latest_excluded(mock_get):
    """Any gpt-4o-realtime-* variant is excluded."""
    mock_get.return_value = _resp([_model("gpt-4o-realtime-latest")])
    assert _provider().list_models() == []


# ---------------------------------------------------------------------------
# I — Unknown / unrecognised model IDs excluded
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_fine_tune_id_excluded(mock_get):
    mock_get.return_value = _resp([_model("gpt-4o"), _model("ft:gpt-4o:my-org:custom:id")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "ft:gpt-4o:my-org:custom:id" not in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_completely_unknown_id_excluded(mock_get):
    mock_get.return_value = _resp([_model("some-unknown-model-xyz")])
    assert _provider().list_models() == []


@patch("app.services.llm.providers.openai.httpx.get")
def test_computer_use_preview_excluded(mock_get):
    """computer-use-preview has no recognised chat prefix → excluded."""
    mock_get.return_value = _resp([_model("computer-use-preview")])
    assert _provider().list_models() == []


# ---------------------------------------------------------------------------
# J — shutdown_date → lifecycle="deprecated"
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_model_with_shutdown_date_has_deprecated_lifecycle(mock_get):
    """Non-null shutdown_date → lifecycle="deprecated" (official API signal)."""
    mock_get.return_value = _resp([
        _model("gpt-4o", shutdown_date=None),
        {
            "id": "gpt-4-0314",
            "object": "model",
            "owned_by": "openai",
            "shutdown_date": "2026-06-06",
        },
    ])
    models = _provider().list_models()
    ids_lifecycle = {m["id"]: m["lifecycle"] for m in models}
    assert ids_lifecycle["gpt-4o"] == "available"
    assert ids_lifecycle["gpt-4-0314"] == "deprecated"


@patch("app.services.llm.providers.openai.httpx.get")
def test_deprecated_model_deprecated_at_field_set(mock_get):
    """deprecated_at should be populated from shutdown_date."""
    mock_get.return_value = _resp([{
        "id": "gpt-4-0314",
        "object": "model",
        "owned_by": "openai",
        "shutdown_date": "2026-06-06",
    }])
    models = _provider().list_models()
    assert len(models) == 1
    assert models[0]["deprecated_at"] == "2026-06-06"


@patch("app.services.llm.providers.openai.httpx.get")
def test_model_without_shutdown_date_field_treated_as_no_eol(mock_get):
    """Models missing the shutdown_date key entirely are treated as no EOL."""
    mock_get.return_value = _resp([{"id": "gpt-4o", "object": "model", "owned_by": "openai"}])
    models = _provider().list_models()
    assert models[0]["lifecycle"] == "available"


# ---------------------------------------------------------------------------
# K — shutdown_date=None → no deprecation
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_explicit_null_shutdown_date_not_deprecated(mock_get):
    """shutdown_date: null in JSON → Python None → not deprecated."""
    mock_get.return_value = _resp([_model("gpt-4o", shutdown_date=None)])
    models = _provider().list_models()
    assert models[0]["lifecycle"] == "available"


# ---------------------------------------------------------------------------
# L — Preview naming → lifecycle="preview"
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_preview_in_id_gives_preview_lifecycle(mock_get):
    mock_get.return_value = _resp([_model("gpt-4-preview")])
    models = _provider().list_models()
    assert models[0]["lifecycle"] == "preview"


@patch("app.services.llm.providers.openai.httpx.get")
def test_beta_in_id_gives_preview_lifecycle(mock_get):
    mock_get.return_value = _resp([_model("gpt-4-beta")])
    models = _provider().list_models()
    assert models[0]["lifecycle"] == "preview"


@patch("app.services.llm.providers.openai.httpx.get")
def test_stable_id_gives_available_lifecycle(mock_get):
    mock_get.return_value = _resp([_model("gpt-4o")])
    models = _provider().list_models()
    assert models[0]["lifecycle"] == "available"


# ---------------------------------------------------------------------------
# M — shutdown_date takes priority over preview naming
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_shutdown_date_overrides_preview_naming(mock_get):
    """A preview model with a shutdown_date should still be deprecated."""
    mock_get.return_value = _resp([{
        "id": "gpt-4-preview-eol",
        "object": "model",
        "owned_by": "openai",
        "shutdown_date": "2025-12-31",
    }])
    models = _provider().list_models()
    assert models[0]["lifecycle"] == "deprecated"


# ---------------------------------------------------------------------------
# N — Legacy GPT-3 completion models excluded
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_babbage_002_excluded(mock_get):
    mock_get.return_value = _resp([_model("gpt-4o"), _model("babbage-002")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "babbage-002" not in ids


@patch("app.services.llm.providers.openai.httpx.get")
def test_davinci_002_excluded(mock_get):
    mock_get.return_value = _resp([_model("davinci-002")])
    assert _provider().list_models() == []


@patch("app.services.llm.providers.openai.httpx.get")
def test_text_davinci_instruct_excluded(mock_get):
    mock_get.return_value = _resp([_model("text-davinci-instruct")])
    assert _provider().list_models() == []


@patch("app.services.llm.providers.openai.httpx.get")
def test_curie_model_excluded(mock_get):
    mock_get.return_value = _resp([_model("text-curie-001")])
    assert _provider().list_models() == []


# ---------------------------------------------------------------------------
# O — Regression: prefix boundary guards
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_o10_prefix_does_not_match_o1_dash(mock_get):
    """o10-something must NOT be matched by the 'o1-' prefix guard."""
    mock_get.return_value = _resp([_model("o10-something")])
    assert _provider().list_models() == []


@patch("app.services.llm.providers.openai.httpx.get")
def test_o3d_prefix_does_not_match_o3_dash(mock_get):
    mock_get.return_value = _resp([_model("o3d-something")])
    assert _provider().list_models() == []


@patch("app.services.llm.providers.openai.httpx.get")
def test_gpt_ada_hypothetical_included(mock_get):
    """A hypothetical gpt-4-ada should pass (ada removed from NON_CHAT_SEGMENTS)."""
    mock_get.return_value = _resp([_model("gpt-4-ada"), _model("text-embedding-ada-002")])
    ids = [m["id"] for m in _provider().list_models()]
    assert "gpt-4-ada" in ids
    assert "text-embedding-ada-002" not in ids


# ---------------------------------------------------------------------------
# P — Empty list
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_empty_model_list_returns_empty(mock_get):
    mock_get.return_value = _resp([])
    assert _provider().list_models() == []


# ---------------------------------------------------------------------------
# Q — Connection failure
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_connection_failure_raises_runtime_error(mock_get):
    mock_get.side_effect = httpx.ConnectError("Connection failed")
    with pytest.raises(RuntimeError, match="Unable to connect"):
        _provider().list_models()


# ---------------------------------------------------------------------------
# R — HTTP error
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.openai.httpx.get")
def test_http_401_raises_runtime_error(mock_get):
    mock_resp = MagicMock()
    mock_resp.status_code = 401
    mock_get.side_effect = httpx.HTTPStatusError(
        "Unauthorized", request=MagicMock(), response=mock_resp
    )
    with pytest.raises(RuntimeError, match="401"):
        _provider().list_models()


@patch("app.services.llm.providers.openai.httpx.get")
def test_http_500_raises_runtime_error(mock_get):
    mock_resp = MagicMock()
    mock_resp.status_code = 500
    mock_get.side_effect = httpx.HTTPStatusError(
        "Internal Server Error", request=MagicMock(), response=mock_resp
    )
    with pytest.raises(RuntimeError, match="500"):
        _provider().list_models()


# ---------------------------------------------------------------------------
# S — _is_chat_model unit tests (no HTTP calls)
# ---------------------------------------------------------------------------

class TestIsChatModel:
    """Direct tests of the _is_chat_model classmethod."""

    def _yes(self, model_id: str) -> None:
        assert OpenAIProvider._is_chat_model(model_id), f"Expected {model_id!r} to be a chat model"

    def _no(self, model_id: str) -> None:
        assert not OpenAIProvider._is_chat_model(model_id), f"Expected {model_id!r} to be excluded"

    # Chat models
    def test_gpt_4o(self):             self._yes("gpt-4o")
    def test_gpt_4o_mini(self):        self._yes("gpt-4o-mini")
    def test_gpt_41_mini(self):        self._yes("gpt-4.1-mini")
    def test_gpt_41(self):             self._yes("gpt-4.1")
    def test_gpt_4_turbo(self):        self._yes("gpt-4-turbo")
    def test_gpt_4_instruct(self):     self._yes("gpt-4-instruct")
    def test_chatgpt_4o(self):         self._yes("chatgpt-4o-latest")
    def test_o1_bare(self):            self._yes("o1")
    def test_o3_bare(self):            self._yes("o3")
    def test_o4_bare(self):            self._yes("o4")
    def test_o1_mini(self):            self._yes("o1-mini")
    def test_o3_mini(self):            self._yes("o3-mini")
    def test_o3_pro(self):             self._yes("o3-pro")
    def test_o4_mini(self):            self._yes("o4-mini")
    def test_gpt_4o_audio_preview(self): self._yes("gpt-4o-audio-preview")

    # Embedding
    def test_text_embedding_3_small(self):  self._no("text-embedding-3-small")
    def test_text_embedding_3_large(self):  self._no("text-embedding-3-large")
    def test_text_embedding_ada_002(self):  self._no("text-embedding-ada-002")

    # Audio/TTS
    def test_whisper_1(self):  self._no("whisper-1")
    def test_tts_1(self):      self._no("tts-1")
    def test_tts_1_hd(self):   self._no("tts-1-hd")

    # Image generation
    def test_dall_e_3(self):  self._no("dall-e-3")
    def test_dall_e_2(self):  self._no("dall-e-2")

    # Moderation
    def test_omni_moderation(self):     self._no("omni-moderation-latest")
    def test_text_moderation(self):     self._no("text-moderation-latest")

    # Realtime
    def test_gpt_4o_realtime_preview(self):  self._no("gpt-4o-realtime-preview")
    def test_gpt_4o_realtime_latest(self):   self._no("gpt-4o-realtime-latest")

    # Legacy
    def test_babbage_002(self):             self._no("babbage-002")
    def test_davinci_002(self):             self._no("davinci-002")
    def test_text_davinci_instruct(self):   self._no("text-davinci-instruct")
    def test_curie(self):                   self._no("text-curie-001")

    # Unknown / fine-tune
    def test_fine_tune_id(self):         self._no("ft:gpt-4o:org:custom:id")
    def test_unknown_model(self):        self._no("some-random-model")
    def test_computer_use_preview(self): self._no("computer-use-preview")

    # Prefix boundary guards
    def test_o10_not_matched(self):   self._no("o10-something")
    def test_o3d_not_matched(self):   self._no("o3d-something")
    def test_o2_not_in_exact(self):   self._no("o2")  # o2 not in EXACT_CHAT_IDS


# ---------------------------------------------------------------------------
# T — _lifecycle_from_model unit tests
# ---------------------------------------------------------------------------

class TestLifecycleFromModel:
    """Direct tests of the _lifecycle_from_model static method."""

    def test_no_shutdown_stable_id(self):
        assert OpenAIProvider._lifecycle_from_model("gpt-4o", None) == "available"

    def test_no_shutdown_preview_id(self):
        assert OpenAIProvider._lifecycle_from_model("gpt-4o-preview", None) == "preview"

    def test_no_shutdown_beta_id(self):
        assert OpenAIProvider._lifecycle_from_model("gpt-4-beta", None) == "preview"

    def test_shutdown_date_gives_deprecated(self):
        assert OpenAIProvider._lifecycle_from_model("gpt-4-0314", "2026-06-06") == "deprecated"

    def test_shutdown_date_overrides_preview(self):
        """shutdown_date must take precedence over preview naming."""
        result = OpenAIProvider._lifecycle_from_model("gpt-4-preview-eol", "2025-12-31")
        assert result == "deprecated"

    def test_explicit_none_shutdown_date(self):
        assert OpenAIProvider._lifecycle_from_model("gpt-4o", None) == "available"
