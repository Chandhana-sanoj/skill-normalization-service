"""
Unit tests for OllamaProvider.list_models() — capability-based filtering.

The implementation performs two HTTP calls per discovery run:
  1. GET  /api/tags  — returns the list of installed models.
  2. POST /api/show  — called once per model to retrieve its ``capabilities``.

All network calls are intercepted via unittest.mock so no real Ollama server
is required.

Scenario matrix
---------------
A  Chat model  — /api/show returns capabilities=["completion"]
   → included, compatibility="compatible", json_mode=True

B  Embedding-only model — /api/show returns capabilities=["embedding"]
   → excluded entirely

C  Multi-capability model — /api/show returns capabilities=["completion","embedding"]
   → included (completion present), compatibility="compatible"

D  Missing capabilities field — /api/show returns {} (no "capabilities" key)
   → included, compatibility="unknown", json_mode=None

E  capabilities field present but wrong type — /api/show returns
   capabilities="string" (not a list)
   → included, compatibility="unknown", json_mode=None

F  /api/show HTTP error (404 / 500) for one model, others succeed
   → failed model: included with compatibility="unknown"
   → other models: filtered normally

G  /api/show connection error for one model
   → failed model: included with compatibility="unknown"

H  /api/tags connection error
   → RuntimeError("Unable to connect to Ollama for model discovery.")

I  /api/tags HTTP 500
   → RuntimeError("Ollama model discovery failed with HTTP 500.")

J  Empty /api/tags model list → empty result list

K  Lifecycle, size and modified_at metadata are preserved on included models

L  Models with an empty name in /api/tags are skipped
"""

import httpx
import pytest
from unittest.mock import MagicMock, patch, call

from app.services.llm.providers.ollama import OllamaProvider


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _provider() -> OllamaProvider:
    return OllamaProvider(model="llama3.2:latest", base_url="http://localhost:11434")


def _tags_response(models: list[dict]) -> MagicMock:
    """Build a mock httpx GET response for /api/tags."""
    mock = MagicMock()
    mock.raise_for_status.return_value = None
    mock.json.return_value = {"models": models}
    return mock


def _show_response(capabilities) -> MagicMock:
    """Build a mock httpx POST response for /api/show."""
    mock = MagicMock()
    mock.raise_for_status.return_value = None
    body: dict = {}
    if capabilities is not _ABSENT:
        body["capabilities"] = capabilities
    mock.json.return_value = body
    return mock


# Sentinel — used to omit the "capabilities" key from /api/show responses.
_ABSENT = object()


# ---------------------------------------------------------------------------
# A — chat model: capabilities=["completion"]
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_chat_model_included_as_compatible(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "llama3.2:latest", "size": 2_000_000, "modified_at": "2026-11-01T00:00:00Z"},
    ])
    mock_post.return_value = _show_response(["completion"])

    models = _provider().list_models()

    assert len(models) == 1
    m = models[0]
    assert m["id"] == "llama3.2:latest"
    assert m["provider"] == "ollama"
    assert m["lifecycle"] == "available"
    assert m["compatibility"] == "compatible"
    assert m["json_mode"] is True


# ---------------------------------------------------------------------------
# B — embedding-only model: capabilities=["embedding"] → excluded
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_embedding_only_model_excluded(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "nomic-embed-text:latest", "size": 500_000, "modified_at": "2026-10-01T00:00:00Z"},
    ])
    mock_post.return_value = _show_response(["embedding"])

    models = _provider().list_models()

    assert models == []


# ---------------------------------------------------------------------------
# C — model that exposes both completion and embedding → included
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_model_with_completion_and_embedding_capabilities_included(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "phi3:latest", "size": 1_000_000, "modified_at": "2026-11-15T00:00:00Z"},
    ])
    mock_post.return_value = _show_response(["completion", "embedding"])

    models = _provider().list_models()

    assert len(models) == 1
    assert models[0]["compatibility"] == "compatible"
    assert models[0]["json_mode"] is True


