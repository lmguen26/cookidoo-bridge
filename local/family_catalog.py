"""Additive private catalog storage and bounded read-only import jobs."""
import asyncio
import datetime as dt
import hashlib
import json

import family_memory as mem
from local_cookidoo import diagnostic, plain, recipe_rows

SOURCES = ("personal", "managed", "created")
FUNCTIONS = ("unclassified", "favorites", "weekday", "occasion", "discovery", "archive")
SCHEMA = (
    """CREATE TABLE bridge_collection(
        source TEXT NOT NULL, id TEXT NOT NULL, title TEXT NOT NULL,
        function TEXT NOT NULL DEFAULT 'unclassified',
        PRIMARY KEY(source,id)) STRICT""",
    """CREATE TABLE bridge_collection_recipe(
        source TEXT NOT NULL, collection_id TEXT NOT NULL,
        kind TEXT NOT NULL, recipe_id TEXT NOT NULL,
        PRIMARY KEY(source,collection_id,kind,recipe_id),
        FOREIGN KEY(source,collection_id) REFERENCES bridge_collection(source,id),
        FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""",
    """CREATE TABLE bridge_catalog_cursor(
        source TEXT PRIMARY KEY, page INTEGER NOT NULL, status TEXT NOT NULL,
        updated_at TEXT NOT NULL) STRICT""",
    """CREATE TABLE bridge_catalog_page(
        source TEXT NOT NULL REFERENCES bridge_catalog_cursor(source) ON DELETE CASCADE,
        fingerprint TEXT NOT NULL, PRIMARY KEY(source,fingerprint)) STRICT""",
)
DETAIL_SCHEMA = (
    """CREATE TABLE bridge_recipe_detail(
        kind TEXT NOT NULL, recipe_id TEXT NOT NULL,
        payload TEXT CHECK(payload IS NULL OR json_valid(payload)),
        fetched_at TEXT, next_attempt TEXT NOT NULL, error TEXT,
        PRIMARY KEY(kind,recipe_id),
        FOREIGN KEY(kind,recipe_id) REFERENCES recipe(kind,id)) STRICT""",
)


def migrate(c, version, statements):
    # Independent feature versions preserve existing v1 memory readers.
    c.execute("CREATE TABLE IF NOT EXISTS bridge_migration(version INTEGER PRIMARY KEY) STRICT")
    if not c.execute("SELECT 1 FROM bridge_migration WHERE version=?", (version,)).fetchone():
        for statement in statements:
            c.execute(statement)
        c.execute("INSERT INTO bridge_migration VALUES(?)", (version,))


def classify(path, source, collection_id, function):
    if source not in SOURCES or function not in FUNCTIONS:
        raise ValueError("Classification invalide")
    with mem.write(path) as c:
        migrate(c, 1, SCHEMA)
        if not c.execute("UPDATE bridge_collection SET function=? WHERE source=? AND id=?",
                         (function, source, collection_id)).rowcount:
            raise ValueError("Collection inconnue")


def collection_page(raw, source):
    if not isinstance(raw, list):
        raise ValueError("Page de collections invalide")
    if source == "created":
        recipes = [{"id": item["id"], "kind": "created",
                    "title": item.get("name") or item.get("title") or item["id"]} for item in raw]
        return [("created", "Recettes créées", recipes)]
    result = []
    for item in raw:
        cid, title = item["id"], item["name"]
        if not isinstance(cid, str) or not 1 <= len(cid) <= 200 or not isinstance(title, str) or not 1 <= len(title) <= 500:
            raise ValueError("Collection invalide")
        recipes = [{"id": row["id"], "kind": "official", "title": row["name"]}
                   for row in recipe_rows(item)]
        result.append((cid, title, recipes))
    return result


def save_page(path, source, page, raw):
    collections = collection_page(raw, source)
    fingerprint = hashlib.sha256(json.dumps(sorted({x[0] for x in collections})).encode()).hexdigest()
    with mem.write(path) as c:
        cursor = c.execute("SELECT page,status FROM bridge_catalog_cursor WHERE source=?", (source,)).fetchone()
        if cursor["page"] != page or cursor["status"] != "pending":
            return cursor["status"], cursor["page"]
        seen = c.execute("SELECT 1 FROM bridge_catalog_page WHERE source=? AND fingerprint=?",
                         (source, fingerprint)).fetchone()
        status = "observed" if not raw else "repeated_page" if seen else "pending"
        if status != "repeated_page":
            for cid, title, recipes in collections:
                c.execute("""INSERT INTO bridge_collection(source,id,title) VALUES(?,?,?)
                    ON CONFLICT(source,id) DO UPDATE SET title=excluded.title""", (source, cid, title))
                for recipe in recipes:
                    kind, rid = mem.upsert_recipe(c, recipe)
                    c.execute("INSERT OR IGNORE INTO bridge_collection_recipe VALUES(?,?,?,?)",
                              (source, cid, kind, rid))
            if source == "created":
                status = "snapshot_unverified"
            elif raw:
                c.execute("INSERT INTO bridge_catalog_page VALUES(?,?)", (source, fingerprint))
                page += 1
        c.execute("UPDATE bridge_catalog_cursor SET page=?,status=?,updated_at=? WHERE source=?",
                  (page, status, mem.utc(), source))
    return status, page


