from pydantic import BaseModel, Field
from fastapi import APIRouter, Depends, HTTPException, Query
from app.core.security import get_current_user
from app.core.super_admin_security import get_current_super_admin
from app.repositories.llm_config_repository import LLMConfigRepository
from app.services.llm.verification import verify_provider
from app.services.llm.encryption import encrypt_api_key, decrypt_api_key
from app.repositories.organization_repository import OrganizationRepository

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

class LLMConfigRequest(BaseModel):
    provider: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    api_key: str | None = None
    base_url: str | None = None


class LLMVerifyRequest(BaseModel):
    provider: str = Field(..., min_length=1)
    model: str = Field(..., min_length=1)
    api_key: str | None = None
    base_url: str | None = None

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
    }
@org_router.put("/config")
def save_org_llm_config(
    payload: LLMConfigRequest,
    current_user: dict = Depends(get_current_user),
):
    require_org_admin(current_user)

    repository = LLMConfigRepository()
    organization_id = current_user["organization_id"]

    previous = repository.get_by_organization(organization_id)

    api_key, encrypted_key = resolve_provider_credentials(
        payload,
        previous,
    )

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
            detail={
                "message": "LLM configuration verification failed.",
                "verification": verification,
            },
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

    api_key, encrypted_key = resolve_provider_credentials(
        payload,
        previous,
    )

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
            detail={
                "message": "LLM configuration verification failed.",
                "verification": verification,
            },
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
