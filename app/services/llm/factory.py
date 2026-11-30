from app.services.llm.base import BaseLLMProvider
from app.services.llm.providers.groq import GroqProvider
from app.services.llm.providers.openai import OpenAIProvider
from app.services.llm.providers.gemini import GeminiProvider
from app.services.llm.providers.anthropic import AnthropicProvider
from app.services.llm.providers.ollama import OllamaProvider
from app.services.llm.providers.custom import CustomProvider


def get_llm_provider(
    provider: str,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None
) -> BaseLLMProvider:

    provider = provider.strip().lower()

    if provider == "groq":
        return GroqProvider(api_key=api_key, model=model)

    if provider == "openai":
        return OpenAIProvider(
            api_key=api_key,
            model=model or "gpt-4.1-mini",
        )
    if provider == "gemini":
        return GeminiProvider(
            api_key=api_key,
            model=model or "gemini-2.5-flash",
        )
    if provider == "anthropic":
        return AnthropicProvider(
            api_key=api_key,
            model=model,
        )
    if provider == "ollama":
        return OllamaProvider(
            model=model,
            base_url=base_url or "http://localhost:11434",
        )
    if provider == "custom":
        return CustomProvider(
            api_key=api_key,
            model=model,
            base_url=base_url,
        )
    raise ValueError(f"Unsupported LLM provider: {provider}")
