
import json
from typing import Any

import httpx
from app.services.llm.validation import validate_suggestion
from app.services.llm.base import BaseLLMProvider
from app.services.llm.providers.groq import (
    ALLOWED_CATEGORIES,
    GroqProvider,
)
from app.services.llm.prompts import (
    SKILL_SYSTEM_PROMPT,
    build_skill_user_prompt,
)
from app.services.llm.validation import validate_suggestion

OPENAI_API_URL = "https://api.openai.com/v1/chat/completions"


class OpenAIProvider(BaseLLMProvider):
    """OpenAI implementation of the common LLM provider interface."""

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4.1-mini",
    ):
        self.api_key = api_key
        self.model = model

        if not self.api_key:
            raise ValueError("OpenAI API key is missing.")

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
                OPENAI_API_URL,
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
                raise ValueError("OpenAI returned an empty response.")

            suggestion = json.loads(content)

            return validate_suggestion(suggestion)

        except httpx.TimeoutException as exc:
            raise RuntimeError("OpenAI API request timed out.") from exc

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"OpenAI API returned HTTP {exc.response.status_code}."
            ) from exc

        except httpx.RequestError as exc:
            raise RuntimeError("OpenAI API connection failed.") from exc

        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                "OpenAI returned an invalid response format."
            ) from exc


    def list_models(self) -> list[dict]:
        """Fetch available models from OpenAI."""

        try:
            response = httpx.get(
                "https://api.openai.com/v1/models",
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
                    "provider": "openai",
                }
                for model in data.get("data", [])
                if model.get("id")
            ]

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"OpenAI model discovery failed with HTTP {exc.response.status_code}."
            ) from exc

        except httpx.RequestError as exc:
            raise RuntimeError(
                "Unable to connect to OpenAI for model discovery."
            ) from exc

        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                "OpenAI returned an invalid model list."
            ) from exc


    @staticmethod
    def _get_system_prompt() -> str:
        return """
You are a professional skill taxonomy and normalization engine.

Your task is to suggest a standardized skill entry for a recruitment skill catalogue.

Rules:
1. Identify the actual skill represented by the raw input.
2. Use a concise, industry-standard canonical skill name.
3. Write a short catalogue-style description, ideally 2-6 words.
4. Select exactly one category from the supplied allowed categories.
5. Generate aliases only when they are genuine alternative names for the exact same skill.
6. The canonical skill name must be the first element in aliases.
7. Do not invent related skills, activities, applications or job roles as aliases.
8. Do not include proficiency levels.
9. Do not treat version numbers as separate skills unless genuinely distinct.
10. Preserve the original competency's meaning.
11. Use category strings exactly as provided.
12. Preserve valid, specific industry-standard skill names.

Return valid JSON with exactly these fields:
{
    "name": "Canonical skill name",
    "description": "Concise skill description",
    "category": "One allowed category",
    "aliases": ["Canonical skill name", "Alias 1"]
}

Return JSON only.
"""
