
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


    # ── Model filtering helpers ──────────────────────────────────────────────
    # OpenAI's /v1/models endpoint returns every fine-tunable, embedding,
    # audio, image and legacy model in a flat list with no capability field.
    # The only lifecycle signal it exposes is ``shutdown_date`` (string or null).
    # We use well-known ID naming conventions to separate chat/completion models
    # from non-chat models.  This is intentionally conservative:
    # - Only IDs that match a known chat prefix are kept.
    # - Everything else is excluded rather than risking non-chat model noise.

    # Prefixes whose models are known to support chat/completions.
    _CHAT_PREFIXES: tuple[str, ...] = (
        "gpt-",
        "o1-",
        "o3-",
        "o4-",
        "chatgpt-",
    )

    # Exact model IDs for the o-series that have no dash suffix (e.g. bare "o3").
    _EXACT_CHAT_IDS: frozenset[str] = frozenset({"o1", "o3", "o4"})

    # Substrings that definitively mark a model as non-chat regardless of prefix.
    #
    # "whisper"    — speech-to-text transcription; not a chat model.
    # "tts"        — text-to-speech synthesis; not a chat model.
    # "dall-e"     — image generation; not a chat model.
    # "text-embedding" / "embedding" — vector embedding models.
    # "babbage" / "davinci" / "curie" — legacy GPT-3 completion models.
    # "moderation" — content moderation classifiers (omni-moderation-*).
    # "realtime"   — gpt-4o-realtime-* uses the WebSocket Realtime API, not
    #                /v1/chat/completions, and does not support json_object mode.
    #
    # NOT included: "audio" — gpt-4o-audio-preview operates through the standard
    # /v1/chat/completions endpoint and supports response_format json_object for
    # text output.  It is a valid multimodal chat model for Skillbase's use case.
    #
    # NOT included: "instruct" — removed previously; a future gpt-4-instruct
    # would be a false negative.  Legacy text-davinci-instruct is blocked by
    # "davinci".
    # NOT included: "ada" — text-embedding-ada-002 is blocked by "text-embedding".
    _NON_CHAT_SEGMENTS: frozenset[str] = frozenset(
        {
            "whisper",
            "tts",
            "dall-e",
            "text-embedding",
            "embedding",
            "babbage",
            "davinci",
            "curie",
            "moderation",
            "realtime",
        }
    )

    # Models whose IDs contain these segments are labelled preview lifecycle.
    _PREVIEW_SEGMENTS: frozenset[str] = frozenset({"preview", "beta"})

    @classmethod
    def _is_chat_model(cls, model_id: str) -> bool:
        """Return True only if the model ID is a known chat/completions model."""
        lower = model_id.lower()
        # Reject anything that contains a non-chat segment first.
        if any(seg in lower for seg in cls._NON_CHAT_SEGMENTS):
            return False
        # Accept exact o-series IDs (bare "o1", "o3", "o4") or prefix matches.
        return lower in cls._EXACT_CHAT_IDS or any(
            lower.startswith(prefix) for prefix in cls._CHAT_PREFIXES
        )

    @staticmethod
    def _lifecycle_from_model(id_lower: str, shutdown_date: str | None) -> str:
        """Derive the lifecycle status for a model that passed the chat filter.

        Priority order:
        1. ``shutdown_date`` non-null → "deprecated"  (official API signal).
        2. ID contains a preview/beta segment → "preview".
        3. Otherwise → "available".
        """
        if shutdown_date is not None:
            return "deprecated"
        if any(seg in id_lower for seg in OpenAIProvider._PREVIEW_SEGMENTS):
            return "preview"
        return "available"

    def list_models(self) -> list[dict]:
        """Fetch chat/completion models from OpenAI with lifecycle metadata.

        The /v1/models endpoint exposes no capability metadata, so we filter
        by well-established OpenAI model ID naming conventions.

        Available metadata used
        -----------------------
        ``id``            Model identifier — drives prefix/segment filtering.
        ``shutdown_date`` String or null.  Non-null means OpenAI has officially
                          announced end-of-life; we set lifecycle="deprecated".
                          Models with a shutdown_date are still included so the
                          admin can see them and migrate off them deliberately.

        Lifecycle
        ---------
        - lifecycle="deprecated" when shutdown_date is non-null (official signal).
        - lifecycle="preview"    when the ID contains "preview" or "beta".
        - lifecycle="available"  otherwise.

        Compatibility
        -------------
        All current gpt-4+ and o-series models support json_object mode.
        We set compatibility="compatible" and json_mode=True for all models that
        pass the filter, since the prefix whitelist already restricts to current
        chat families.
        """
        from app.services.llm.model_status import ModelInfo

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

            result = []
            for model in data.get("data", []):
                model_id = model.get("id")
                if not model_id or not self._is_chat_model(model_id):
                    continue

                # shutdown_date is exposed by the API when OpenAI has officially
                # announced end-of-life for the model.  None means no announced EOL.
                shutdown_date = model.get("shutdown_date")
                lifecycle = self._lifecycle_from_model(model_id.lower(), shutdown_date)

                info = ModelInfo(
                    id=model_id,
                    name=model_id,
                    provider="openai",
                    lifecycle=lifecycle,
                    deprecated_at=shutdown_date if isinstance(shutdown_date, str) else None,
                    # All current OpenAI chat families support json_object mode.
                    compatibility="compatible",
                    json_mode=True,
                )
                result.append(info.to_dict())

            return result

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
