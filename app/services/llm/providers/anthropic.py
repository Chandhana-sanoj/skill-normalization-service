
import json
import httpx

from app.services.llm.base import BaseLLMProvider
from app.services.llm.providers.groq import GroqProvider
from app.services.llm.validation import validate_suggestion
from app.services.llm.prompts import (
    SKILL_SYSTEM_PROMPT,
    build_skill_user_prompt,
)
from app.services.llm.validation import validate_suggestion

class AnthropicProvider(BaseLLMProvider):
    """Anthropic Messages API provider."""

    API_URL = "https://api.anthropic.com/v1/messages"
    API_VERSION = "2023-06-01"

    def __init__(self, api_key: str, model: str):
        if not api_key:
            raise ValueError("Anthropic API key is required.")

        if not model:
            raise ValueError("Anthropic model is required.")

        self.api_key = api_key
        self.model = model

    def suggest(self, raw_skill: str) -> dict:
        if not raw_skill or not raw_skill.strip():
            raise ValueError("Skill name cannot be empty.")

        system_prompt = SKILL_SYSTEM_PROMPT

        payload = {
            "model": self.model,
            "max_tokens": 1024,
            "temperature": 0,
            "system": system_prompt,
            "messages": [
                {
                    "role": "user",
                    "content": build_skill_user_prompt(raw_skill)
                }
            ]
        }

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": self.API_VERSION,
            "content-type": "application/json"
        }

        try:
            response = httpx.post(
                self.API_URL,
                headers=headers,
                json=payload,
                timeout=30
            )

            response.raise_for_status()
            data = response.json()

            content = data.get("content", [])

            text_content = next(
                (
                    item.get("text")
                    for item in content
                    if item.get("type") == "text"
                ),
                None
            )

            if not text_content:
                raise ValueError("Anthropic returned an empty response.")

            result = json.loads(text_content)

            return validate_suggestion(result)

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Anthropic API request failed with status {exc.response.status_code}."
            ) from exc

        except httpx.RequestError as exc:
            raise RuntimeError(
                "Unable to connect to Anthropic API."
            ) from exc

        except json.JSONDecodeError as exc:
            raise ValueError(
                "Anthropic returned an invalid JSON response."
            ) from exc


    def list_models(self) -> list[dict]:
        """Fetch available models from Anthropic."""

        try:
            response = httpx.get(
                "https://api.anthropic.com/v1/models",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": self.API_VERSION,
                },
                params={"limit": 1000},
                timeout=30,
            )

            response.raise_for_status()
            data = response.json()

            return [
                {
                    "id": model["id"],
                    "name": model.get("display_name", model["id"]),
                    "provider": "anthropic",
                }
                for model in data.get("data", [])
                if model.get("id")
            ]

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Anthropic model discovery failed with HTTP {exc.response.status_code}."
            ) from exc

        except httpx.RequestError as exc:
            raise RuntimeError(
                "Unable to connect to Anthropic for model discovery."
            ) from exc

        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                "Anthropic returned an invalid model list."
            ) from exc

