"""
Canonical model status values and the ModelInfo dataclass used across all
six LLM provider list_models() implementations.

Lifecycle status vocabulary
───────────────────────────
available     Provider reports the model; no additional checks done.
preview       Provider explicitly marks the model as preview / experimental.
deprecated    Provider marks the model deprecated (no shutdown date required).
shutdown      Provider reports the model is shut down / offline.
unknown       Lifecycle metadata is absent or insufficient to determine status.

Compatibility status vocabulary
────────────────────────────────
compatible    Provider metadata confirms chat + structured-output support.
incompatible  Provider metadata confirms the model lacks required capabilities.
unknown       Capability cannot be determined from metadata alone.

These two orthogonal dimensions are exposed as separate fields so the
frontend (and future callers) can make fine-grained decisions without
re-implementing provider-specific logic.

Recommended field
─────────────────
Where a provider's API exposes a "recommended" or "default" flag we surface
it as `recommended: bool | None`.  None means the provider does not expose
this information for that model.
"""

from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Literal


# ── Lifecycle status ──────────────────────────────────────────────────────────

LifecycleStatus = Literal[
    "available",    # currently accessible
    "preview",      # preview / experimental — works but may change
    "deprecated",   # provider says deprecated; may still function
    "shutdown",     # provider confirms offline / removed
    "unknown",      # no lifecycle metadata
]

# ── Compatibility status ──────────────────────────────────────────────────────

CompatibilityStatus = Literal[
    "compatible",   # confirmed supports chat + provider-specific JSON mode
    "incompatible", # confirmed does NOT support required operations
    "unknown",      # cannot determine from metadata
]


@dataclass
class ModelInfo:
    """Structured model record returned by every provider's list_models().

    Required fields
    ───────────────
    id          Canonical model identifier used in API calls.
    name        Human-readable display name (falls back to id).
    provider    Lower-case provider slug: groq | openai | gemini | anthropic |
                ollama | custom.

    Lifecycle fields
    ────────────────
    lifecycle   One of the LifecycleStatus literals.
    deprecated_at   ISO-8601 date string when the model will/did reach
                    end-of-life, or None if not disclosed.

    Compatibility fields
    ────────────────────
    compatibility   One of the CompatibilityStatus literals.
    json_mode       Whether the model supports the provider-specific structured-
                    output / JSON mode required by Skillbase's suggest().
                    True  = confirmed supported.
                    False = confirmed unsupported.
                    None  = unknown.

    Display helpers
    ───────────────
    recommended     Provider explicitly marks this as the recommended / default
                    model.  None = provider does not expose this.

    Ollama extras
    ─────────────
    size            Local model size in bytes (Ollama only).
    modified_at     ISO-8601 modification timestamp (Ollama only).
    """

    id: str
    name: str
    provider: str
    lifecycle: LifecycleStatus = "unknown"
    deprecated_at: str | None = None
    compatibility: CompatibilityStatus = "unknown"
    json_mode: bool | None = None
    recommended: bool | None = None
    # Ollama-only extras; None for all other providers
    size: int | None = None
    modified_at: str | None = None

    def to_dict(self) -> dict:
        """Return a plain dict suitable for JSON serialisation."""
        return {k: v for k, v in asdict(self).items() if v is not None or k in _ALWAYS_SERIALISED}


# Fields that must be present in the serialised dict even when their value is None.
_ALWAYS_SERIALISED = {
    "id",
    "name",
    "provider",
    "lifecycle",
    "compatibility",
    "json_mode",
    "recommended",
}
