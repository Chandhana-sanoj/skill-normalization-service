
import json
import os
from typing import Any
from dotenv import load_dotenv
import httpx
from app.services.llm.prompts import (
    ALLOWED_CATEGORIES,
    SKILL_SYSTEM_PROMPT,
    build_skill_user_prompt,
)
from app.services.llm.validation import validate_suggestion
from app.services.llm.base import BaseLLMProvider
load_dotenv()

GROQ_API_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODELS_URL = "https://api.groq.com/openai/v1/models"
class GroqProvider(BaseLLMProvider):
    """Groq implementation of the common LLM provider interface."""

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key or os.getenv("GROQ_API_KEY")
        self.model = model or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")

        if not self.api_key:
            raise ValueError("Groq API key is missing.")

        self.timeout = httpx.Timeout(30.0, connect=10.0)

    def suggest(self, raw_skill: str) -> dict[str, Any]:
        raw_skill = raw_skill.strip()

        if not raw_skill:
            raise ValueError("Raw skill cannot be empty.")

        if len(raw_skill) > 250:
            raise ValueError("Raw skill exceeds the maximum allowed length.")

        messages = [
            {
                "role": "system",
                "content": SKILL_SYSTEM_PROMPT,
            },
            {
                "role": "user",
                "content": build_skill_user_prompt(raw_skill),
            },
        ]

        try:
            response = httpx.post(
                GROQ_API_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                    "Content-Type": "application/json",
                },
                json={
                    "model": self.model,
                    "messages": messages,
                    "temperature": 0,
                    "response_format": {"type": "json_object"},
                },
                timeout=self.timeout,
            )

            response.raise_for_status()
            content = response.json()["choices"][0]["message"]["content"]

            if not content:
                raise ValueError("Groq returned an empty response.")

            suggestion = json.loads(content)
            return self._validate_suggestion(suggestion)

        except httpx.TimeoutException:
            raise RuntimeError("Groq API request timed out.") from None

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Groq API request failed with HTTP {exc.response.status_code}."
            ) from None

        except httpx.RequestError:
            raise RuntimeError(
                "Unable to connect to Groq API."
            ) from None

        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                "Groq returned an invalid response format."
            ) from exc

    def list_models(self) -> list[dict]:
        """Fetch available models from Groq."""

        try:
            response = httpx.get(
                GROQ_MODELS_URL,
                headers={
                    "Authorization": f"Bearer {self.api_key}",
                },
                timeout=self.timeout,
            )

            response.raise_for_status()

            data = response.json()

            return [
                {
                    "id": model["id"],
                    "name": model["id"],
                    "provider": "groq",
                }
                for model in data.get("data", [])
                if model.get("id")
            ]

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Groq model discovery failed with HTTP {exc.response.status_code}."
            ) from None

        except httpx.RequestError:
            raise RuntimeError(
                "Unable to connect to Groq for model discovery."
            ) from None

        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                "Groq returned an invalid model list."
            ) from exc

    @staticmethod
    def _validate_suggestion(data: dict) -> dict[str, Any]:
        return validate_suggestion(data)
