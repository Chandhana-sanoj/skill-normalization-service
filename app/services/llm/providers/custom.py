import json
import httpx

from app.services.llm.base import BaseLLMProvider
from app.services.llm.validation import validate_suggestion
from app.services.llm.prompts import (
    SKILL_SYSTEM_PROMPT,
    build_skill_user_prompt,
)
from app.services.llm.url_security import validate_provider_url

class CustomProvider(BaseLLMProvider):
    """Custom OpenAI-compatible LLM provider."""

    def __init__(
        self,
        api_key: str | None,
        model: str,
        base_url: str,
    ):
        if not model or not model.strip():
            raise ValueError("Custom provider model is required.")

        self.api_key = api_key
        self.model = model.strip()
        self.base_url = validate_provider_url(base_url)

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
            "temperature": 0,
            "response_format": {"type": "json_object"}
        }

        headers = {
            "Content-Type": "application/json"
        }

        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            response = httpx.post(
                f"{self.base_url}/chat/completions",
                headers=headers,
                json=payload,
                timeout=30,
                follow_redirects=False,
            )

            response.raise_for_status()
            data = response.json()

            content = (
                data.get("choices", [{}])[0]
                .get("message", {})
                .get("content")
            )

            if not content:
                raise ValueError("Custom provider returned an empty response.")

            result = json.loads(content)

            return validate_suggestion(result)

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Custom provider request failed with status {exc.response.status_code}."
            ) from exc

        except httpx.RequestError as exc:
            raise RuntimeError(
                "Unable to connect to the custom provider."
            ) from exc

        except json.JSONDecodeError as exc:
            raise ValueError(
                "Custom provider returned invalid JSON."
            ) from exc

    def list_models(self) -> list[dict]:
        """Fetch available models from a custom OpenAI-compatible endpoint."""
        import httpx

        headers = {}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"

        try:
            response = httpx.get(
                f"{self.base_url.rstrip('/')}/models",
                headers=headers,
                timeout=30.0,
                follow_redirects=False,
            )
            response.raise_for_status()
            payload = response.json()

            models = payload.get("data", [])
            if not isinstance(models, list):
                raise RuntimeError("Invalid model list response.")

            return [
                {
                    "id": item["id"],
                    "name": item.get("name", item["id"]),
                    "provider": "custom",
                }
                for item in models
                if isinstance(item, dict) and item.get("id")
            ]

        except httpx.HTTPStatusError:
            raise RuntimeError("Custom provider rejected the model list request.") from None
        except httpx.RequestError:
            raise RuntimeError("Could not connect to the custom provider.") from None
        except (ValueError, KeyError, TypeError):
            raise RuntimeError("Custom provider returned an invalid model list.") from None
