
import os

from cryptography.fernet import Fernet, InvalidToken


def get_fernet() -> Fernet:
    encryption_key = os.getenv("LLM_ENCRYPTION_KEY")

    if not encryption_key:
        raise RuntimeError("LLM_ENCRYPTION_KEY is not configured.")

    try:
        return Fernet(encryption_key.encode())
    except (ValueError, TypeError) as exc:
        raise RuntimeError("Invalid LLM encryption key configuration.") from exc


def encrypt_api_key(api_key: str) -> str:
    if not api_key:
        raise ValueError("API key cannot be empty.")

    return get_fernet().encrypt(api_key.encode()).decode()


def decrypt_api_key(encrypted_key: str) -> str:
    try:
        return get_fernet().decrypt(encrypted_key.encode()).decode()
    except (InvalidToken, ValueError) as exc:
        raise RuntimeError("Unable to decrypt stored API key.") from exc
