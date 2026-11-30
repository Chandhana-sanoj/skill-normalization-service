import logging

from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Query
from app.core.security import get_current_user
from app.core.super_admin_security import get_current_super_admin
from app.core.config import GROQ_API_KEY, GROQ_DEFAULT_MODEL
from app.repositories.llm_config_repository import LLMConfigRepository
from app.services.llm.factory import get_llm_provider
from app.services.llm.verification import verify_provider
from app.services.llm.encryption import encrypt_api_key, decrypt_api_key
from app.repositories.organization_repository import OrganizationRepository

_logger = logging.getLogger(__name__)

org_router = APIRouter(
    prefix="/api/v1/llm",
    tags=["LLM Configuration"],
)

super_admin_router = APIRouter(
    prefix="/api/v1/super-admin/llm",
    tags=["Super Admin - LLM Configuration"],
    dependencies=[Depends(get_current_super_admin)],
)


def require_org_admin(current_user: dict) -> None:
    if current_user.get("role") != "org_admin":
        raise HTTPException(
            status_code=403,
            detail="Only organization admins can manage LLM configuration",
        )

# Maps verification status codes to clean, user-facing messages shown when
# Save is attempted without a prior successful Verify (the backend always
# re-verifies on save, so the admin sees this if the connection fails).
_VERIFICATION_MESSAGES: dict[str, str] = {
    "invalid":        "Check your API key and try again.",
    "rate_limited":   "Too many requests. Please try again later.",
    "timeout":        "The provider took too long to respond. Try again.",
    "unavailable":    "Unable to connect to the provider.",
    "unable_to_verify": "Provider verification could not be completed. Try again.",
}

def _verification_error_message(verification: dict) -> str:
    """Return a clean, human-readable error string for a failed verification result.

    Never exposes API keys, stack traces or raw provider responses.
    The ``message`` field from verify_provider() is already sanitised; we use it
    as the primary text and prefix it with an action hint from the status code.
    """
    status = verification.get("status", "unable_to_verify")
    base = _VERIFICATION_MESSAGES.get(status, "Provider verification failed.")
    provider_msg = verification.get("message", "")
    if provider_msg and provider_msg != base:
        return f"{base} ({provider_msg})"
    return base

def resolve_provider_credentials(payload, previous):
    """Resolve credentials without reusing keys across providers or endpoints."""

    provider = payload.provider.strip().lower()

    # Ollama does not use or store API keys.
    if provider == "ollama":
        return None, None

    supplied_key = payload.api_key.strip() if payload.api_key else None

    if supplied_key:
        return supplied_key, encrypt_api_key(supplied_key)

    # Reuse an existing key only for the same provider.
    can_reuse_key = (
        previous is not None
        and previous.get("provider") == provider
        and previous.get("api_key_encrypted")
    )

    # Custom provider keys belong to a specific endpoint.
    if can_reuse_key and provider == "custom":
        old_url = (previous.get("base_url") or "").rstrip("/")
        new_url = (payload.base_url or "").rstrip("/")
        can_reuse_key = old_url == new_url

    if can_reuse_key:
        encrypted_key = previous["api_key_encrypted"]
        return decrypt_api_key(encrypted_key), encrypted_key

    return None, None


# ── Pydantic models ──────────────────────────────────────────────────────────

class LLMConfigRequest(BaseModel):
    provider: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    api_key: str | None = None
    base_url: str | None = None
    reason: str | None = Field(default=None, max_length=500)


class LLMVerifyRequest(BaseModel):
    provider: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    api_key: str | None = None
    base_url: str | None = None


class LLMModelsRequest(BaseModel):
    """Request body for model discovery.

    api_key and base_url are optional — omitting them triggers
    system-default credential reuse for providers that support it (Groq).
    """
    provider: str = Field(..., min_length=1)
    api_key: str | None = None
    base_url: str | None = None


