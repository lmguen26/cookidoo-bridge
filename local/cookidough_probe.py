"""Opt-in Cookidough adapter qualification; no live writes or credentials."""
from datetime import date
from importlib.metadata import version
from typing import Any


def normalize_week(rows, anchor):
    """Preserve strict Bridge validation; reject missing/contradictory DTO fields."""
    from local_cookidoo import calendar_window
    if not isinstance(rows, list):
        raise ValueError("Expected calendar list")
    normalized = []
    for item in rows:
        row = item.model_dump() if hasattr(item, "model_dump") else item
        if not isinstance(row, dict) or not isinstance(row.get("recipes"), list):
            raise ValueError("Missing calendar recipes")
        custom = row.get("custom_recipe_ids")
        if not isinstance(custom, list):
            raise ValueError("Missing custom recipe IDs")
        if "customer_recipe_ids" in row and row["customer_recipe_ids"] != custom:
            raise ValueError("Conflicting custom recipe IDs")
        normalized.append({**row, "customer_recipe_ids": custom})
    return calendar_window(normalized, anchor)


class CookidoughProbe:
    """Use upstream session for reads; existing Bridge owns all writes."""
    def __init__(self, session):
        self.session = session

    async def read_week(self, anchor: date):
        return normalize_week(await self.session.get_calendar_week(anchor), anchor)

    async def read_created(self, recipe_id: str):
        result = await self.session.get_custom_recipe_details(recipe_id)
        if result.id != recipe_id:
            raise ValueError("Recipe identity mismatch")
        return result.model_dump()


def validate_draft(payload: dict[str, Any]):
    """Validate via upstream models and scorer; never upload."""
    from cookidough_mcp.models import CustomRecipeDraft
    from cookidough_mcp.quality import QualityScorer
    draft = CustomRecipeDraft.model_validate(payload)
    return draft, QualityScorer(threshold=70).score(draft)


def sdk_contract():
    """Check the installed 0.19 SDK's required callable surface, without login."""
    from cookidoo_api import Cookidoo
    names = ("get_recipes_in_calendar_week", "add_recipes_to_calendar",
             "add_custom_recipes_to_calendar", "login", "load_token", "save_token")
    return {"version": version("cookidoo-api"),
            "missing": [name for name in names if not callable(getattr(Cookidoo, name, None))]}


if __name__ == "__main__":
    import json
    result = sdk_contract()
    print(json.dumps(result))
    raise SystemExit(0 if result["version"] == "0.19.0" and not result["missing"] else 1)
