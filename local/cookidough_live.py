"""Read-only integration of the pinned Cookidough Python session (MIT).
No second MCP server, remote mutations or token persistence.
"""
import re
import sys
from pathlib import Path

UPSTREAM = "d1fc3b27cd428d8c694bcb60e918423dc7134012"
SOURCE = Path(__file__).resolve().parents[1] / ".bridge-tools" / "cookidough" / "src"


def session_for(email, password):
    if SOURCE.is_dir() and str(SOURCE) not in sys.path:
        sys.path.insert(0, str(SOURCE))
    from cookidough_mcp.config import Settings
    from cookidough_mcp.session import CookidoughSession
    return CookidoughSession(Settings(email=email, password=password,
                                    country="ca", language="fr-CA", token_file=None))


def recipe_row(item):
    if not re.fullmatch(r"r[0-9]{1,20}", item.id) or not item.name.strip():
        return None
    return {"kind": "official", "id": item.id, "title": item.name,
            "name": item.name, "image": getattr(item, "image", None)}


async def discover(session, args):
    source = args.get("source", "recommendations")
    if source == "recommendations":
        items = await session.get_recipe_recommendations(limit=20)
    elif source == "search":
        query = args.get("query")
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 120:
            raise ValueError("Recherche invalide")
        items = await session.search_recipes(query.strip(), limit=20)
    elif source == "ingredients":
        ingredients = args.get("ingredients")
        if not isinstance(ingredients, list) or not 1 <= len(ingredients) <= 10 or any(
            not isinstance(x, str) or not 3 <= len(x.strip()) <= 80 for x in ingredients):
            raise ValueError("Indiquer de 1 à 10 ingrédients (3 caractères minimum)")
        matches = await session.suggest_recipes_from_ingredients(ingredients, max_results=20)
        items = [x.recipe for x in matches]
    else:
        raise ValueError("Source Cookidough inconnue")
    rows = {}
    for item in items:
        row = recipe_row(item)
        if row:
            rows[row["id"]] = row
    return {"provider": "cookidough", "source": source, "recipes": list(rows.values())[:20]}


async def history(session):
    entries = await session.get_cooking_history(limit=30)
    return {"provider": "cookidough", "entries": [
        {"cooked_at": item.cooked_at, "recipe": row}
        for item in entries if (row := recipe_row(item.recipe))]}