# ═════════════════════════════════════════════════════════════════════════════
# SYSTEM DEFAULT
# ═════════════════════════════════════════════════════════════════════════════

@org_router.get("/system-default")
def get_system_default(
    current_user: dict = Depends(get_current_user),
):
    """Return the system-default LLM provider and model.

    The API key is never returned.
    """
    require_org_admin(current_user)
    return {
        "provider": "groq",
        "model": GROQ_DEFAULT_MODEL,
    }


@super_admin_router.get("/system-default")
def get_system_default_sa(
    admin: dict = Depends(get_current_super_admin),
):
    """Return the system-default LLM provider and model (Super Admin)."""
    return {
        "provider": "groq",
        "model": GROQ_DEFAULT_MODEL,
    }


# ═════════════════════════════════════════════════════════════════════════════
# VERIFY
# ═════════════════════════════════════════════════════════════════════════════

@org_router.post("/verify")
def verify_org_llm_config(
    payload: LLMVerifyRequest,
    current_user: dict = Depends(get_current_user),
):
    require_org_admin(current_user)

    result = verify_provider(
        provider=payload.provider,
        api_key=payload.api_key,
        model=payload.model,
        base_url=payload.base_url,
    )

    return result


@super_admin_router.post("/{organization_id}/verify")
def verify_super_admin_llm_config(
    organization_id: int,
    payload: LLMVerifyRequest,
    admin: dict = Depends(get_current_super_admin),
):
    if not OrganizationRepository().is_active(organization_id):
        raise HTTPException(
            status_code=404,
            detail="Organization not found or inactive.",
        )
    result = verify_provider(
        provider=payload.provider,
        api_key=payload.api_key,
        model=payload.model,
        base_url=payload.base_url,
    )

    return result


# ═════════════════════════════════════════════════════════════════════════════
# MODEL DISCOVERY
# ═════════════════════════════════════════════════════════════════════════════

def _discover_models(
    provider: str,
    api_key: str | None,
    base_url: str | None,
    org_config: dict | None,
) -> list[dict]:
    """Instantiate the provider and call list_models().

    For Groq with no supplied api_key:
    - If the org has a saved Groq config, decrypt and reuse its key.
    - Otherwise fall back to the system GROQ_API_KEY env var.

    API keys are never returned to the caller.
    """
    provider = provider.strip().lower()

    resolved_key = api_key.strip() if api_key else None

    if not resolved_key:
        if provider == "groq":
            # Try to reuse org's saved Groq key; fall back to system key.
            if org_config and org_config.get("provider") == "groq" and org_config.get("api_key_encrypted"):
                resolved_key = decrypt_api_key(org_config["api_key_encrypted"])
            else:
                resolved_key = GROQ_API_KEY
        elif provider in {"openai", "gemini", "anthropic"}:
            # For other keyed providers the caller must supply an api_key.
            if org_config and org_config.get("provider") == provider and org_config.get("api_key_encrypted"):
                resolved_key = decrypt_api_key(org_config["api_key_encrypted"])

    try:
        llm = get_llm_provider(
            provider=provider,
            api_key=resolved_key,
            model=None,  # list_models does not use the model field
            base_url=base_url,
        )
        # Allowlist of fields returned to callers.
        # Internal implementation fields (e.g. _capability_confirmed) are stripped.
        # All ModelInfo public fields are allowed; api_key must never appear.
        _PUBLIC_FIELDS = {
            "id", "name", "provider",
            "lifecycle", "deprecated_at",
            "compatibility", "json_mode",
            "recommended",
            "size", "modified_at",          # Ollama extras
        }
        raw = llm.list_models()
        return [{k: v for k, v in m.items() if k in _PUBLIC_FIELDS} for m in raw]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc))
    except Exception:
        _logger.exception("Unexpected error during model discovery")
        raise HTTPException(status_code=502, detail="Model discovery failed.")


