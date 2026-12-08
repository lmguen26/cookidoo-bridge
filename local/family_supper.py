"""Weekly supper proposals. Only explicit calendar writes affect downstream demand."""
from collections import Counter, defaultdict
import datetime as dt
import json

import family_analytics as ana
import family_calendar as cal
from family_catalog import migrate
import family_cooklang as cooklang
import family_memory as mem
import family_planner as planner
from local_cookidoo import media, safe_url

SCHEMA = ("""CREATE TABLE bridge_supper_week(
    sunday TEXT PRIMARY KEY, revision TEXT NOT NULL, confirmed_at TEXT NOT NULL) STRICT""",)


def week_dates(sunday):
    start = dt.date.fromisoformat(mem.day_value(sunday))
    if start.weekday() != 6:
        raise ValueError("Choisir un dimanche")
    return [(start + dt.timedelta(days=i)).isoformat() for i in range(7)]


def ref(recipe):
    return {k: recipe[k] for k in ("kind", "id", "title")}


def eligible_main(recipe):
    if recipe["category"] == "main":
        return True
    if recipe["category"] != "unclassified":
        return False
    title = ana.norm(recipe["title"])
    return not title.startswith(("sauce ", "condiment ", "vinaigrette ", "dessert ",
                                 "sirop ", "bouillon ", "fond de ", "pate a tarte ",
                                 "mayonnaise ", "ketchup ", "dressing ", "stock "))


def composition(main, side_keys, recipes, settings):
    """Only attach a historically associated component to a known incomplete main."""
    first = recipes[main]
    traits = first["traits"]
    warnings = planner.screen(first, settings) or []
    components = [ref(first)]
    selected = [traits]
    if traits.get("complete_meal") is False:
        curated = [(r["kind"],r["id"]) for r in traits.get("complements",())]
        compatible = list(dict.fromkeys([*curated,*side_keys]))
        for category in ("side", "sauce"):
            for key in compatible:
                recipe = recipes.get(key)
                if not recipe or recipe["category"] != category or planner.screen(recipe, settings) is None:
                    continue
                if category == "sauce" and len(components) == 1:
                    continue
                next_traits = [*selected, recipe["traits"]]
                if any(settings.get(limit) and sum(x.get(metric) or 0 for x in next_traits) > settings[limit]
                       for metric, limit in (("minutes","max_minutes"),("active_minutes","max_active_minutes"),
                                             ("kcal_per_portion","max_kcal"))):
                    continue
                components.append(ref(recipe))
                selected = next_traits
                if key not in curated:
                    warnings.append("Association historique à vérifier.")
                break
        if len(components) == 1:
            warnings.append("Accompagnement à déterminer.")
    elif traits.get("complete_meal") is None:
        warnings.append("Composition du repas à vérifier.")
    totals = {}
    for field in ("minutes", "active_minutes", "kcal_per_portion"):
        values = [item.get(field) for item in selected]
        totals[field] = sum(values) if all(value is not None for value in values) else None
    warnings.append("Équilibre nutritionnel à vérifier." if totals["kcal_per_portion"] is None
                    else "Calories par portion disponibles; équilibre du repas à vérifier.")
    equipment = [set(item.get("equipment", ())) for item in selected]
    usage = Counter(label for group in equipment for label in group)
    capacity = settings.get("equipment_capacity", {})
    if len(equipment) > 1 and (any(not value for value in equipment) or
                               any(count>capacity.get(label,1) for label,count in usage.items())):
        warnings.append("Utilisation simultanée des équipements à vérifier.")
    return {"components":components,"warnings":warnings,"totals":totals}


