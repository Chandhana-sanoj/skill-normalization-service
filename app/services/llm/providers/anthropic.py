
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


    # Anthropic's /v1/models endpoint already returns only Claude chat models,
    # but it may include older deprecated generations.  We exclude model IDs
    # that contain known deprecated Claude sub-family identifiers.
    # Using "claude-2" (without .0/.1 suffix) covers all three variants:
    # bare "claude-2", "claude-2.0", and "claude-2.1" via substring match.
    _DEPRECATED_SEGMENTS: frozenset[str] = frozenset(
        {
            "claude-1",
            "claude-instant",
            "claude-2",   # subsumes claude-2.0, claude-2.1, and bare claude-2
        }
    )

    def list_models(self) -> list[dict]:
        """Fetch available Claude chat models from Anthropic with lifecycle metadata.

        The Anthropic /v1/models endpoint returns objects with:
        - ``id``: model identifier (e.g. ``"claude-opus-4-5"``).
        - ``display_name``: human-readable name.
        - ``type``: always ``"model"`` for model objects.

        The endpoint returns only currently-available models; it does not
        expose a deprecated flag.  We additionally exclude older Claude
        generations (Claude 1, Claude Instant, Claude 2.x) which are no
        longer recommended for new workloads.

        Anthropic's Messages API does not use json_object mode — structured
        output is requested via system prompt and the response is parsed as
        free-text JSON.  json_mode is therefore False for all Anthropic models;
        but they remain fully compatible because Skillbase parses free-text JSON
        from the content block and validate_suggestion enforces the schema.
        """
        from app.services.llm.model_status import ModelInfo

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

            result = []
            for model in data.get("data", []):
                model_id: str = model.get("id", "")
                if not model_id:
                    continue

                # Only include proper model objects (skip non-model entries).
                if model.get("type") not in (None, "model"):
                    continue

                # Exclude known deprecated Claude generations.
                id_lower = model_id.lower()
                if any(seg in id_lower for seg in self._DEPRECATED_SEGMENTS):
                    continue

                # Anthropic does not expose a preview/stable flag in the API.
                # All models returned here are production-available.
                # (The endpoint only lists currently available models.)
                info = ModelInfo(
                    id=model_id,
                    name=model.get("display_name", model_id),
                    provider="anthropic",
                    lifecycle="available",
                    # Anthropic uses free-text JSON parsing, not a json_object mode.
                    # The model IS compatible with Skillbase's approach.
                    compatibility="compatible",
                    json_mode=False,  # no structured-output param; uses prompt
                )
                result.append(info.to_dict())

            return result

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