async def import_collections(path, api, source, max_pages=5, restart=False, delay=.35):
    if source not in SOURCES or type(max_pages) is not int or not 1 <= max_pages <= 10:
        raise ValueError("Import invalide")
    with mem.write(path) as c:
        migrate(c, 1, SCHEMA)
        if restart:
            c.execute("DELETE FROM bridge_catalog_cursor WHERE source=?", (source,))
        c.execute("INSERT OR IGNORE INTO bridge_catalog_cursor VALUES(?,0,'pending',?)", (source, mem.utc()))
        page, status = c.execute("SELECT page,status FROM bridge_catalog_cursor WHERE source=?", (source,)).fetchone()
    method = {"personal": "get_custom_collections", "managed": "get_managed_collections",
              "created": "list_custom_recipes"}[source]
    for index in range(max_pages):
        if status != "pending":
            break
        if index:
            await asyncio.sleep(delay)
        try:
            read = getattr(api, method)
            raw = plain(await (read() if page == 0 else read(page=page)))
            status, page = save_page(path, source, page, raw)
        except Exception as error:
            return {"status": "retryable", "next_page": page, "error": diagnostic(error)}
    return {"status": status, "next_page": page}


def catalog(path):
    with mem.connection(path, True) as c:
        mem.assert_schema(c)
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name='bridge_collection'").fetchone():
            return {"collections": [], "imports": []}
        collections = [dict(row) for row in c.execute("""
             SELECT b.*, count(r.recipe_id) AS recipe_count FROM bridge_collection b
             LEFT JOIN bridge_collection_recipe r ON r.source=b.source AND r.collection_id=b.id
             GROUP BY b.source,b.id ORDER BY b.source,b.title,b.id""")]
        return {"collections": collections, "imports": [dict(row) for row in c.execute(
            "SELECT * FROM bridge_catalog_cursor ORDER BY source")]}


async def enrich(path, reader, limit=10, delay=.75):
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("Lot de 1 à 50 recettes requis")
    with mem.write(path) as c:
        migrate(c, 2, DETAIL_SCHEMA)
        rows = list(c.execute("""SELECT r.kind,r.id FROM recipe r
            LEFT JOIN bridge_recipe_detail d ON d.kind=r.kind AND d.recipe_id=r.id
            WHERE r.kind IN ('official','created') AND (d.next_attempt IS NULL OR d.next_attempt<=?)
            ORDER BY (d.next_attempt IS NOT NULL),
              (SELECT count(*) FROM planned_observation p WHERE p.kind=r.kind AND p.recipe_id=r.id) DESC,
              r.kind,r.id LIMIT ?""", (mem.utc(), limit)))
    succeeded = failed = 0
    for index, (kind, rid) in enumerate(rows):
        if index:
            await asyncio.sleep(delay)
        try:
            payload = await reader.details(rid, kind)
            now = mem.utc()
            if (payload.get("id"), payload.get("kind")) != (rid, kind):
                raise ValueError("Détail inattendu")
            payload = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        except Exception as error:
            failed += 1
            retry = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=1)).isoformat()
            with mem.write(path) as c:
                c.execute("""INSERT INTO bridge_recipe_detail VALUES(?,?,NULL,NULL,?,?)
                    ON CONFLICT(kind,recipe_id) DO UPDATE SET next_attempt=excluded.next_attempt,error=excluded.error""",
                          (kind, rid, retry, diagnostic(error)))
        else:
            succeeded += 1
            refresh = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=30)).isoformat()
            with mem.write(path) as c:
                c.execute("""INSERT INTO bridge_recipe_detail VALUES(?,?,?,?,?,NULL)
                    ON CONFLICT(kind,recipe_id) DO UPDATE SET payload=excluded.payload,
                    fetched_at=excluded.fetched_at,next_attempt=excluded.next_attempt,error=NULL""",
                          (kind, rid, payload, now, refresh))
    return {"attempted": len(rows), "succeeded": succeeded, "failed": failed, **detail_progress(path)}


