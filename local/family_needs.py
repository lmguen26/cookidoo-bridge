"""Deterministic, sourced consolidation of local meal ingredients."""
import json
import math

import family_analytics as ana
import family_calendar as cal
from family_catalog import migrate
import family_memory as mem

HORIZONS = (3, 5, 7, 14)
UNITS = {
    "g": ("mass", "g", 1), "kg": ("mass", "g", 1000),
    "lb": ("mass", "g", 453.59237), "oz": ("mass", "g", 28.349523125),
    "ml": ("volume", "ml", 1), "cl": ("volume", "ml", 10),
    "dl": ("volume", "ml", 100), "l": ("volume", "ml", 1000),
    "litre": ("volume", "ml", 1000), "litres": ("volume", "ml", 1000),
    "unite": ("count", "unité", 1), "unites": ("count", "unité", 1),
    "piece": ("count", "unité", 1), "pieces": ("count", "unité", 1),
}
SCHEMA = (
    """CREATE TABLE bridge_ingredient(
        id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
        dimension TEXT CHECK(dimension IN ('mass','volume','count','other')),
        unit TEXT, store TEXT, provenance TEXT NOT NULL, confidence TEXT NOT NULL,
        CHECK((dimension IS NULL)=(unit IS NULL))) STRICT""",
    """CREATE TABLE bridge_ingredient_alias(
        alias TEXT PRIMARY KEY, ingredient_id TEXT NOT NULL REFERENCES bridge_ingredient(id)) STRICT""",
    """CREATE TABLE bridge_ingredient_source(
        source TEXT NOT NULL, source_id TEXT NOT NULL,
        ingredient_id TEXT NOT NULL REFERENCES bridge_ingredient(id),
        PRIMARY KEY(source,source_id)) STRICT""",
)


def amount(value):
    if value is None:
        return None
    if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 1e9:
        raise ValueError("Quantité invalide")
    return float(value)


def unit(value):
    name = ana.norm(value) if isinstance(value, str) else ""
    return UNITS.get(name, ("other", name, 1) if name else (None, None, 1))


def text(value, limit=120):
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise ValueError("Texte invalide")
    return value.strip()


def save_ingredient(path, data):
    name = text(data["name"])
    identifier = ana.norm(text(data.get("id", name)))
    if not identifier:
        raise ValueError("Identifiant invalide")
    category = text(data.get("category", "À classer"))
    dimension, canonical, _ = unit(data.get("unit"))
    store = text(data["store"]) if data.get("store") else None
    aliases = data.get("aliases", [])
    sources = data.get("sources", [])
    if not isinstance(aliases,list) or len(aliases)>50 or not isinstance(sources,list) or len(sources)>50:
        raise ValueError("Références invalides")
    keys = {ana.norm(text(alias)) for alias in [name, *aliases]}
    if "" in keys:
        raise ValueError("Alias invalide")
    with mem.write(path) as c:
        migrate(c,9,SCHEMA)
        c.execute("""INSERT INTO bridge_ingredient VALUES(?,?,?,?,?,?,?,'confirmed')
            ON CONFLICT(id) DO UPDATE SET name=excluded.name,category=excluded.category,
            dimension=excluded.dimension,unit=excluded.unit,store=excluded.store,
            provenance=excluded.provenance""",
            (identifier,name,category,dimension,canonical,store,text(data.get("provenance","Validation familiale"))))
        c.execute("DELETE FROM bridge_ingredient_alias WHERE ingredient_id=?", (identifier,))
        c.execute("DELETE FROM bridge_ingredient_source WHERE ingredient_id=?", (identifier,))
        c.executemany("INSERT INTO bridge_ingredient_alias VALUES(?,?)",[(key,identifier) for key in sorted(keys)])
        c.executemany("INSERT INTO bridge_ingredient_source VALUES(?,?,?)",
            [(text(ref["source"]),text(ref["id"]),identifier) for ref in sources])
    return identifier


