"""
Skillbase LLM provider verification.

verify_provider() performs a live execution test using a small, deterministic
skill-normalisation prompt.  It is the ONLY place we claim a model is verified —
passing a model list endpoint is NOT sufficient.

Verification flow
─────────────────
1. Instantiate the provider with the supplied credentials.
2. Call suggest("Python") — a minimal, stable test payload.
3. Validate that the response is valid JSON with the required schema fields.
4. Categorise failures into actionable status codes.

Status codes returned
─────────────────────
verified        Real request succeeded; response schema is valid.
invalid         Bad credentials, unsupported model, or bad response schema.
rate_limited    Provider returned HTTP 429.
timeout         Request exceeded the provider's timeout.
unavailable     Provider returned a server-side error (5xx) or is unreachable.
unable_to_verify Unexpected / unclassified failure.

Security
────────
- API keys are never echoed back in the result.
- Error messages are sanitised (no raw HTTP bodies, no key fragments).
"""

import logging

import httpx

from app.services.llm.factory import get_llm_provider

_logger = logging.getLogger(__name__)


def verify_provider(
    provider: str,
    api_key: str | None,
    model: str,
    base_url: str | None = None,
) -> dict:
    """Execute a live Skillbase normalisation test against the given provider.

    Uses ``suggest("Python")`` as a minimal, deterministic test prompt.
    Validates that the response contains exactly the required schema fields.

    Returns a dict with at least:
      status  (str)  — one of the status codes above.
      message (str)  — human-readable description safe for display.
      model   (str)  — echoed model identifier (never the API key).
    """
    # Sanitise provider and model — never include in responses in raw form.
    provider_clean = (provider or "").strip().lower()
    model_clean = (model or "").strip()

    try:
        llm = get_llm_provider(
            provider=provider_clean,
            api_key=api_key,
            model=model_clean,
            base_url=base_url,
        )

        # Small controlled request — same prompt used in production normalization.
        result = llm.suggest("Python")

        required_fields = {"name", "description", "category", "aliases"}

        if not isinstance(result, dict) or not required_fields.issubset(result.keys()):
            return {
                "status": "invalid",
                "message": "Provider returned an unexpected response format.",
                "model": model_clean,
            }

        return {
            "status": "verified",
            "message": "Provider connection and model verification successful.",
            "model": model_clean,
        }

    except ValueError as exc:
        # Configuration errors (bad key format, missing model, etc.)
        # Do not echo the raw exception message in case it contains key fragments.
        _logger.debug("verify_provider ValueError for provider=%s: %s", provider_clean, exc)
        return {
            "status": "invalid",
            "message": "Provider configuration or response is invalid.",
            "model": model_clean,
        }

    except RuntimeError as exc:
        # Classify RuntimeError sub-types raised by provider implementations.
        msg = str(exc).lower()

        if "timed out" in msg or "timeout" in msg:
            return {
                "status": "timeout",
                "message": "The provider did not respond in time. Check the model and try again.",
                "model": model_clean,
            }

        if "429" in msg or "rate limit" in msg or "rate-limit" in msg:
            return {
                "status": "rate_limited",
                "message": "The provider is rate-limiting this account. Wait and try again.",
                "model": model_clean,
            }

        if any(code in msg for code in ("401", "403", "unauthorized", "forbidden", "invalid key")):
            return {
                "status": "invalid",
                "message": "Authentication failed. Check that the API key is correct.",
                "model": model_clean,
            }

        if any(code in msg for code in ("404", "not found", "no such model", "model not found")):
            return {
                "status": "invalid",
                "message": "Model not found. Check that the model ID is correct for this provider.",
                "model": model_clean,
            }

        _logger.debug("verify_provider RuntimeError for provider=%s: %s", provider_clean, exc)
        return {
            "status": "unavailable",
            "message": "Provider or model is currently unavailable.",
            "model": model_clean,
        }

    except Exception:
        _logger.exception(
            "verify_provider unexpected error for provider=%s model=%s",
            provider_clean, model_clean,
        )
        return {
            "status": "unable_to_verify",
            "message": "Provider verification could not be completed.",
            "model": model_clean,
        }
