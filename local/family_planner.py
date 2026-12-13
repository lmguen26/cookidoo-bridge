"""Deterministic local planning. All historical signals refer to calendar observations."""
from collections import Counter, defaultdict
import datetime as dt
import hashlib
import json
import math

import family_analytics as analytics
import family_memory as mem
from family_catalog import migrate

PROFILE_SCHEMA = (
    """CREATE TABLE bridge_profile(
        id INTEGER PRIMARY KEY CHECK(id=1), document TEXT NOT NULL CHECK(json_valid(document))) STRICT""",
    """CREATE TABLE bridge_recipe_traits(
        kind TEXT NOT NULL, recipe_id TEXT NOT NULL, document TEXT NOT NULL CHECK(json_valid(document)),
        PRIMARY KEY(kind,recipe_id), FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""",
    """CREATE TABLE bridge_meal_lock(
        day TEXT PRIMARY KEY, kind TEXT NOT NULL, recipe_id TEXT NOT NULL,
        FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""",
)
CHOICE_SCHEMA = (
    """CREATE TABLE bridge_selected_meal(
        day TEXT PRIMARY KEY,
        mode TEXT NOT NULL CHECK(mode IN ('continuity','balance','discovery')),
        main_kind TEXT, main_id TEXT, side_kind TEXT, side_id TEXT,
        CHECK((main_kind IS NULL)=(main_id IS NULL)),
        CHECK((side_kind IS NULL)=(side_id IS NULL)),
        CHECK(side_id IS NULL OR main_id IS NOT NULL),
        FOREIGN KEY(main_kind, main_id) REFERENCES recipe(kind,id),
        FOREIGN KEY(side_kind, side_id) REFERENCES recipe(kind,id)) STRICT""",
)
MODES = {"continuity": 2, "balance": 3, "discovery": 5}
PROFILE_LISTS = ("preferred_tags", "excluded_tags", "excluded_categories", "excluded_ingredients",
                 "equipment", "available_ingredients", "shopping_preferences")
TRAIT_LISTS = ("tags", "equipment", "ingredients")
CONTEXTS = ("travel", "holiday", "absence", "guests")


def words(values):
    if not isinstance(values, list) or len(values) > 100:
        raise ValueError("Liste invalide")
    if any(not isinstance(x, str) or not 1 <= len(x.strip()) <= 100 for x in values):
        raise ValueError("Libellé invalide")
    normalized = {analytics.norm(x) for x in values}
    if "" in normalized:
        raise ValueError("Libellé invalide")
    return sorted(normalized)


def number(value, maximum):
    if value is not None and (type(value) is not int or not 1 <= value <= maximum):
        raise ValueError("Objectif hors limites")
    return value


def normalize_profile(data):
    keys = {*PROFILE_LISTS, "contexts", "portions", "max_minutes", "max_kcal", "max_active_minutes", "equipment_capacity"}
    if not isinstance(data, dict) or data.keys() - keys:
        raise ValueError("Champ de profil inconnu")
    profile = {key: words(data[key]) for key in PROFILE_LISTS if key in data}
    for key, maximum in (("portions", 100), ("max_minutes", 1440), ("max_kcal", 10000), ("max_active_minutes", 1440)):
        profile[key] = number(data.get(key), maximum)
    if "equipment_capacity" in data:
        capacity = data["equipment_capacity"]
        if not isinstance(capacity,dict) or len(capacity)>30:
            raise ValueError("Capacité des équipements invalide")
        profile["equipment_capacity"] = {}
        for label,value in capacity.items():
            if value is None:
                raise ValueError("Indiquer le nombre d’équipements disponibles")
            profile["equipment_capacity"][words([label])[0]] = number(value,20)
    contexts = data.get("contexts", [])
    if not isinstance(contexts, list) or len(contexts) > 100:
        raise ValueError("Contextes invalides")
    profile["contexts"] = []
    for context in contexts:
        if not isinstance(context, dict) or context.keys() - {"start", "end", "kind", "portions", "max_minutes"}:
            raise ValueError("Contexte invalide")
        start, end = mem.day_value(context.get("start")), mem.day_value(context.get("end"))
        kind = context.get("kind")
        if start > end or kind not in CONTEXTS:
            raise ValueError("Contexte invalide")
        profile["contexts"].append({"start": start, "end": end, "kind": kind,
                                    "portions": number(context.get("portions"), 100),
                                    "max_minutes": number(context.get("max_minutes"), 1440)})
    profile["contexts"].sort(key=lambda x: x["start"])
    if any(a["end"] >= b["start"] for a, b in zip(profile["contexts"], profile["contexts"][1:])):
        raise ValueError("Contextes qui se chevauchent")
    return profile


