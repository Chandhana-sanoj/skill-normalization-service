
from typing import Any

from app.services.llm.providers.groq import GroqProvider


class GroqSkillSuggester:
    """Backward-compatible wrapper for the Groq provider."""

    def __init__(self):
        self.provider = GroqProvider()

    def suggest(self, raw_skill: str) -> dict[str, Any]:
        return self.provider.suggest(raw_skill)