@org_router.post("/models")
def list_org_llm_models(
    payload: LLMModelsRequest,
    current_user: dict = Depends(get_current_user),
):
    """Discover available models for the given provider.

    If the organization already has a saved configuration for this provider,
    its encrypted key is reused automatically.  For the system-default Groq
    provider, the backend GROQ_API_KEY is used without exposing it.
    """
    require_org_admin(current_user)

    org_config = LLMConfigRepository().get_by_organization(current_user["organization_id"])

    models = _discover_models(
        provider=payload.provider,
        api_key=payload.api_key,
        base_url=payload.base_url,
        org_config=org_config,
    )

    return {"models": models, "provider": payload.provider.strip().lower()}


@super_admin_router.post("/{organization_id}/models")
def list_sa_llm_models(
    organization_id: int,
    payload: LLMModelsRequest,
    admin: dict = Depends(get_current_super_admin),
):
    """Discover available models for the given provider (Super Admin)."""
    if not OrganizationRepository().is_active(organization_id):
        raise HTTPException(
            status_code=404,
            detail="Organization not found or inactive.",
        )

    org_config = LLMConfigRepository().get_by_organization(organization_id)

    models = _discover_models(
        provider=payload.provider,
        api_key=payload.api_key,
        base_url=payload.base_url,
        org_config=org_config,
    )

    return {"models": models, "provider": payload.provider.strip().lower()}


# ═════════════════════════════════════════════════════════════════════════════
# GET CONFIG
# ═════════════════════════════════════════════════════════════════════════════

@org_router.get("/config")
def get_org_llm_config(
    current_user: dict = Depends(get_current_user),
):
    require_org_admin(current_user)

    config = LLMConfigRepository().get_by_organization(
        current_user["organization_id"]
    )

    if not config:
        return {
            "configured": False,
            "config": None,
            "system_default": {"provider": "groq", "model": GROQ_DEFAULT_MODEL},
        }

    return {
        "configured": True,
        "config": {
            "provider": config["provider"],
            "model": config["model"],
            "base_url": config["base_url"],
            "verification_status": config["verification_status"],
            "is_enabled": config["is_enabled"],
            "verified_at": config["verified_at"],
            "updated_at": config["updated_at"],
            "has_api_key": bool(config["api_key_encrypted"]),
        },
        "system_default": {"provider": "groq", "model": GROQ_DEFAULT_MODEL},
    }


@super_admin_router.get("/{organization_id}/config")
def get_super_admin_llm_config(
    organization_id: int,
    admin: dict = Depends(get_current_super_admin),
):
    if not OrganizationRepository().is_active(organization_id):
        raise HTTPException(
            status_code=404,
            detail="Organization not found or inactive.",
        )
    config = LLMConfigRepository().get_by_organization(organization_id)

    if not config:
        return {
            "configured": False,
            "config": None,
            "system_default": {"provider": "groq", "model": GROQ_DEFAULT_MODEL},
        }

    return {
        "configured": True,
        "config": {
            "provider": config["provider"],
            "model": config["model"],
            "base_url": config["base_url"],
            "verification_status": config["verification_status"],
            "is_enabled": config["is_enabled"],
            "verified_at": config["verified_at"],
            "updated_at": config["updated_at"],
            "has_api_key": bool(config["api_key_encrypted"]),
        },
        "system_default": {"provider": "groq", "model": GROQ_DEFAULT_MODEL},
    }


# ═════════════════════════════════════════════════════════════════════════════
# SAVE CONFIG (PUT)
# ═════════════════════════════════════════════════════════════════════════════

