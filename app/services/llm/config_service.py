
from app.services.llm.encryption import encrypt_api_key
from app.services.llm.factory import get_llm_provider


SUPPORTED_PROVIDERS = {
    "groq",
    "openai",
    "gemini",
    "anthropic",
    "ollama",
    "custom",
}


def prepare_provider_config(
    provider: str,
    model: str,
    api_key: str | None = None,
    base_url: str | None = None,
) -> dict:
    provider = provider.strip().lower()
    model = model.strip()

    if provider not in SUPPORTED_PROVIDERS:
        raise ValueError("Unsupported LLM provider.")

    if not model:
        raise ValueError("Model name is required.")

    if provider not in {"ollama", "custom"} and not api_key:
        raise ValueError("API key is required.")

    if provider == "custom" and not base_url:
        raise ValueError("Base URL is required for custom providers.")

    encrypted_key = encrypt_api_key(api_key) if api_key else None

    return {
        "provider": provider,
        "model": model,
        "api_key_encrypted": encrypted_key,
        "base_url": base_url,
    }


def create_provider(
    provider: str,
    api_key: str | None,
    model: str,
    base_url: str | None = None,
):
    return get_llm_provider(
        provider=provider,
        api_key=api_key,
        model=model,
        base_url=base_url,
    )
