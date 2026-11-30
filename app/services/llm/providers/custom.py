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

    # Substrings in model IDs that reliably indicate non-chat models on
    # OpenAI-compatible endpoints.  These patterns are common across LM Studio,
    # vLLM, Ollama's OpenAI proxy, LocalAI and other compatible servers.
    # Note: "image" was removed — it was too broad and would exclude multimodal
    # chat models (e.g. meta-llama-3.2-11b-image-text) that ARE chat-capable.
    # Image generation models are already excluded by "dall-e" and "dall_e".
    # "vision-only" is kept as a precise exclusion for vision-only pipelines.
    _NON_CHAT_SEGMENTS: frozenset[str] = frozenset(
        {
            "embed",
            "embedding",
            "tts",
            "whisper",
            "dall-e",
            "dall_e",
            "vision-only",
            "moderation",
            "rerank",
            "reranker",
            "classifier",
            "colbert",
        }
    )

    @classmethod
    def _classify(cls, item: dict) -> dict | None:
        """Return a ModelInfo-compatible dict or None if the model should be excluded.

        Filtering strategy for custom OpenAI-compatible endpoints:

        1. If the item's ``object`` field is present and not ``"model"``,
           exclude it — the endpoint returned a non-model object.
        2. Exclude IDs containing well-known non-chat segments.
        3. Where capability cannot be confirmed from metadata, include the
           model and set lifecycle/compatibility/json_mode to reflect the
           uncertainty clearly.

        Lifecycle:
        - Custom endpoints do not expose lifecycle metadata.
        - lifecycle is always "unknown" — we cannot know if the deployment
          is current, preview or deprecated.

        Compatibility:
        - object == "model" → capability_confirmed from the OpenAI-compatible
          API convention.  json_mode=True (the endpoint follows OpenAI spec).
        - object absent → capability_unknown: we cannot confirm JSON mode
          support.  json_mode=None; compatibility="unknown".
        """
        from app.services.llm.model_status import ModelInfo

        model_id: str = item.get("id", "")
        if not model_id:
            return None

        # Step 1: exclude non-model objects where `object` is present.
        obj_field = item.get("object")
        if obj_field is not None and obj_field != "model":
            return None

        # Step 2: exclude known non-chat patterns.
        id_lower = model_id.lower()
        if any(seg in id_lower for seg in cls._NON_CHAT_SEGMENTS):
            return None

        # Step 3: set status based on metadata availability.
        capability_confirmed = obj_field == "model"

        info = ModelInfo(
            id=model_id,
            name=item.get("name", model_id),
            provider="custom",
            # Custom endpoints expose no lifecycle information.
            lifecycle="unknown",
            compatibility="compatible" if capability_confirmed else "unknown",
            # json_object mode is part of the OpenAI-compatible spec; confirmed
            # only when the endpoint explicitly returns object="model".
            json_mode=True if capability_confirmed else None,
        )
        # Preserve internal flag for route-layer stripping decision.
        d = info.to_dict()
        d["_capability_confirmed"] = capability_confirmed
        return d

    def list_models(self) -> list[dict]:
        """Fetch available models from a custom OpenAI-compatible endpoint.

        Custom endpoints vary widely in the metadata they expose.  We apply
        a best-effort filter using the ``object`` field (OpenAI convention)
        and known non-chat model ID patterns.  Models whose capability cannot
        be confirmed are still returned with lifecycle="unknown" and
        compatibility="unknown".
        """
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

            result = []
            for item in models:
                if not isinstance(item, dict):
                    continue
                classified = self._classify(item)
                if classified is not None:
                    # Strip the internal helper flag before returning.
                    classified.pop("_capability_confirmed", None)
                    result.append(classified)

            return result

        except httpx.HTTPStatusError:
            raise RuntimeError("Custom provider rejected the model list request.") from None
        except httpx.RequestError:
            raise RuntimeError("Could not connect to the custom provider.") from None
        except (ValueError, KeyError, TypeError):
            raise RuntimeError("Custom provider returned an invalid model list.") from None
