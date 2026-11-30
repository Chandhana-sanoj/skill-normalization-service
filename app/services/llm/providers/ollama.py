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

    # _CAPABILITY_COMPLETION is the value Ollama places in the ``capabilities``
    # list (returned by POST /api/show) for models that support chat/completion.
    # Embedding-only models carry "embedding" but not "completion".
    _CAPABILITY_COMPLETION: str = "completion"

    def _fetch_model_capabilities(self, name: str) -> list[str] | None:
        """POST /api/show for *name* and return its ``capabilities`` list.

        Returns:
            A list of capability strings (may be empty) when the field is
            present in the response.  Returns ``None`` when the field is absent,
            the request fails, or the response cannot be parsed — the caller
            must treat ``None`` as unknown rather than compatible.
        """
        try:
            response = httpx.post(
                f"{self.base_url}/api/show",
                json={"name": name},
                timeout=15,
                follow_redirects=False,
            )
            response.raise_for_status()
            data = response.json()
            caps = data.get("capabilities")
            # Ollama returns a list of strings; guard against unexpected types.
            if isinstance(caps, list):
                return [c for c in caps if isinstance(c, str)]
            # Field present but not a list — treat as unknown.
            return None
        except Exception:  # noqa: BLE001
            # Any HTTP error, connection error or JSON parse error for a single
            # model must not crash the whole discovery loop.
            return None

    def list_models(self) -> list[dict]:
        """Fetch models installed on the Ollama server and filter by capability.

        Discovery process
        -----------------
        1. GET /api/tags — enumerates all locally-installed models with their
           name, size and modification timestamp.
        2. For each model, POST /api/show — retrieves per-model metadata
           including the ``capabilities`` list introduced in Ollama ≥ 0.5.
        3. If ``capabilities`` contains ``"completion"``, the model supports
           chat/completion and is included with compatibility="compatible".
        4. If ``capabilities`` is present but does *not* contain "completion"
           (e.g. ["embedding"]), the model is excluded as incompatible.
        5. If ``capabilities`` is absent or the /api/show call fails, the model
           is included with compatibility="unknown" so the user can still select
           it manually — we never silently drop a model merely because metadata
           is unavailable.

        Lifecycle
        ---------
        All locally-installed models are reported as lifecycle="available".
        Ollama has no upstream deprecation channel.

        Structured output
        -----------------
        json_mode=True for compatible models: Ollama's /api/chat honours
        ``"format": "json"`` for all chat-capable local models.
        json_mode=None for unknown models: we cannot confirm the capability
        without a successful /api/show response.
        """
        from app.services.llm.model_status import ModelInfo

        try:
            response = httpx.get(
                f"{self.base_url}/api/tags",
                timeout=30,
                follow_redirects=False,
            )

            response.raise_for_status()
            data = response.json()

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

        result = []
        for model in data.get("models", []):
            name: str = model.get("name", "")
            if not name:
                continue

            # Fetch per-model capability metadata via /api/show.
            capabilities = self._fetch_model_capabilities(name)

            if capabilities is None:
                # /api/show unavailable or missing the field — include the
                # model but mark it as unknown so the user is not misled.
                compatibility = "unknown"
                json_mode = None
            elif self._CAPABILITY_COMPLETION in capabilities:
                # Provider explicitly confirms completion support.
                compatibility = "compatible"
                json_mode = True
            else:
                # capabilities list is present but "completion" is absent
                # (e.g. embedding-only model) — exclude entirely.
                continue

            info = ModelInfo(
                id=name,
                name=name,
                provider="ollama",
                lifecycle="available",
                compatibility=compatibility,
                json_mode=json_mode,
                size=model.get("size"),
                modified_at=model.get("modified_at"),
            )
            result.append(info.to_dict())

        return result
