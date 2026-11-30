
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

    # Model ID segments that identify non-chat models on Groq.
    # Groq exposes transcription, guard and tool-call-only models alongside
    # chat models in the same list.  We exclude them by ID substring.
    # Note: "vision" was removed — Groq vision models (e.g. llama-3.2-11b-vision-preview)
    # are multimodal chat models that accept text messages and return text.
    # Blocking them by the "vision" segment would be a false negative.
    #
    # "canopylabs" — speech-synthesis / TTS models (e.g. orpheus-v1-english,
    #   orpheus-arabic-saudi); they do not support chat/completion for text tasks.
    _NON_CHAT_SEGMENTS: frozenset[str] = frozenset(
        {"whisper", "tts", "guard", "embedding", "embed", "canopylabs"}
    )

    # Groq does not expose a "preview" flag, but model IDs containing these
    # segments are known Groq preview / experimental releases.
    _PREVIEW_SEGMENTS: frozenset[str] = frozenset({"preview", "experimental", "beta"})

    def list_models(self) -> list[dict]:
        """Fetch active chat/completion models from Groq with lifecycle metadata.

        Groq's /openai/v1/models response includes:
        - ``active`` (bool): False → model is deactivated; absent/True → available.
        - ``context_window`` (int): context window size.

        Groq does not expose a formal preview/stable flag in the API, but model
        IDs containing "preview" or "beta" are treated as preview lifecycle.

        All active Groq chat models support ``response_format: {type: json_object}``
        (Groq documents this for LLaMA and Mixtral variants), so json_mode is
        set to True for all models that pass the filter.
        """
        from app.services.llm.model_status import ModelInfo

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
            result = []

            for model in data.get("data", []):
                model_id: str = model.get("id", "")
                if not model_id:
                    continue

                # Respect explicit active=False — these are deactivated models.
                if model.get("active") is False:
                    continue

                # Exclude non-chat model families by ID segment.
                id_lower = model_id.lower()
                if any(seg in id_lower for seg in self._NON_CHAT_SEGMENTS):
                    continue

                # Determine lifecycle.
                # active=True → available; active absent (None) → available
                # (conservative: Groq does not mark every model active=True).
                # Models with "preview"/"beta" in the ID → preview lifecycle.
                is_preview = any(seg in id_lower for seg in self._PREVIEW_SEGMENTS)
                lifecycle = "preview" if is_preview else "available"

                info = ModelInfo(
                    id=model_id,
                    name=model_id,
                    provider="groq",
                    lifecycle=lifecycle,
                    # Groq documents json_object mode for all current chat models.
                    compatibility="compatible",
                    json_mode=True,
                )
                result.append(info.to_dict())

            return result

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