def week(path, sunday, rotation=0):
    if type(rotation) is not int or not 0 <= rotation <= 100:
        raise ValueError("Régénération invalide")
    dates = week_dates(sunday)
    start = dt.date.fromisoformat(sunday)
    recipes, history, _, profile, _ = planner.snapshot(path, sunday, dates[-1])
    frequency, latest, months, pairs = planner.signals(history, start, recipes)
    sides = defaultdict(list)
    for (main, side), count in sorted(pairs.items(), key=lambda item: (-item[1], item[0])):
        if count >= 2:
            sides[main].append(side)
    with mem.connection(path, True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        state = [cal.read_day(c, day) for day in dates]
        confirmed = c.execute("SELECT revision FROM bridge_supper_week WHERE sunday=?", (sunday,)).fetchone() if ana.exists(c,"bridge_supper_week") else None
        keys = {(row["kind"],row["recipe_id"]) for row in c.execute("SELECT kind,recipe_id FROM bridge_recipe_detail WHERE payload IS NOT NULL")} if ana.exists(c,"bridge_recipe_detail") else []
    scenarios = {}
    used_refs = {(item["kind"],item["id"]) for row in state for item in row["components"]}
    for mode, novel_days in planner.MODES.items():
        diversity, used, reusable = Counter(), Counter(), set()
        days = []
        for offset, row in enumerate(state):
            day = row["day"]
            date = dt.date.fromisoformat(day)
            context = next((x for x in profile["contexts"] if x["start"] <= day <= x["end"]), {})
            settings = {**profile, **{k: context[k] for k in ("portions","max_minutes") if context.get(k)}}
            want_novel = (offset+1)*novel_days//7 != offset*novel_days//7
            candidates = []
            chosen = row["components"][0] if row["components"] else None
            chosen_key = (chosen["kind"],chosen["id"]) if chosen else None
            if not row["locked"] and context.get("kind") not in ("travel","absence"):
                for key, recipe in recipes.items():
                    if not eligible_main(recipe) or key == chosen_key:
                        continue
                    cautions = planner.screen(recipe, settings)
                    active = recipe["traits"].get("active_minutes")
                    if cautions is None or (active and settings.get("max_active_minutes") and active > settings["max_active_minutes"]):
                        continue
                    ingredients = set(recipe["traits"].get("ingredients",()))
                    score = planner.score(recipe,key,date,settings,frequency,latest,months,diversity,cautions)
                    score += min(len(reusable & ingredients),3)*.25
                    candidates.append(((key not in latest)!=want_novel,used[key],-score,key))
            ranked = sorted(candidates)
            options = []
            if ranked:
                best = [item for item in ranked if item[0] == ranked[0][0]]
                # Rotate only within the best strategy tier; keep a fallback for sparse catalogues.
                pivot = rotation % len(best)
                ranked = best[pivot:] + best[:pivot] + ranked[len(best):]
                for entry in ranked[:2]:
                    key = entry[-1]
                    proposal = composition(key,sides[key],recipes,settings)
                    options.append(proposal)
                    used_refs.update((item["kind"],item["id"]) for item in proposal["components"])
                if not chosen_key:
                    chosen_key = ranked[0][-1]
            if chosen_key and chosen_key in recipes:
                used[chosen_key] += 1
                traits = recipes[chosen_key]["traits"]
                reusable.update(traits.get("ingredients",()))
                for field in ("protein","cuisine","technique"):
                    if traits.get(field):
                        diversity[field,traits[field]] += 1
            days.append({"day":day,"options":options})
        scenarios[mode] = days
    counts = Counter(k for entries in history.values() for k in entries)
    metadata = [dict(ref(recipes[k]),familiar=bool(counts[k]),assignments=counts[k],
                     last_planned=latest.get(k),cached=k in keys)
                for k in sorted(used_refs) if k in recipes]
    return {"start":sunday,"days":state,"strategies":scenarios,"recipes":metadata,
            "confirmed": bool(confirmed and confirmed[0] == planner.revision([x["etag"] for x in state]))}


def confirm(path, sunday, revisions):
    days = week_dates(sunday)
    with mem.write(path) as c:
        state = [cal.read_day(c,day) for day in days]
        if [row["etag"] for row in state] != revisions:
            raise cal.Conflict("La semaine a changé. Actualisez avant de confirmer.")
        migrate(c,12,SCHEMA)
        c.execute("""INSERT INTO bridge_supper_week VALUES(?,?,?)
            ON CONFLICT(sunday) DO UPDATE SET revision=excluded.revision,confirmed_at=excluded.confirmed_at""",
            (sunday,planner.revision(revisions),mem.utc()))
    return {"confirmed":True}


def recipe_card(path, kind, rid):
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        row = c.execute("SELECT * FROM recipe WHERE kind=? AND id=?", (kind,rid)).fetchone()
        if row is None:
            raise ValueError("Recette inconnue")
        stored = c.execute("SELECT payload,next_attempt,fetched_at FROM bridge_recipe_detail WHERE kind=? AND recipe_id=?",
                           (kind,rid)).fetchone() if ana.exists(c,"bridge_recipe_detail") else None
        detail = json.loads(stored["payload"]) if stored and stored["payload"] else {}
        trait = c.execute("SELECT document FROM bridge_recipe_traits WHERE kind=? AND recipe_id=?",
                          (kind,rid)).fetchone() if ana.exists(c,"bridge_recipe_traits") else None
        traits = json.loads(trait[0]) if trait else {}
        rules,_ = ana.policies(c)
        rule = rules.get((kind,rid),{})
        today=dt.date.today().isoformat()
        other = c.execute("""SELECT q.kind,q.recipe_id AS id,r.title,COUNT(*) AS occurrences
            FROM planned_observation p JOIN planned_observation q ON p.day=q.day
            JOIN recipe r ON r.kind=q.kind AND r.id=q.recipe_id
            WHERE p.kind=? AND p.recipe_id=? AND p.day<? AND (q.kind<>p.kind OR q.recipe_id<>p.recipe_id)
            GROUP BY q.kind,q.recipe_id,r.title HAVING COUNT(*)>=2
            ORDER BY occurrences DESC,r.title LIMIT 8""",(kind,rid,today)).fetchall()
        count,last = c.execute("SELECT count(*),max(day) FROM planned_observation WHERE kind=? AND recipe_id=? AND day<?",
                               (kind,rid,today)).fetchone()
        external = kind=="unknown" and rid.startswith("cook-")
        if external:
            rows, servings,_ = cooklang.ingredient_entries(c,dict(row))
            detail = {"ingredients":rows or [],"servings":servings}
            approved = c.execute("SELECT approved_version FROM bridge_cook_document WHERE id=?",(rid,)).fetchone() if ana.exists(c,"bridge_cook_document") else None
            if approved and approved[0]:
                version = cooklang.get_version(c,rid,approved[0])
                parsed=json.loads(version["indexed"])["parsed"]
                detail["equipment"] = [item["name"] for item in parsed.get("cookware",[])]
                detail["description"] = parsed.get("metadata",{}).get("map",{}).get("description")
                sections = {"ingredient":"ingredients","cookware":"cookware","timer":"timers"}
                instructions=[]
                for section in parsed.get("sections",[]):
                    for step in section.get("content",[]):
                        if step.get("type")!="step":
                            continue
                        fragments=[]
                        for item in step["value"]["items"]:
                            if item["type"]=="text":
                                fragments.append(item["value"])
                            elif item["type"] in sections:
                                values=parsed.get(sections[item["type"]],[])
                                index=item.get("index",0)
                                if 0<=index<len(values):
                                    fragments.append(values[index].get("name") or ("minuterie" if item["type"]=="timer" else ""))
                        instructions.append("".join(fragments))
                detail["instructions"]=instructions
    timing=detail.get("timing_source",{})
    def minutes(field):
        value=timing.get(field)
        return round(value/60,1) if type(value) in (int,float) and 0<value<=86400 else None
    image=media(detail)["image"]
    link=safe_url(detail.get("url"))
    if not link and kind=="official" and mem.OFFICIAL.fullmatch(rid):
        link="https://cookidoo.ca/recipes/recipe/fr-CA/"+rid
    if not link and kind=="created" and mem.ID.fullmatch(rid):
        # Same locale and path as cookidoo-api's created recipe URL builder.
        link="https://cookidoo.ca/created-recipes/fr-CA/"+rid
    category = rule.get("category",traits.get("category","unclassified"))
    return {**dict(row),"category":category,"image":image,"url":link,
            "active_minutes":traits.get("active_minutes") or minutes("active_time") or minutes("preparation_time"),
            "minutes":traits.get("minutes") or minutes("total_time"),
            "portions":traits.get("portions") or detail.get("servings"),
            "kcal_per_portion":traits.get("kcal_per_portion"),
            "equipment":traits.get("equipment") or detail.get("equipment") or [],
            "ingredients":detail.get("ingredients") or [],"nutrition":detail.get("nutrition"),
            "instructions":detail.get("instructions") or [],"description":detail.get("description"),
            "associations":[dict(x) for x in other],"assignments":count,"last_planned":last,
            "can_refresh": kind in ("official","created") and (not stored or stored["next_attempt"] <= mem.utc()),
            "source":detail.get("source") or ("cooklang" if external else None),
            "cached_at":detail.get("source_observed_at") or (stored["fetched_at"] if stored else None)}


def refresh_card(path, connection, kind, rid):
    current = recipe_card(path,kind,rid)
    if not connection.connected or not current["can_refresh"]:
        return current
    from family_catalog import DETAIL_SCHEMA, remember_browsed
    now = dt.datetime.now(dt.timezone.utc)
    retry = (now + dt.timedelta(minutes=15)).isoformat()
    with mem.write(path) as c:
        migrate(c,2,DETAIL_SCHEMA)
        claimed = c.execute("""INSERT INTO bridge_recipe_detail VALUES(?,?,NULL,NULL,?,NULL)
            ON CONFLICT(kind,recipe_id) DO UPDATE SET next_attempt=excluded.next_attempt
            WHERE bridge_recipe_detail.next_attempt<=?""",(kind,rid,retry,now.isoformat())).rowcount
    if claimed:
        try:
            result = connection.run("details",{"kind":kind,"id":rid,"refresh":True})
            result_ref = result.get("recipe",{})
            if (result_ref.get("kind"),result_ref.get("id")) == (kind,rid):
                remember_browsed(path,"details",result)
        except Exception:
            # Previously cached display data remains usable; the claim bounds retry traffic.
            pass
    return recipe_card(path,kind,rid)
