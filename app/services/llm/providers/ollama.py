import json
import httpx

from app.services.llm.base import BaseLLMProvider
from app.services.llm.validation import validate_suggestion
from app.services.llm.prompts import (
    SKILL_SYSTEM_PROMPT,
    build_skill_user_prompt,
)
from app.services.llm.url_security import validate_provider_url

class OllamaProvider(BaseLLMProvider):
    """Ollama local model provider."""

    def __init__(self, model: str, base_url: str = "http://localhost:11434"):
        if not model or not model.strip():
            raise ValueError("Ollama model is required.")

        self.model = model.strip()
        self.base_url = validate_provider_url(
            base_url,
            allow_ollama_private=True,
        )

    def suggest(self, raw_skill: str) -> dict:
        if not raw_skill or not raw_skill.strip():
            raise ValueError("Skill name cannot be empty.")

        system_prompt = SKILL_SYSTEM_PROMPT

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": build_skill_user_prompt(raw_skill)}
            ],
            "format": "json",
            "stream": False,
            "options": {"temperature": 0}
        }

        try:
            response = httpx.post(
                f"{self.base_url}/api/chat",
                json=payload,
                timeout=60,
                follow_redirects=False,
            )

            response.raise_for_status()
            data = response.json()

            content = data.get("message", {}).get("content")

            if not content:
                raise ValueError("Ollama returned an empty response.")

            result = json.loads(content)

            return validate_suggestion(result)

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Ollama request failed with status {exc.response.status_code}."
            ) from exc

        except httpx.RequestError as exc:
            raise RuntimeError(
                "Unable to connect to the Ollama server."
            ) from exc

        except json.JSONDecodeError as exc:
            raise ValueError(
                "Ollama returned an invalid JSON response."
            ) from exc

    def list_models(self) -> list[dict]:
        """Fetch models installed on the Ollama server."""

        try:
            response = httpx.get(
                f"{self.base_url}/api/tags",
                timeout=30,
                follow_redirects=False,
            )

            response.raise_for_status()
            data = response.json()

            return [
                {
                    "id": model["name"],
                    "name": model["name"],
                    "provider": "ollama",
                    "size": model.get("size"),
                    "modified_at": model.get("modified_at"),
                }
                for model in data.get("models", [])
                if model.get("name")
            ]

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Ollama model discovery failed with HTTP {exc.response.status_code}."
            ) from exc

        except httpx.RequestError as exc:
            raise RuntimeError(
                "Unable to connect to Ollama for model discovery."
            ) from exc

        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                "Ollama returned an invalid model list."
            ) from exc