# ---------------------------------------------------------------------------
# D — capabilities field absent → unknown (not excluded)
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_missing_capabilities_field_gives_unknown(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "mistral:latest", "size": 3_000_000, "modified_at": "2026-09-01T00:00:00Z"},
    ])
    mock_post.return_value = _show_response(_ABSENT)   # no "capabilities" key

    models = _provider().list_models()

    assert len(models) == 1
    m = models[0]
    assert m["compatibility"] == "unknown"
    assert m["json_mode"] is None


# ---------------------------------------------------------------------------
# E — capabilities present but wrong type (string, not list) → unknown
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_capabilities_wrong_type_gives_unknown(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "gemma2:latest", "size": 4_000_000, "modified_at": "2026-08-01T00:00:00Z"},
    ])
    mock_post.return_value = _show_response("completion")  # string, not list

    models = _provider().list_models()

    assert len(models) == 1
    assert models[0]["compatibility"] == "unknown"
    assert models[0]["json_mode"] is None


# ---------------------------------------------------------------------------
# F — /api/show HTTP error for one model; other model succeeds
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_show_http_error_does_not_crash_discovery(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "broken-model:latest", "size": 100_000, "modified_at": "2026-11-01T00:00:00Z"},
        {"name": "llama3.2:latest",     "size": 2_000_000, "modified_at": "2026-11-01T00:00:00Z"},
    ])

    # First call raises HTTP 404; second call succeeds with completion.
    err_response = MagicMock()
    err_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "404 Not Found",
        request=MagicMock(),
        response=MagicMock(status_code=404),
    )
    ok_response = _show_response(["completion"])
    mock_post.side_effect = [err_response, ok_response]

    models = _provider().list_models()

    # broken-model: show errored → unknown (included)
    # llama3.2:   show succeeded → compatible (included)
    assert len(models) == 2
    ids = {m["id"] for m in models}
    assert "broken-model:latest" in ids
    assert "llama3.2:latest" in ids

    broken = next(m for m in models if m["id"] == "broken-model:latest")
    assert broken["compatibility"] == "unknown"
    assert broken["json_mode"] is None

    good = next(m for m in models if m["id"] == "llama3.2:latest")
    assert good["compatibility"] == "compatible"
    assert good["json_mode"] is True


# ---------------------------------------------------------------------------
# G — /api/show connection error for one model → that model stays unknown
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_show_connection_error_gives_unknown_not_crash(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "unreachable-model:latest", "size": 500_000, "modified_at": "2026-11-01T00:00:00Z"},
    ])
    mock_post.side_effect = httpx.ConnectError("Connection refused")

    models = _provider().list_models()

    assert len(models) == 1
    assert models[0]["compatibility"] == "unknown"


# ---------------------------------------------------------------------------
# H — /api/tags connection error → RuntimeError
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.get")
def test_tags_connection_error_raises_runtime_error(mock_get):
    mock_get.side_effect = httpx.ConnectError("Connection failed")

    with pytest.raises(RuntimeError, match="Unable to connect"):
        _provider().list_models()


# ---------------------------------------------------------------------------
# I — /api/tags HTTP 500 → RuntimeError
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.get")
def test_tags_http_error_raises_runtime_error(mock_get):
    mock_response = MagicMock()
    mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "500 Internal Server Error",
        request=MagicMock(),
        response=MagicMock(status_code=500),
    )
    mock_get.return_value = mock_response

    with pytest.raises(RuntimeError, match="HTTP 500"):
        _provider().list_models()


# ---------------------------------------------------------------------------
# J — empty model list → empty result
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_empty_model_list_returns_empty(mock_get, mock_post):
    mock_get.return_value = _tags_response([])

    models = _provider().list_models()

    assert models == []
    mock_post.assert_not_called()


# ---------------------------------------------------------------------------
# K — lifecycle, size and modified_at are preserved
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_size_and_modified_at_preserved(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "llama3.2:latest", "size": 7_654_321, "modified_at": "2026-11-25T12:34:56Z"},
    ])
    mock_post.return_value = _show_response(["completion"])

    models = _provider().list_models()

    assert len(models) == 1
    m = models[0]
    assert m["lifecycle"] == "available"
    assert m["size"] == 7_654_321
    assert m["modified_at"] == "2026-11-25T12:34:56Z"