def registry(c):
    if not ana.exists(c,"bridge_ingredient"):
        return {}, {}, {}
    return ({r["id"]:dict(r) for r in c.execute("SELECT * FROM bridge_ingredient")},
            dict(c.execute("SELECT alias,ingredient_id FROM bridge_ingredient_alias").fetchall()),
            {(source,sid):iid for source,sid,iid in c.execute("SELECT * FROM bridge_ingredient_source")})


def ingredient_entries(c, ref):
    if ref["kind"] == "unknown" and ref["id"].startswith("cook-"):
        from family_cooklang import ingredient_entries as external_entries
        return external_entries(c,ref)
    if not ana.exists(c,"bridge_recipe_detail"):
        return None, None, "cookidoo"
    row = c.execute("SELECT payload FROM bridge_recipe_detail WHERE kind=? AND recipe_id=?",
                    (ref["kind"],ref["id"])).fetchone()
    if not row or not row[0]:
        return None,None,"cookidoo"
    payload = json.loads(row[0])
    servings = payload.get("servings")
    if ana.exists(c,"bridge_recipe_traits"):
        trait = c.execute("SELECT document FROM bridge_recipe_traits WHERE kind=? AND recipe_id=?",
                          (ref["kind"],ref["id"])).fetchone()
        if trait:
            servings = json.loads(trait[0]).get("portions") or servings
    return payload.get("ingredients"), servings, "cookidoo"


def consolidate(c, start, days):
    if type(days) is not int or days not in HORIZONS:
        raise ValueError("Horizon d’approvisionnement invalide")
    import datetime as dt
    start = mem.day_value(start)
    end = (dt.date.fromisoformat(start)+dt.timedelta(days=days-1)).isoformat()
    ingredients, aliases, sources = registry(c)
    groups, missing = {}, []
    for day in cal.range_dates(start,end):
        for ref in cal.read_day(c,day)["components"]:
            raw, servings, source = ingredient_entries(c,ref)
            origin = {"day":day,"recipe":ref,"source":source,"servings":servings}
            if not raw:
                missing.append(origin)
                continue
            for item in raw:
                name = text(item["name"],500)
                if item.get("subrecipe"):
                    missing.append({**origin,"subrecipe":name})
                    continue
                label = ana.norm(name)
                identity = sources.get((source,item.get("source_id"))) or aliases.get(label)
                dimension, canonical, factor = unit(item.get("unit"))
                info = ingredients.get(identity, {})
                low, high = amount(item.get("quantity")), amount(item.get("quantity_max"))
                requested = ref.get("portions")
                multiplier = (requested/servings if servings else None) if requested and item.get("scalable",True) else 1
                if multiplier is None or low is None or canonical is None or (high is not None and high < low):
                    normalized_low = normalized_high = None
                else:
                    normalized_low = low*factor*multiplier
                    normalized_high = (low if high is None else high)*factor*multiplier
                identity = identity or "unreviewed:"+label
                key = json.dumps([identity,canonical],ensure_ascii=False,separators=(",",":"))
                row = groups.setdefault(key, {"key":key,"ingredient_id":identity,"name":info.get("name",name),
                    "category":info.get("category","À classer"),"store":info.get("store"),
                    "dimension":dimension,"unit":canonical,"known_min":None,"known_max":None,
                    "unknown":0,"approximate":False,"sources":[]})
                if normalized_low is None:
                    row["unknown"] += 1
                else:
                    row["known_min"] = (row["known_min"] or 0)+normalized_low
                    row["known_max"] = (row["known_max"] or 0)+normalized_high
                row["approximate"] |= item.get("quantity_status") == "parsed_needs_review" or bool(item.get("approximate"))
                row["sources"].append({**origin,"name":name,"source_id":item.get("source_id"),
                    "original":item.get("original_description"),"input_unit":item.get("unit"),
                    "subrecipe_path":item.get("subrecipe_path",[]),
                    "input_min":low,"input_max":high,"min":normalized_low,"max":normalized_high})
    return {"start":start,"end":end,"days":days,"ingredients":sorted(groups.values(),key=lambda x:(x["name"],x["unit"] or "")),
            "missing_recipes":missing}


def needs(path,start,days):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        return consolidate(c,start,days)