@org_router.put("/config")
def save_org_llm_config(
    payload: LLMConfigRequest,
    current_user: dict = Depends(get_current_user),
):
    require_org_admin(current_user)

    repository = LLMConfigRepository()
    organization_id = current_user["organization_id"]

    previous = repository.get_by_organization(organization_id)

    api_key, encrypted_key = resolve_provider_credentials(payload, previous)

    provider = payload.provider.strip().lower()
    model = payload.model.strip()

    if provider not in {"ollama", "custom"} and not api_key:
        raise HTTPException(
            status_code=400,
            detail="An API key is required for this provider.",
        )

    verification = verify_provider(
        provider=provider,
        api_key=api_key,
        model=model,
        base_url=payload.base_url,
    )

    if verification["status"] != "verified":
        raise HTTPException(
            status_code=400,
            detail=_verification_error_message(verification),
        )

    safe_config = {
        "provider": provider,
        "model": model,
        "base_url": payload.base_url,
        "verification_status": "verified",
        "is_enabled": True,
    }

    previous_config = None
    if previous:
        previous_config = {
            "provider": previous["provider"],
            "model": previous["model"],
            "base_url": previous["base_url"],
            "verification_status": previous["verification_status"],
            "is_enabled": previous["is_enabled"],
        }

    saved = repository.save_with_history(
        organization_id=organization_id,
        provider=provider,
        model=model,
        api_key_encrypted=encrypted_key,
        base_url=payload.base_url,
        verification_status="verified",
        is_enabled=True,
        changed_by_user_id=current_user["user_id"],
        changed_by_role="org_admin",
        previous_config=previous_config,
        new_config=safe_config,
        change_type="create" if not previous else "update",
        reason=payload.reason.strip() if payload.reason and payload.reason.strip() else None,
    )

    return {
        "message": "LLM configuration saved and activated successfully.",
        "config": {
            "provider": saved["provider"],
            "model": saved["model"],
            "base_url": saved["base_url"],
            "verification_status": saved["verification_status"],
            "is_enabled": saved["is_enabled"],
        },
    }


@super_admin_router.put("/{organization_id}/config")
def save_super_admin_llm_config(
    organization_id: int,
    payload: LLMConfigRequest,
    admin: dict = Depends(get_current_super_admin),
):
    organization_repository = OrganizationRepository()

    if not organization_repository.is_active(organization_id):
        raise HTTPException(
            status_code=404,
            detail="Organization not found or inactive.",
        )

    repository = LLMConfigRepository()
    previous = repository.get_by_organization(organization_id)

    api_key, encrypted_key = resolve_provider_credentials(payload, previous)

    provider = payload.provider.strip().lower()
    model = payload.model.strip()

    if provider not in {"ollama", "custom"} and not api_key:
        raise HTTPException(
            status_code=400,
            detail="An API key is required for this provider.",
        )

    verification = verify_provider(
        provider=provider,
        api_key=api_key,
        model=model,
        base_url=payload.base_url,
    )

    if verification["status"] != "verified":
        raise HTTPException(
            status_code=400,
            detail=_verification_error_message(verification),
        )

    safe_config = {
        "provider": provider,
        "model": model,
        "base_url": payload.base_url,
        "verification_status": "verified",
        "is_enabled": True,
    }

    previous_config = None
    if previous:
        previous_config = {
            "provider": previous["provider"],
            "model": previous["model"],
            "base_url": previous["base_url"],
            "verification_status": previous["verification_status"],
            "is_enabled": previous["is_enabled"],
        }

    saved = repository.save_with_history(
        organization_id=organization_id,
        provider=provider,
        model=model,
        api_key_encrypted=encrypted_key,
        base_url=payload.base_url,
        verification_status="verified",
        is_enabled=True,
        changed_by_user_id=admin["admin_id"],
        changed_by_role="super_admin",
        previous_config=previous_config,
        new_config=safe_config,
        change_type="create" if not previous else "update",
        reason=payload.reason.strip() if payload.reason and payload.reason.strip() else None,
    )

    return {
        "message": "LLM configuration saved and activated successfully.",
        "config": {
            "provider": saved["provider"],
            "model": saved["model"],
            "base_url": saved["base_url"],
            "verification_status": saved["verification_status"],
            "is_enabled": saved["is_enabled"],
        },
    }