def detail_progress(path):
    with mem.connection(path, True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        eligible = c.execute("SELECT count(*) FROM recipe WHERE kind IN ('official','created')").fetchone()[0]
        cached = errors = 0
        if c.execute("SELECT 1 FROM sqlite_master WHERE name='bridge_recipe_detail'").fetchone():
            cached, errors = c.execute("""SELECT count(payload),count(error) FROM bridge_recipe_detail""").fetchone()
    return {"eligible": eligible, "cached": cached, "without_cache": eligible - cached, "errors": errors}


def instruction_text(raw):
    from html.parser import HTMLParser

    class TextOnly(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.parts=[]

        def handle_data(self,text):
            self.parts.append(text)

    steps=raw.get("instructions",[])
    if not steps and isinstance(raw.get("steps"),list):
        steps=raw["steps"]
    if not steps:
        steps=[step for group in raw.get("step_groups",[]) if isinstance(group,dict)
               for step in group.get("steps",[])]
    if not isinstance(steps,list):
        return []
    result=[]
    for step in steps[:100]:
        if isinstance(step,dict):
            step=step.get("formatted_text") or step.get("text") or step.get("description")
        if isinstance(step,str):
            parser=TextOnly()
            parser.feed(step[:4000])
            text=" ".join(" ".join(parser.parts).split())
            if text:
                result.append(text)
    return result


def remember_browsed(path, action, payload):
    """Index bounded references returned by the existing explorer; no additional API call."""
    rows, detail = [], None
    if action == "search":
        rows = [dict(r,kind="official",title=r.get("name")) for r in payload.get("recipes",[])[:20]]
    elif action in ("collections","managed"):
        rows = [dict(r,kind="official",title=r.get("name"))
                for group in payload.get("items",[]) for r in group.get("recipes",[])][:500]
    elif action == "created":
        rows = [{**r,"kind":"created","id":r.get("id"),"title":r.get("name") or r.get("title")}
                for r in payload.get("items",[])[:500] if isinstance(r,dict)]
    elif action in ("discover","cookidough_discover"):
        rows = payload.get("recipes",[])[:20]
    elif action == "details":
        ref = payload.get("recipe")
        if isinstance(ref,dict) and ref.get("title"):
            rows = [ref]
            raw = payload.get("data",{})
            detail = {**ref,"timing_source":{key:raw[key] for key in ("total_time","active_time","preparation_time")
                                           if key in raw},
                      "equipment":raw.get("tools") or [],
                      "instructions":instruction_text(raw),
                      "description":raw.get("description") if isinstance(raw.get("description"),str) else None,
                      "source_observed_at":mem.utc()}
            if (ref.get("kind")=="created" and isinstance(raw.get("unit_text"),str)
                and raw["unit_text"].strip().casefold() in ("portion","portions","serving","servings")
                and type(raw.get("serving_size")) is int and 1<=raw["serving_size"]<=100):
                detail["servings"]=raw["serving_size"]
    valid = []
    for row in rows:
        try:
            mem.recipe_value(row)
            valid.append(row)
        except ValueError:
            continue
    if not valid:
        return
    with mem.write(path) as c:
        for row in valid:
            mem.upsert_recipe(c,row)
        if not detail and action in ("search","collections","managed","created","cookidough_discover"):
            from local_cookidoo import media
            migrate(c,2,DETAIL_SCHEMA)
            for row in valid:
                assets = media(row)
                if not any(assets.values()) and action!="cookidough_discover":
                    continue
                starter = {"kind":row["kind"],"id":row["id"],"source":"cookidough" if action=="cookidough_discover" else "cookidoo_listing",**assets}
                previous=c.execute("SELECT payload FROM bridge_recipe_detail WHERE kind=? AND recipe_id=?",
                                   (row["kind"],row["id"])).fetchone()
                if previous and previous[0]:
                    current=json.loads(previous[0])
                    additions={key:value for key,value in assets.items() if value and not current.get(key)}
                    if additions:
                        c.execute("UPDATE bridge_recipe_detail SET payload=? WHERE kind=? AND recipe_id=?",
                                  (json.dumps({**current,**additions}),row["kind"],row["id"]))
                elif not previous:
                    c.execute("INSERT INTO bridge_recipe_detail VALUES(?,?,?,?,?,NULL)",
                              (row["kind"],row["id"],json.dumps(starter),mem.utc(),mem.utc()))
        if detail:
            migrate(c,2,DETAIL_SCHEMA)
            prior=c.execute("SELECT payload FROM bridge_recipe_detail WHERE kind=? AND recipe_id=?",
                            (detail["kind"],detail["id"])).fetchone()
            if prior and prior[0]:
                previous=json.loads(prior[0])
                for key in ("image","url"):
                    if not detail.get(key) and previous.get(key):
                        detail[key]=previous[key]
            refresh=(dt.datetime.now(dt.timezone.utc)+dt.timedelta(days=30)).isoformat()
            c.execute("""INSERT INTO bridge_recipe_detail VALUES(?,?,?,?,?,NULL)
                ON CONFLICT(kind,recipe_id) DO UPDATE SET payload=excluded.payload,
                fetched_at=excluded.fetched_at,next_attempt=excluded.next_attempt,error=NULL""",
                (detail["kind"],detail["id"],json.dumps(detail,ensure_ascii=False,allow_nan=False),mem.utc(),refresh))