def save_profile(path, data):
    profile = normalize_profile(data)
    with mem.write(path) as c:
        migrate(c, 3, PROFILE_SCHEMA)
        c.execute("""INSERT INTO bridge_profile VALUES(1,?)
            ON CONFLICT(id) DO UPDATE SET document=excluded.document""", (json.dumps(profile),))
    return profile


def save_traits(path, kind, recipe_id, data):
    keys = {*TRAIT_LISTS, "protein", "cuisine", "technique", "category", "portions", "minutes", "active_minutes", "kcal_per_portion", "complete_meal", "complements"}
    if not isinstance(data, dict) or data.keys() - keys:
        raise ValueError("Métadonnée inconnue")
    traits = {key: words(data[key]) for key in TRAIT_LISTS if key in data}
    for key in ("protein", "cuisine", "technique", "category"):
        if data.get(key) is not None:
            traits[key] = words([data[key]])[0]
    if "complete_meal" in data:
        if type(data["complete_meal"]) is not bool:
            raise ValueError("Indiquer si la recette forme un repas complet")
        traits["complete_meal"] = data["complete_meal"]
    for key, maximum in (("portions", 100), ("minutes", 1440), ("active_minutes", 1440), ("kcal_per_portion", 10000)):
        if data.get(key) is not None:
            traits[key] = number(data[key], maximum)
    if "complements" in data:
        values = data["complements"]
        if not isinstance(values,list) or len(values)>20:
            raise ValueError("Compléments invalides")
        traits["complements"] = []
        for value in values:
            if not isinstance(value,dict) or set(value)!={"kind","id"}:
                raise ValueError("Référence de complément invalide")
            mem.recipe_value({**value,"title":"Complément"})
            if value not in traits["complements"]:
                traits["complements"].append(value)
    with mem.write(path) as c:
        migrate(c, 3, PROFILE_SCHEMA)
        for value in traits.get("complements",()):
            if not c.execute("SELECT 1 FROM recipe WHERE kind=? AND id=?",(value["kind"],value["id"])).fetchone():
                raise ValueError("Référence de complément inconnue")
        c.execute("""INSERT INTO bridge_recipe_traits VALUES(?,?,?)
            ON CONFLICT(kind,recipe_id) DO UPDATE SET document=excluded.document""",
                  (kind, recipe_id, json.dumps(traits)))
    return traits


def lock(path, day, kind=None, rid=None):
    day = mem.day_value(day)
    with mem.write(path) as c:
        migrate(c, 3, PROFILE_SCHEMA)
        if kind is None and rid is None:
            c.execute("DELETE FROM bridge_meal_lock WHERE day=?", (day,))
        else:
            c.execute("""INSERT INTO bridge_meal_lock VALUES(?,?,?)
                ON CONFLICT(day) DO UPDATE SET kind=excluded.kind,recipe_id=excluded.recipe_id""", (day, kind, rid))


def load_profile(c):
    if analytics.exists(c, "bridge_profile"):
        stored = c.execute("SELECT document FROM bridge_profile WHERE id=1").fetchone()
        if stored:
            return json.loads(stored[0])
    return normalize_profile({})


def profile(path):
    with mem.connection(path, True) as c:
        mem.assert_schema(c)
        return load_profile(c)