# ---------------------------------------------------------------------------
# L — models with empty name in /api/tags are skipped
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_empty_name_model_skipped(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "",              "size": 100},
        {"name": "llama3.2:latest", "size": 2_000_000, "modified_at": "2026-11-01T00:00:00Z"},
    ])
    mock_post.return_value = _show_response(["completion"])

    models = _provider().list_models()

    # Only the named model should appear; /api/show called once (not for empty name).
    assert len(models) == 1
    assert models[0]["id"] == "llama3.2:latest"
    mock_post.assert_called_once()


# ---------------------------------------------------------------------------
# Mixed batch — one compatible, one embedding-only, one unknown
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
@patch("app.services.llm.providers.ollama.httpx.get")
def test_mixed_batch_filtered_correctly(mock_get, mock_post):
    mock_get.return_value = _tags_response([
        {"name": "llama3.2:latest",       "size": 2_000_000, "modified_at": "2026-11-01T00:00:00Z"},
        {"name": "nomic-embed-text:latest","size": 500_000,   "modified_at": "2026-10-01T00:00:00Z"},
        {"name": "phi3:latest",            "size": 1_000_000, "modified_at": "2026-11-15T00:00:00Z"},
    ])
    # llama3.2 → completion, nomic-embed → embedding-only, phi3 → no caps field
    show_responses = [
        _show_response(["completion"]),   # llama3.2
        _show_response(["embedding"]),    # nomic-embed → excluded
        _show_response(_ABSENT),          # phi3 → unknown
    ]
    mock_post.side_effect = show_responses

    models = _provider().list_models()

    # nomic-embed excluded; llama3.2 and phi3 included
    assert len(models) == 2
    ids = {m["id"] for m in models}
    assert "llama3.2:latest" in ids
    assert "phi3:latest" in ids
    assert "nomic-embed-text:latest" not in ids

    llama = next(m for m in models if m["id"] == "llama3.2:latest")
    assert llama["compatibility"] == "compatible"
    assert llama["json_mode"] is True

    phi3 = next(m for m in models if m["id"] == "phi3:latest")
    assert phi3["compatibility"] == "unknown"
    assert phi3["json_mode"] is None


# ---------------------------------------------------------------------------
# _fetch_model_capabilities unit tests (private helper, tested directly)
# ---------------------------------------------------------------------------

@patch("app.services.llm.providers.ollama.httpx.post")
def test_fetch_capabilities_returns_list(mock_post):
    mock_post.return_value = _show_response(["completion", "tools"])
    p = _provider()
    result = p._fetch_model_capabilities("llama3.2:latest")
    assert result == ["completion", "tools"]


@patch("app.services.llm.providers.ollama.httpx.post")
def test_fetch_capabilities_missing_field_returns_none(mock_post):
    mock_post.return_value = _show_response(_ABSENT)
    p = _provider()
    result = p._fetch_model_capabilities("some-model")
    assert result is None


@patch("app.services.llm.providers.ollama.httpx.post")
def test_fetch_capabilities_wrong_type_returns_none(mock_post):
    mock_post.return_value = _show_response(42)   # integer, not list
    p = _provider()
    result = p._fetch_model_capabilities("some-model")
    assert result is None


@patch("app.services.llm.providers.ollama.httpx.post")
def test_fetch_capabilities_http_error_returns_none(mock_post):
    mock_response = MagicMock()
    mock_response.raise_for_status.side_effect = httpx.HTTPStatusError(
        "404", request=MagicMock(), response=MagicMock(status_code=404)
    )
    mock_post.return_value = mock_response
    p = _provider()
    result = p._fetch_model_capabilities("ghost-model")
    assert result is None


@patch("app.services.llm.providers.ollama.httpx.post")
def test_fetch_capabilities_connection_error_returns_none(mock_post):
    mock_post.side_effect = httpx.ConnectError("refused")
    p = _provider()
    result = p._fetch_model_capabilities("offline-model")
    assert result is None


@patch("app.services.llm.providers.ollama.httpx.post")
def test_fetch_capabilities_filters_non_string_items(mock_post):
    # capabilities list may contain non-string values from a buggy server.
    mock_post.return_value = _show_response(["completion", None, 42, "tools"])
    p = _provider()
    result = p._fetch_model_capabilities("weird-model")
    assert result == ["completion", "tools"]
