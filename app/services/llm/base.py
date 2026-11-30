
from abc import ABC, abstractmethod
from typing import Any


class BaseLLMProvider(ABC):
    """Common interface for all LLM providers."""

    @abstractmethod
    def suggest(self, raw_skill: str) -> dict[str, Any]:
        """Generate a normalized skill suggestion."""
        raise NotImplementedError
