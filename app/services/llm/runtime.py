
import logging

from app.repositories.llm_config_repository import LLMConfigRepository
from app.services.llm.encryption import decrypt_api_key
from app.services.llm.factory import get_llm_provider

_logger = logging.getLogger(__name__)


class OrganizationLLMService:
    """Loads and initializes the active LLM provider for an organization."""

    def __init__(self):
        self.repository = LLMConfigRepository()

    def get_provider(self, organization_id: int):
        config = self.repository.get_by_organization(organization_id)

        # Use default Groq when the organization has no custom configuration.
        if not config:
            _logger.info(
                "No organization LLM configuration found. "
                "Using default Groq provider."
            )
            return get_llm_provider(provider="groq")

        # Do not use disabled or unverified organization configurations.
        if not config["is_enabled"]:
            _logger.info(
                "Organization LLM configuration is disabled. "
                "No provider will be initialized."
            )
            return None

        if config["verification_status"] != "verified":
            _logger.warning(
                "Organization LLM configuration is not verified. "
                "No provider will be initialized."
            )
            return None

        encrypted_key = config.get("api_key_encrypted")
        api_key = decrypt_api_key(encrypted_key) if encrypted_key else None

        # Do not silently fall back to Groq if this provider fails.
        return get_llm_provider(
            provider=config["provider"],
            api_key=api_key,
            model=config["model"],
            base_url=config.get("base_url"),
        )
