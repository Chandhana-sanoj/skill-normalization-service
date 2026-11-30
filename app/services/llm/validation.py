
from typing import Any

from app.services.llm.prompts import ALLOWED_CATEGORIES


def validate_suggestion(data: dict) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ValueError("Suggestion must be a JSON object.")

    required_fields = {"name", "description", "category", "aliases"}

    if set(data.keys()) != required_fields:
        raise ValueError("Suggestion contains missing or unexpected fields.")

    name = data["name"]
    description = data["description"]
    category = data["category"]
    aliases = data["aliases"]

    if not all(
        isinstance(value, str)
        for value in [name, description, category]
    ):
        raise ValueError("Name, description and category must be strings.")

    name = name.strip()
    description = description.strip()
    category = category.strip()

    if not name or len(name) > 150:
        raise ValueError("Invalid canonical skill name.")

    if not description or len(description) > 500:
        raise ValueError("Invalid skill description.")

    if category not in ALLOWED_CATEGORIES:
        raise ValueError(f"Invalid skill category: {category}")

    if not isinstance(aliases, list):
        raise ValueError("Aliases must be a list.")

    cleaned_aliases = [name]
    seen = {name.casefold()}

    for alias in aliases:
        if not isinstance(alias, str):
            continue

        alias = alias.strip()

        if not alias or len(alias) > 150:
            continue

        if alias.casefold() in seen:
            continue

        seen.add(alias.casefold())
        cleaned_aliases.append(alias)

        if len(cleaned_aliases) >= 8:
            break

    return {
        "name": name,
        "description": description,
        "category": category,
        "aliases": cleaned_aliases,
    }