def snapshot(path, start, end):
    with mem.connection(path, True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        rules, periods = analytics.policies(c)
        recipes = {(r["kind"], r["id"]): dict(r) for r in c.execute("SELECT * FROM recipe ORDER BY kind,id")}
        for key, recipe in recipes.items():
            rule = rules.get(key)
            category = rule["category"] if rule else "technical" if analytics.suggested_technical(recipe["title"]) else "unclassified"
            recipe.update(category=category, excluded=category == "technical" or bool(rule and rule["excluded"]),
                          traits={}, collection_score=0)
        if analytics.exists(c, "bridge_recipe_detail"):
            for kind, rid, payload in c.execute("SELECT kind,recipe_id,payload FROM bridge_recipe_detail WHERE payload IS NOT NULL"):
                detail = json.loads(payload)
                recipe = recipes[kind, rid]
                names = [item.get("normalized_name") or item.get("name") for item in detail.get("ingredients", [])]
                recipe["traits"]["ingredients"] = [analytics.norm(name) for name in names if name]
                # The pinned SDK exposes total_time in seconds. Yield and nutrition basis can be ambiguous.
                seconds = detail.get("timing_source", {}).get("total_time")
                if type(seconds) in (int, float) and 0 < seconds <= 86400:
                    recipe["traits"]["minutes"] = math.ceil(seconds / 60)
                active = detail.get("timing_source", {}).get("active_time")
                if type(active) in (int,float) and 0 < active <= 86400:
                    recipe["traits"]["active_minutes"] = math.ceil(active / 60)
                if detail.get("equipment"):
                    recipe["traits"]["equipment"] = [analytics.norm(item) for item in detail["equipment"] if isinstance(item,str)]
        if analytics.exists(c, "bridge_recipe_traits"):
            for kind, rid, data in c.execute("SELECT * FROM bridge_recipe_traits"):
                recipe = recipes[kind, rid]
                traits = json.loads(data)
                recipe["traits"].update(traits)
                category = traits.get("category")
                if recipe["category"] == "unclassified" and category in analytics.CATEGORY:
                    recipe["category"] = category
                    recipe["excluded"] |= category == "technical"
        if analytics.exists(c, "bridge_collection_recipe"):
            for kind, rid, function in c.execute("""SELECT r.kind,r.recipe_id,b.function FROM bridge_collection_recipe r
                    JOIN bridge_collection b ON b.source=r.source AND b.id=r.collection_id"""):
                score = {"favorites": 4, "weekday": 2, "discovery": 1}.get(function, 0)
                recipe = recipes[kind, rid]
                recipe["collection_score"] = max(recipe["collection_score"], score)
        history = defaultdict(list)
        for day, kind, rid in c.execute("SELECT day,kind,recipe_id FROM planned_observation WHERE day<? ORDER BY day", (start,)):
            if not any(p["start_day"] <= day <= p["end_day"] for p in periods):
                history[day].append((kind, rid))
        locks = {}
        if analytics.exists(c, "bridge_meal_lock"):
            locks = {day: (kind, rid) for day, kind, rid in c.execute(
                "SELECT * FROM bridge_meal_lock WHERE day BETWEEN ? AND ?", (start, end))}
        profile = load_profile(c)
        if analytics.exists(c, "bridge_stock"):
            from family_supply import stocks
            from family_needs import registry
            ingredients, aliases, _ = registry(c)
            confirmed = {x["ingredient_id"] for x in stocks(c) if not x["review_due"] and (
                x["level"] in ("sufficient", "abundant") or (x["quantity"] or 0)>0 or x["pieces"])}
            names = {alias for alias, identity in aliases.items() if identity in confirmed}
            names.update(analytics.norm(ingredients[i]["name"]) for i in confirmed)
            profile["available_ingredients"] = sorted(names | set(profile.get("available_ingredients",())))
        persisted = {}
        if analytics.exists(c, "bridge_selected_meal"):
            from family_calendar import read_day
            for (day,) in c.execute("SELECT day FROM bridge_selected_meal WHERE day BETWEEN ? AND ?", (start,end)):
                state = read_day(c,day)
                if state["components"] or state["source"] in ("manual","legacy_import"):
                    persisted[day] = state
        return recipes, history, locks, profile, persisted


def signals(history, start, recipes):
    frequency, latest, months, pairs = Counter(), {}, Counter(), Counter()
    for day, keys in history.items():
        for key in keys:
            frequency[key] += analytics.age_weight((start - dt.date.fromisoformat(day)).days)
            latest[key] = day
            months[key, day[5:7]] += 1
        sides = [k for k in keys if recipes[k]["category"] in ("side", "sauce")]
        mains = [k for k in keys if recipes[k]["category"] in ("main", "unclassified")]
        if len(keys) <= 50:
            pairs.update((main, side) for main in mains for side in sides)
    return frequency, latest, months, pairs


def screen(recipe, settings):
    traits = recipe["traits"]
    tags = set(traits.get("tags", ()))
    ingredients = set(traits.get("ingredients", ()))
    if recipe["excluded"] or {traits.get("category"), recipe["category"]}.intersection(settings.get("excluded_categories", ())):
        return None
    if tags.intersection(settings.get("excluded_tags", ())) or any(
        f" {blocked} " in f" {ingredient} "
        for blocked in settings.get("excluded_ingredients", ()) for ingredient in ingredients
    ):
        return None
    if settings.get("equipment") and set(traits.get("equipment", ())) - set(settings["equipment"]):
        return None
    if settings.get("max_minutes") and traits.get("minutes") is not None and traits["minutes"] > settings["max_minutes"]:
        return None
    if settings.get("max_kcal") and traits.get("kcal_per_portion") is not None and traits["kcal_per_portion"] > settings["max_kcal"]:
        return None
    cautions = []
    for field, setting in (("minutes", "max_minutes"), ("kcal_per_portion", "max_kcal"),
                           ("portions", "portions"), ("ingredients", "excluded_ingredients")):
        if settings.get(setting) and not traits.get(field):
            cautions.append("unknown_" + field)
    if settings.get("excluded_tags") and not tags:
        cautions.append("unknown_tags")
    if settings.get("equipment") and "equipment" not in traits:
        cautions.append("unknown_equipment")
    return cautions


def score(recipe, key, date, settings, frequency, latest, months, diversity, cautions):
    traits = recipe["traits"]
    last = latest.get(key)
    elapsed = (date - dt.date.fromisoformat(last)).days if last else None
    score = 2 * math.log1p(frequency[key]) + recipe["collection_score"]
    score += min(months[key, date.strftime("%m")], 4) * .25
    if elapsed is not None and elapsed < 21:
        score -= (21 - elapsed) / 7
    for tag in ("protein", "cuisine", "technique"):
        if traits.get(tag):
            score -= diversity[tag, traits[tag]] * 1.75
    score += len(set(traits.get("tags", ())).intersection(settings.get("preferred_tags", ())))
    score += len(set(traits.get("ingredients", ())).intersection(settings.get("available_ingredients", ()))) * .25
    score += len(set(traits.get("tags", ())).intersection(settings.get("shopping_preferences", ()))) * .5
    if settings.get("portions") and traits.get("portions"):
        score -= min(abs(settings["portions"] - traits["portions"]), 8) * .25
    return score - len(cautions) * .5


def generate(path, start_day, days=7):
    start = dt.date.fromisoformat(mem.day_value(start_day))
    if type(days) is not int or not 1 <= days <= 90:
        raise ValueError("Horizon de 1 à 90 jours requis")
    end = (start + dt.timedelta(days=days-1)).isoformat()
    recipes, history, locks, profile, persisted = snapshot(path, start_day, end)
    frequency, latest, months, pairs = signals(history, start, recipes)
    scenarios = {}
    for mode, novel_days in MODES.items():
        diversity, used, meals = Counter(), Counter(), []
        for offset in range(days):
            if offset % 7 == 0:
                diversity.clear()
            date = start + dt.timedelta(days=offset)
            day = date.isoformat()
            context = next((x for x in profile["contexts"] if x["start"] <= day <= x["end"]), {})
            settings = {**profile, **{k: context[k] for k in ("portions", "max_minutes") if context.get(k)}}
            want_novel = ((offset + 1) * novel_days // 7) != (offset * novel_days // 7)
            key = locks.get(day)
            meal = {"date": day, "context": context.get("kind"), "locked": key is not None,
                    "main": None, "side": None, "warnings": []}
            existing = persisted.get(day)
            if existing:
                meal.update(main=existing["main"],side=existing["side"],components=existing["components"],
                            preserved=True, warnings=["locked_recipe_conflicts_with_profile"] if existing["lock_conflict"] else [])
                if existing["main"]:
                    ref=(existing["main"]["kind"],existing["main"]["id"])
                    meal["familiar"]=ref in latest
                    used[ref]+=1
                meals.append(meal)
                continue
            if key is None and context.get("kind") not in ("travel", "absence"):
                candidates = []
                for ref, recipe in recipes.items():
                    if recipe["category"] not in ("main", "unclassified"):
                        continue
                    cautions = screen(recipe, settings)
                    if cautions is None:
                        continue
                    quality = score(recipe, ref, date, settings, frequency, latest, months, diversity, cautions)
                    candidates.append(((ref not in latest) != want_novel, used[ref], -quality, ref))
                if candidates:
                    key = min(candidates)[-1]
            if key is not None:
                recipe = recipes[key]
                cautions = screen(recipe, settings)
                meal["warnings"] = cautions if cautions is not None else ["locked_recipe_conflicts_with_profile"]
                if meal["locked"] and context.get("kind") in ("travel", "absence"):
                    meal["warnings"].append("locked_during_absence")
                meal["main"] = {k: recipe[k] for k in ("kind", "id", "title")}
                meal["familiar"] = key in latest
                used[key] += 1
                for tag in ("protein", "cuisine", "technique"):
                    if value := recipe["traits"].get(tag):
                        diversity[tag, value] += 1
                if cautions is not None:
                    sides = sorted(((-n, side) for (main, side), n in pairs.items() if main == key and n >= 2))
                    for negative_count, side in sides:
                        side_cautions = screen(recipes[side], settings)
                        if side_cautions is not None:
                            meal["side"] = {k: recipes[side][k] for k in ("kind", "id", "title")}
                            meal["side"]["historical_same_day_count"] = -negative_count
                            meal["warnings"].extend(side_cautions)
                            break
            elif context.get("kind") not in ("travel", "absence"):
                meal["warnings"].append("no_eligible_recipe")
            meals.append(meal)
        scenarios[mode] = meals
    return {"start": start_day, "days": days, "scenarios": scenarios,
            "revisions": {mode: revision(meals) for mode, meals in scenarios.items()},
            "source": "local_sqlite", "semantics": "planned_occurrences; verify dietary suitability and composite meal totals"}


def revision(meals):
    return hashlib.sha256(json.dumps(meals, sort_keys=True).encode()).hexdigest()


def select_scenario(path, start, days, mode, expected_revision):
    if mode not in MODES or not isinstance(expected_revision, str):
        raise ValueError("Sélection invalide")
    with mem.write(path) as c:
        # Reserve the write before reading to prevent concurrent profile or lock edits.
        meals = generate(path, start, days)["scenarios"][mode]
        if revision(meals) != expected_revision:
            raise ValueError("Scénario périmé")
        migrate(c, 5, CHOICE_SCHEMA)
        from family_calendar import touch, read_day
        for meal in meals:
            current=read_day(c,meal["date"])
            # A saved locked meal retains its entire composition across scenario changes.
            if current["components"] or current["source"] in ("manual","legacy_import"):
                continue
            if not meal["main"] and not meal["side"]:
                continue
            main, side = meal["main"] or {}, meal["side"] or {}
            c.execute("""INSERT INTO bridge_selected_meal VALUES(?,?,?,?,?,?)
                ON CONFLICT(day) DO UPDATE SET mode=excluded.mode, main_kind=excluded.main_kind,
                main_id=excluded.main_id, side_kind=excluded.side_kind, side_id=excluded.side_id""",
                      (meal["date"], mode, main.get("kind"), main.get("id"), side.get("kind"), side.get("id")))
            touch(c,meal["date"],"scenario")
    return {"mode": mode, "days": days}


def selected(path, start, end):
    start, end = mem.day_value(start), mem.day_value(end)
    if not 0 <= (dt.date.fromisoformat(end) - dt.date.fromisoformat(start)).days < 90:
        raise ValueError("Horizon invalide")
    with mem.connection(path, True) as c:
        mem.assert_schema(c)
        if not analytics.exists(c, "bridge_selected_meal"):
            return []
        return [dict(r) for r in c.execute("""SELECT p.day,p.mode,m.title AS main,s.title AS side
            FROM bridge_selected_meal p LEFT JOIN recipe m ON m.kind=p.main_kind AND m.id=p.main_id
            LEFT JOIN recipe s ON s.kind=p.side_kind AND s.id=p.side_id
            WHERE p.day BETWEEN ? AND ? ORDER BY p.day""", (start, end))]