# ═════════════════════════════════════════════════════════════════════════════
# RESET TO DEFAULT (DELETE)
# ═════════════════════════════════════════════════════════════════════════════

@org_router.delete("/config")
def reset_org_llm_config(
    current_user: dict = Depends(get_current_user),
):
    """Remove the organization's custom LLM configuration.

    After deletion the runtime falls back to the system-default Groq provider.
    The reset is recorded in llm_config_history with change_type='reset_to_default'.
    """
    require_org_admin(current_user)

    organization_id = current_user["organization_id"]
    repository = LLMConfigRepository()

    previous = repository.get_by_organization(organization_id)

    if not previous:
        return {
            "message": "Organization is already using the system default.",
            "system_default": {"provider": "groq", "model": GROQ_DEFAULT_MODEL},
        }

    previous_config = {
        "provider": previous["provider"],
        "model": previous["model"],
        "base_url": previous["base_url"],
        "verification_status": previous["verification_status"],
        "is_enabled": previous["is_enabled"],
    }

    repository.delete_with_history(
        organization_id=organization_id,
        changed_by_user_id=current_user["user_id"],
        changed_by_role="org_admin",
        previous_config=previous_config,
        reason="Org admin reset to system default.",
    )

    return {
        "message": "Custom LLM configuration removed. System default (Groq) is now active.",
        "system_default": {"provider": "groq", "model": GROQ_DEFAULT_MODEL},
    }


@super_admin_router.delete("/{organization_id}/config")
def reset_super_admin_llm_config(
    organization_id: int,
    admin: dict = Depends(get_current_super_admin),
):
    """Remove an organization's custom LLM configuration (Super Admin).

    After deletion the runtime falls back to the system-default Groq provider.
    """
    if not OrganizationRepository().is_active(organization_id):
        raise HTTPException(
            status_code=404,
            detail="Organization not found or inactive.",
        )

    repository = LLMConfigRepository()
    previous = repository.get_by_organization(organization_id)

    if not previous:
        return {
            "message": "Organization is already using the system default.",
            "system_default": {"provider": "groq", "model": GROQ_DEFAULT_MODEL},
        }

    previous_config = {
        "provider": previous["provider"],
        "model": previous["model"],
        "base_url": previous["base_url"],
        "verification_status": previous["verification_status"],
        "is_enabled": previous["is_enabled"],
    }

    repository.delete_with_history(
        organization_id=organization_id,
        changed_by_user_id=admin["admin_id"],
        changed_by_role="super_admin",
        previous_config=previous_config,
        reason="Super admin reset to system default.",
    )

    return {
        "message": "Custom LLM configuration removed. System default (Groq) is now active.",
        "system_default": {"provider": "groq", "model": GROQ_DEFAULT_MODEL},
    }


# ═════════════════════════════════════════════════════════════════════════════
# HISTORY
# ═════════════════════════════════════════════════════════════════════════════

@org_router.get("/history")
def get_org_llm_history(
    limit: int = Query(default=50, ge=1, le=100),
    current_user: dict = Depends(get_current_user),
):
    require_org_admin(current_user)

    history = LLMConfigRepository().get_history(
        organization_id=current_user["organization_id"],
        limit=limit,
    )

    return {
        "total": len(history),
        "history": history,
    }


@super_admin_router.get("/{organization_id}/history")
def get_super_admin_llm_history(
    organization_id: int,
    limit: int = Query(default=50, ge=1, le=100),
    admin: dict = Depends(get_current_super_admin),
):
    if not OrganizationRepository().is_active(organization_id):
        raise HTTPException(
            status_code=404,
            detail="Organization not found or inactive.",
        )

    history = LLMConfigRepository().get_history(
        organization_id=organization_id,
        limit=limit,
    )

    return {
        "total": len(history),
        "history": history,
    }
