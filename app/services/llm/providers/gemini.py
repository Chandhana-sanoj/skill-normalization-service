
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

GEMINI_API_URL = "https://generativelanguage.googleapis.com/v1beta/models"


class GeminiProvider(BaseLLMProvider):
    """Google Gemini implementation of the common LLM interface."""

    def __init__(
        self,
        api_key: str,
        model: str = "gemini-2.5-flash",
    ):
        if not api_key:
            raise ValueError("Gemini API key is missing.")

        self.api_key = api_key
        self.model = model
        self.timeout = httpx.Timeout(30.0, connect=10.0)

    def suggest(self, raw_skill: str) -> dict[str, Any]:
        raw_skill = raw_skill.strip()

        if not raw_skill:
            raise ValueError("Raw skill cannot be empty.")

        if len(raw_skill) > 250:
            raise ValueError("Raw skill exceeds the maximum allowed length.")

        system_prompt = SKILL_SYSTEM_PROMPT

        payload = {
            "system_instruction": {
                "parts": [{"text": system_prompt}]
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": build_skill_user_prompt(raw_skill)
                        }
                    ],
                }
            ],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
            },
        }

        try:
            response = httpx.post(
                f"{GEMINI_API_URL}/{self.model}:generateContent",
                headers={
                    "x-goog-api-key": self.api_key,
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=self.timeout,
            )

            response.raise_for_status()

            data = response.json()
            content = data["candidates"][0]["content"]["parts"][0]["text"]

            if not content:
                raise ValueError("Gemini returned an empty response.")

            suggestion = json.loads(content)

            return validate_suggestion(suggestion)

        except httpx.TimeoutException as exc:
            raise RuntimeError("Gemini API request timed out.") from exc

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Gemini API returned HTTP {exc.response.status_code}."
            ) from exc

        except httpx.RequestError as exc:
            raise RuntimeError("Gemini API connection failed.") from exc

        except (KeyError, IndexError, TypeError, json.JSONDecodeError) as exc:
            raise RuntimeError(
                "Gemini returned an invalid response format."
            ) from exc

    def list_models(self) -> list[dict]:
        """Fetch available models from Gemini."""

        try:
            response = httpx.get(
                GEMINI_API_URL,
                headers={
                    "x-goog-api-key": self.api_key,
                },
                timeout=self.timeout,
            )

            response.raise_for_status()
            data = response.json()

            return [
                {
                    "id": model["name"].replace("models/", ""),
                    "name": model["displayName"],
                    "provider": "gemini",
                }
                for model in data.get("models", [])
                if model.get("name")
                and "generateContent" in model.get("supportedGenerationMethods", [])
            ]

        except httpx.HTTPStatusError as exc:
            raise RuntimeError(
                f"Gemini model discovery failed with HTTP {exc.response.status_code}."
            ) from exc

        except httpx.RequestError as exc:
            raise RuntimeError(
                "Unable to connect to Gemini for model discovery."
            ) from exc

        except (KeyError, TypeError, ValueError) as exc:
            raise RuntimeError(
                "Gemini returned an invalid model list."
            ) from exc


    @staticmethod
    def _get_system_prompt() -> str:
        return """
You are a professional skill taxonomy and normalization engine.

Suggest a standardized skill entry for a recruitment skill catalogue.

Rules:
1. Identify the actual skill represented by the raw input.
2. Use a concise, industry-standard canonical skill name.
3. Write a short catalogue-style description, ideally 2-6 words.
4. Select exactly one category from the supplied allowed categories.
5. Generate aliases only for genuine alternative names of the exact same skill.
6. The canonical name must be the first alias.
7. Do not invent related skills, activities, applications or job roles as aliases.
8. Do not include proficiency levels.
9. Do not treat version numbers as separate skills unless genuinely distinct.
10. Preserve the original competency's meaning.
11. Use category strings exactly as provided.
12. Preserve valid, specific industry-standard skill names.

Return JSON with exactly these fields:
{
  "name": "Canonical skill name",
  "description": "Concise skill description",
  "category": "One allowed category",
  "aliases": ["Canonical skill name", "Alias 1"]
}

Return JSON only.
"""
