"""Local Cookidoo UI with explicitly confirmed calendar additions. No credentials on disk."""
import asyncio
import concurrent.futures
import dataclasses
import datetime as dt
import enum
import getpass
import html
import json
import re
import unicodedata
import math
import secrets
import threading
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import aiohttp
from cookidoo_api import Cookidoo
from cookidoo_api.types import CookidooConfig, CookidooLocalizationConfig

HOST = "127.0.0.1"
PORT = 8766
TOKEN = secrets.token_urlsafe(24)
MAX_PAGES = 50


def diagnostic(error):
    # Never print exception text: it may contain credentials, URLs or tokens.
    status = getattr(error, 'status', None)
    if not isinstance(status, int):
        status = getattr(error, 'status_code', None)
    return type(error).__name__ + (f' (HTTP {status})' if isinstance(status, int) and 100 <= status <= 599 else '')

def plain(value):
    if dataclasses.is_dataclass(value):
        return plain(dataclasses.asdict(value))
    if hasattr(value, "model_dump"):
        return plain(value.model_dump())
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, enum.Enum):
        return plain(value.value)
    if isinstance(value, (dt.date, dt.datetime)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)

def safe_url(value, photo=False):
    if not isinstance(value,str):
        return None
    try:
        p=urllib.parse.urlsplit(value)
        host=p.hostname or ""
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443):
            return None
        allowed=("cookidoo.ca","cookidoo.com","tmecosys.com")
        if any(host==d or host.endswith("."+d) for d in allowed):
            if photo or host=="cookidoo.ca" or host.endswith(".cookidoo.ca"):
                return value
    except ValueError:
        pass
    return None

def media(data):
    return {"image":next((u for k in ("thumbnail","image","image_url","imageUrl") if (u:=safe_url(data.get(k),True))),None),
            "url":safe_url(data.get("url"))}

def recipe_rows(value):
    """Extract stable IDs and names only; never infer cooking history."""
    rows = {}
    def walk(v):
        if isinstance(v, dict):
            rid = v.get("id", v.get("recipe_id", v.get("recipeId")))
            name = v.get("name", v.get("title"))
            if isinstance(rid, str) and isinstance(name, str) and re.fullmatch(r"r[0-9]+", rid):
                seconds = v.get("total_time")
                image = media(v)["image"]
                row = {"id": rid, "name": name, "minutes": seconds / 60 if isinstance(seconds, (int,float)) and not isinstance(seconds,bool) else None}
                if image:
                    row["image"] = image
                if media(v)["url"]:
                    row["url"] = media(v)["url"]
                previous = rows.setdefault(rid, row)
                if image and not previous.get("image"):
                    previous["image"] = image
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(plain(value))
    return list(rows.values())

def normalize_name(name):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", name.casefold()) if not unicodedata.combining(c)).split())

def parse_amount(description):
    """Preserve ranges and culinary units, without guessing densities or yield."""
    if not isinstance(description, str):
        return None, None, None
    text = normalize_name(description).replace("–", "-").replace("—", "-")
    number = r"\d+(?:[.,]\d+)?"
    match = re.fullmatch(rf"({number})(?:\s*(?:-|a|to)\s*({number}))?\s*(.*)", text)
    if not match:
        return None, None, None
    low = float(match[1].replace(",", "."))
    high = float(match[2].replace(",", ".")) if match[2] else None
    unit = re.sub(r"^de\s+", "", match[3].strip())
    aliases = {"": "unité", "g": "g", "kg": "kg", "ml": "ml", "cl": "cl", "dl": "dl", "l": "l", "oz": "oz", "lb": "lb",
               "tl": "tsp", "el": "tbsp", "tsp": "tsp", "c. a cafe": "tsp", "c. a the": "tsp", "tbsp": "tbsp", "c. a soupe": "tbsp",
               "pinch": "pinch", "pincee": "pinch", "pincees": "pinch", "sprig": "sprig", "sprigs": "sprig", "cube": "cube", "cubes": "cube", "litre": "l", "litres": "l", "brin": "sprig", "brins": "sprig", "branche": "sprig", "branches": "sprig",
               "unite": "unité", "unites": "unité"}
    if unit not in aliases or not math.isfinite(low) or low <= 0 or low > 1e7 or (high is not None and (not math.isfinite(high) or high < low or high > 1e7)):
        return None, None, None
    return low, high, aliases[unit]

def ingredient_amount(description):
    low, high, unit = parse_amount(description)
    return (low, unit) if high is None else (None, None)

def ingredient_record(item):
    if not isinstance(item, dict) or not isinstance(item.get("name"), str) or not item["name"].strip():
        return None
    name = item["name"].strip()
    description = item.get("description")
    description = description if isinstance(description, str) else ""
    quantity, quantity_max, unit = parse_amount(description)
    return {"source_id": item.get("id") if isinstance(item.get("id"), str) else None,
            "name": name, "normalized_name": normalize_name(name),
            "original_description": description,
            "preparation": item.get("preparation") if isinstance(item.get("preparation"), str) else None,
            "quantity": quantity, "quantity_max": quantity_max, "unit": unit,
            "quantity_status": "parsed_needs_review" if quantity is not None else "unresolved"}

def nutrition_source(data):
    # Preserve source groups verbatim, without assuming per-serving or converting units.
    groups=data.get("nutrition_groups")
    if not isinstance(groups,(list,dict)) or not groups:
        return None
    return {"source":"cookidoo","groups":groups}

def recipe_details(data, rid):
    data = plain(data)
    if not isinstance(data, dict):
        raise ValueError("Unexpected recipe detail format")
    items = data.get("ingredients")
    rows = []
    if isinstance(items, list):
        rows = [r for i in items if (r := ingredient_record(i)) is not None]
    servings = data.get("serving_size")
    servings = servings if isinstance(servings, int) and not isinstance(servings, bool) and servings > 0 else None
    return {"source": "cookidoo", "kind": "official", "id": rid,
            "title": data.get("name") if isinstance(data.get("name"), str) else None, **media(data), "nutrition":nutrition_source(data),
            "servings": None, "yield_value": servings, "yield_unit": None, "ingredients": rows,
            "ingredient_status": "review_required" if rows else "unavailable",
            "unrecognized_ingredient_count": len(items)-len(rows) if isinstance(items,list) else None}

def created_details(data, rid):
    data = plain(data)
    if not isinstance(data, dict) or data.get("id") != rid:
        raise ValueError("Création inconnue")
    rows = []
    items = data.get("ingredients")
    for line in items if isinstance(items, list) else []:
        if not isinstance(line, str) or not line.strip():
            continue
        # Free text: parse only explicit recognized leading units, not bare counts.
        match = re.fullmatch(r"(\d+(?:[.,]\d+)?(?:\s*[-–]\s*\d+(?:[.,]\d+)?)?\s*(?:kg|g|ml|cl|dl|l|oz|lb|tsp|tbsp|c\.\s*à\s*(?:thé|café|soupe)|pincées?|branches?|brins?|sprigs?|cubes?|litres?))\s+(.+)", line.strip(), re.I)
        name = match[2] if match else line.strip()
        # Recognize explicit leading counts only for a narrow noun list.
        count = re.fullmatch(r"(\d+)\s+(œufs?|oeufs?|eggs?|carottes?|oignons?|échalotes?|gousses? d[’\x27]ail)(.*)",line.strip(),re.I) if not match else None
        q, high, unit = parse_amount(match[1]) if match else (None, None, None)
        if count:
            q, high, unit = float(count[1]), None, "unité"
            name = count[2]+count[3]
        rows.append({"source_id": None, "name": name, "normalized_name": normalize_name(name),
                     "original_description": line, "preparation": None,
                     "quantity": q, "quantity_max": high, "unit": unit,
                     "quantity_status": "parsed_needs_review" if q is not None else "unresolved"})
    value = data.get("serving_size")
    value = value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else None
    return {"source":"cookidoo", "kind":"created", "id":rid, "title":data.get("name") or data.get("title"), **media(data), "nutrition":nutrition_source(data),
            "servings":None, "yield_value":value, "yield_unit":None, "ingredients":rows,
            "ingredient_status":"review_required" if rows else "unavailable",
            "unrecognized_ingredient_count":len(items)-len(rows) if isinstance(items,list) else None}

async def pages(method):
    result, seen = [], set()
    for page in range(MAX_PAGES):
        try:
            # First call reproduces the successful standalone probe exactly.
            batch = plain(await (method() if page == 0 else method(page=page)))
        except Exception as error:
            print(f"  Collections, page {page}: {diagnostic(error)}", flush=True)
            if result:
                return result, False
            raise
        print(f"  Collections, page {page}: {len(batch) if isinstance(batch,list) else '?'} résultats", flush=True)
        if not isinstance(batch, list):
            raise ValueError("Format de collections inattendu")
        if not batch:
            return result, True
        fresh = [x for x in batch if isinstance(x, dict) and x.get("id") not in seen]
        if not fresh:
            return result, False
        for x in fresh:
            seen.add(x.get("id"))
        result.extend(fresh)
        await asyncio.sleep(.35)
    return result, False

def calendar_snapshot(data, day):
    """Fail closed unless the SDK returns an identifiable day and both ID lists."""
    data = plain(data)
    if not isinstance(data, list):
        raise ValueError("Format de calendrier inconnu")
    matches = [d for d in data if isinstance(d,dict) and d.get("id")==day.isoformat()]
    if len(matches)!=1:
        raise ValueError("Date absente ou ambiguë dans le calendrier")
    d=matches[0]
    if not isinstance(d.get("recipes"),list) or not isinstance(d.get("customer_recipe_ids"),list):
        raise ValueError("Liste de recettes incomplète")
    result={}
    for r in d["recipes"]:
        if not isinstance(r,dict) or not isinstance(r.get("id"),str) or not isinstance(r.get("is_custom",False),bool):
            raise ValueError("Entrée de calendrier inconnue")
        kind="created" if r.get("is_custom") else "official"
        rid=r["id"]
        if not re.fullmatch(r"r[0-9]{1,20}" if kind=="official" else r"[A-Za-z0-9_-]{1,100}",rid):
            raise ValueError("Identifiant de calendrier inconnu")
        result[(kind,rid)]={"kind":kind,"id":rid,"title":r.get("name") or r.get("title") or rid,**media(r)}
    for rid in d["customer_recipe_ids"]:
        if not isinstance(rid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",rid):
            raise ValueError("Identifiant de création inconnu")
        result.setdefault(("created",rid),{"kind":"created","id":rid,"title":rid})
    return result

def calendar_window(data, anchor):
    """Normalize a successful rolling seven-day response, including omitted empty days.

    The SDK's my-week-from-date returns myDays; omitted empty days are documented
    by the Cookidoo MCP integration. Reject unknown rows, duplicates and dates
    outside the requested window rather than mistaking them for free days.
    """
    data=plain(data)
    if not isinstance(data,list):
        raise ValueError("Format de calendrier inconnu")
    end=anchor+dt.timedelta(days=6)
    result={}
    for row in data:
        if not isinstance(row,dict) or not isinstance(row.get("id"),str):
            raise ValueError("Entrée de calendrier inconnue")
        try:
            day=dt.date.fromisoformat(row["id"])
        except ValueError:
            raise ValueError("Date de calendrier invalide") from None
        if day.isoformat()!=row["id"] or not anchor<=day<=end:
            raise ValueError("Date hors de la période demandée")
        if day in result:
            raise ValueError("Date absente ou ambiguë dans le calendrier")
        result[day]=calendar_snapshot([row],day)
    return {anchor+dt.timedelta(days=i):result.get(anchor+dt.timedelta(days=i),{}) for i in range(7)}

def calendar_diagnostic(error):
    # Only explicitly authored validation messages may reach the browser.
    allowed={"Format de calendrier inconnu","Date absente ou ambiguë dans le calendrier","Liste de recettes incomplète","Entrée de calendrier inconnue","Identifiant de calendrier inconnu","Identifiant de création inconnu","Date de calendrier invalide","Date hors de la période demandée"}
    if isinstance(error,ValueError) and str(error) in allowed:
        return str(error)
    return diagnostic(error)

def sunday_of(day):
    return day-dt.timedelta(days=(day.weekday()+1)%7)

def calendar_day(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ValueError("Date invalide")
    day=dt.date.fromisoformat(value)
    today=dt.date.today()
    if not today<=day<=today+dt.timedelta(days=90):
        raise ValueError("Choisir une date entre aujourd'hui et les 90 prochains jours")
    return day

class Bridge:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.session = None
        self.api = None
        self.lock = None
        self.initial = {}
        self.detail_cache = {}
        self.calendar_pending = None
        self.calendar_uncertain = set()
    def run(self, coro):
        future = asyncio.run_coroutine_threadsafe(coro, self.loop)
        try:
            return future.result(timeout=180)
        except concurrent.futures.TimeoutError:
            future.cancel()
            raise TimeoutError("Délai de réponse dépassé")
    async def connect(self, email, password):
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
        self.lock = asyncio.Lock()
        cfg = CookidooConfig(email=email, password=password, localization=CookidooLocalizationConfig(country_code="ca",language="fr-CA",url="https://cookidoo.ca/foundation/fr-CA"))
        self.api = Cookidoo(self.session, cfg=cfg)
        await self.api.login()
    async def calendar_read(self,day):
        data=await self.api.get_recipes_in_calendar_week(day)
        rows=calendar_window(data,day)[day]
        for key,row in rows.items():
            if key[0]=="created":
                record=next((r for r in self.initial.get("created",[]) if isinstance(r,dict) and r.get("id")==key[1]),None)
                if record:
                    row["title"]=record.get("name") or row["title"]
        return rows

    async def calendar_week(self,day):
        start=sunday_of(day)
        end=start+dt.timedelta(days=6)
        try:
            window=calendar_window(await self.api.get_recipes_in_calendar_week(start),start)
            reason=None
        except Exception as error:
            window={}
            reason=calendar_diagnostic(error)
            print("  Lecture semaine : "+reason,flush=True)
        days=[]
        for offset in range(7):
            date=start+dt.timedelta(days=offset)
            known=date in window
            rows=window.get(date,{})
            entries=[]
            for key,row in rows.items():
                kind,rid=key
                record=None
                if kind=="created":
                    record=next((r for r in self.initial.get("created",[]) if isinstance(r,dict) and r.get("id")==rid),None)
                else:
                    record=self.detail_cache.get(rid,{}).get("recipe")
                entry=dict(row)
                if record:
                    entry["title"]=record.get("name") or record.get("title") or entry["title"]
                    entry.update(media(record))
                entries.append(entry)
            days.append({"date":date.isoformat(),"known":known,"entries":entries,"reason":None if known else reason})
        return {"start":start.isoformat(),"end":end.isoformat(),"days":days,"complete":all(d["known"] for d in days)}

    async def calendar_preview(self,args):
        self.calendar_pending=None
        day=calendar_day(args.get("date"))
        rid,kind=args.get("id"),args.get("kind")
        if kind not in ("official","created") or not isinstance(rid,str) or not re.fullmatch(r"r[0-9]{1,20}" if kind=="official" else r"[A-Za-z0-9_-]{1,100}",rid):
            raise ValueError("Recette invalide")
        if kind=="created":
            record=next((r for r in self.initial.get("created",[]) if isinstance(r,dict) and r.get("id")==rid),None)
            if record is None:
                raise ValueError("Création inconnue")
            title=record.get("name") or rid
        else:
            detail=self.detail_cache.get(rid)
            if detail is None:
                data=plain(await self.api.get_recipe_details(rid))
                detail={"data":data,"recipe":recipe_details(data,rid)}
                self.detail_cache[rid]=detail
            title=detail["recipe"].get("title") or rid
        try:
            rows=await self.calendar_read(day)
        except Exception as error:
            return {"date":day.isoformat(),"title":title,"status":"blocked","confirmation":None,"entries":[],"reason":calendar_diagnostic(error)}
        key=(kind,rid)
        if key in rows:
            self.calendar_uncertain.discard((day,key))
        result={"date":day.isoformat(),"title":title,"entries":list(rows.values()),"status":"ready","confirmation":None}
        if key in rows:
            result["status"]="already_present"
        elif (day,key) in self.calendar_uncertain:
            result["status"]="uncertain"
        elif rows and args.get("allow_existing") is not True:
            result["status"]="occupied"
        else:
            token=secrets.token_urlsafe(24)
            self.calendar_pending=(token,time.monotonic()+120,day,key,title,frozenset(rows))
            result["confirmation"]=token
        return result

    async def calendar_confirm(self,args):
        pending=self.calendar_pending
        self.calendar_pending=None
        token=args.get("confirmation")
        if not pending or not isinstance(token,str) or not secrets.compare_digest(token,pending[0]) or time.monotonic()>pending[1]:
            raise ValueError("Confirmation absente, utilisée ou expirée")
        _,_,day,key,title,before=pending
        calendar_day(day.isoformat())
        try:
            current=await self.calendar_read(day)
        except Exception as error:
            return {"status":"blocked","date":day.isoformat(),"title":title,"reason":calendar_diagnostic(error)}
        if key in current:
            return {"status":"already_present","date":day.isoformat(),"title":title,"entries":list(current.values())}
        if frozenset(current)!=before:
            return {"status":"changed","date":day.isoformat(),"title":title,"entries":list(current.values())}
        if (day,key) in self.calendar_uncertain:
            return {"status":"uncertain","date":day.isoformat(),"title":title}
        self.calendar_uncertain.add((day,key))
        kind,rid=key
        mutation_error=None
        try:
            if kind=="created":
                await self.api.add_custom_recipes_to_calendar(day,[rid])
            else:
                await self.api.add_recipes_to_calendar(day,[rid])
        except Exception as error:
            mutation_error=diagnostic(error)
            print("  Écriture calendrier : "+mutation_error,flush=True)
        # Never retry a mutation automatically, even if the response failed.
        try:
            after=await self.calendar_read(day)
        except Exception as error:
            print("  Vérification calendrier : "+diagnostic(error),flush=True)
            return {"status":"uncertain","date":day.isoformat(),"title":title,"reason":("Écriture : "+mutation_error+" ; " if mutation_error else "")+"Relecture : "+calendar_diagnostic(error)}
        if key in after and before <= frozenset(after):
            self.calendar_uncertain.discard((day,key))
            return {"status":"verified","date":day.isoformat(),"title":title,"entries":list(after.values())}
        return {"status":"uncertain","date":day.isoformat(),"title":title,"entries":list(after.values()),"reason":("Écriture : "+mutation_error+" ; " if mutation_error else "")+"Recette absente après relecture"}

    async def query(self, action, args):
        async with self.lock:
            if action == "calendar_compare":
                dates=args.get("dates")
                if not isinstance(dates,list) or not 1<=len(dates)<=91:
                    raise ValueError("Liste de dates invalide")
                requested=sorted({calendar_day(value) for value in dates})
                weeks={}
                for date in requested:
                    start=sunday_of(date)
                    if start not in weeks:
                        weeks[start]=await self.calendar_week(date)
                days={d["date"]:d for week in weeks.values() for d in week["days"]}
                return {"days":[days[d.isoformat()] for d in requested]}
            if action == "calendar_preview":
                return await self.calendar_preview(args)
            if action == "calendar_confirm":
                return await self.calendar_confirm(args)
            if action == "collections":
                data, complete = await pages(self.api.get_custom_collections)
                return {"items": [{"name": c.get("name"), "recipes": recipe_rows(c)} for c in data], "complete": complete}
            if action == "managed":
                if "managed" in self.initial:
                    data, complete = self.initial["managed"], False
                else:
                    data, complete = await pages(self.api.get_managed_collections)
                return {"items": [{"name": c.get("name"), "recipes": recipe_rows(c)} for c in data], "complete": complete}
            if action == "created":
                if "created" in self.initial:
                    return {"items": self.initial["created"]}
                return {"items": plain(await self.api.list_custom_recipes())}
            if action == "week":
                day = dt.date.fromisoformat(args.get("date",dt.date.today().isoformat()))
                return await self.calendar_week(day)
            if action == "search":
                q = args.get("q","").strip()[:120]
                if not q:
                    raise ValueError("Saisir un terme de recherche")
                data = plain(await self.api.search_recipes(q, page_size=5))
                return {"recipes": recipe_rows(data), "data": data}
            if action == "discover":
                from history_readonly import HistoryReader
                source=args.get("source","recommendations")
                if source not in ("recommendations","bookmarks"):
                    raise ValueError("Source de découverte invalide")
                return await HistoryReader(self.api,self.session).discovery(source,limit=10)
            if action == "details":
                rid = args.get("id","")
                if args.get("kind") == "created":
                    if not isinstance(rid,str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}",rid):
                        raise ValueError("Identifiant de création invalide")
                    items = self.initial.get("created", [])
                    record = next((x for x in items if isinstance(x,dict) and x.get("id")==rid), None)
                    if record is None or args.get("refresh") is True:
                        record = plain(await self.api.get_custom_recipe(rid))
                    return {"data": record, "recipe": created_details(record,rid)}
                if not re.fullmatch(r"r[0-9]+",rid):
                    raise ValueError("Identifiant de recette officielle invalide")
                if rid not in self.detail_cache or args.get("refresh") is True:
                    data = plain(await self.api.get_recipe_details(rid))
                    self.detail_cache[rid] = {"data": data, "recipe": recipe_details(data, rid)}
                return self.detail_cache[rid]
            raise ValueError("Action inconnue")
    async def probe(self):
        checks = [
            ("collections", self.api.get_custom_collections),
            ("managed", self.api.get_managed_collections),
            ("created", self.api.list_custom_recipes),
            ("week", lambda: self.api.get_recipes_in_calendar_week(dt.date.today())),
            ("search", lambda: self.api.search_recipes("poulet", page_size=5)),
        ]
        for name, action in checks:
            try:
                data = await action()
                if name in ("managed", "created"):
                    self.initial[name] = plain(data)
                    print(f"  {name}: OK ({len(self.initial[name])} entrées en mémoire)", flush=True)
                else:
                    print(f"  {name}: OK", flush=True)
            except Exception as error:
                print(f"  {name}: {diagnostic(error)}", flush=True)
            await asyncio.sleep(.5)

    def close(self):
        if self.session:
            self.run(self.session.close())
        self.loop.call_soon_threadsafe(self.loop.stop)
        self.thread.join(timeout=3)

PAGE = """<!doctype html><html lang="fr-CA"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Cookidoo Bridge 0.6.4.3</title>
<style>
.log-verified,.log-already_present{color:#17613b}.log-blocked,.log-uncertain{color:#955311}#journalRows{max-height:290px;overflow:auto;font-size:13px}#journalRows p{margin:5px 0}.recipe-tray{background:#e8eee7;border-radius:12px;padding:12px;margin:12px 0}.draft-entry{background:#edf4ec;border:1px dashed #739982;border-radius:8px;padding:8px;margin:10px 0}.draft-entry button,.assign-day{width:100%;margin:4px 0}.week-grid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:8px;margin:14px 0;align-items:stretch}.week-grid .week-day{margin:0;min-height:230px;padding:10px;overflow-wrap:anywhere}.week-day h3{font-size:15px}.week-day.today{border:2px solid #34765b}.week-day select{font-size:12px;padding:7px}.week-day button{font-size:12px;padding:7px}.week-day .week-entry img{width:100%;height:80px;margin:0 0 5px}@media(max-width:850px){.week-grid{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:450px){.week-grid{grid-template-columns:1fr}.week-grid .week-day{min-height:0}}.week-day{margin:12px 0}.week-day select{width:100%;margin:8px 0}.week-entry{padding:8px 0}.week-entry img{width:70px;height:70px;vertical-align:middle;margin-right:10px}.nutrition-group{border-bottom:1px solid #dce4db;padding:5px}.nutrition-group p{margin:3px 0}.ingredients{padding-left:20px}.ingredients li{margin:7px 0}.review{color:#805a20}.exportbar{background:white;padding:14px;border-radius:12px;margin:10px 0}
*{box-sizing:border-box}body{font:16px system-ui;background:#f5f4ee;color:#22392e;max-width:1100px;margin:auto;padding:20px}h1{margin:0;color:#17483d;font-size:28px}p{line-height:1.5}small{color:#63726a}button,input,select{font:inherit;padding:11px;border:1px solid #bacbc1;border-radius:10px;background:white;color:inherit}button{cursor:pointer;font-weight:600}button:disabled{opacity:.5;cursor:wait}button:hover,button.active{background:#17483d;color:white}nav,.toolbar,.actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}nav{margin:22px 0}.toolbar{padding:14px;background:#e8eee7;border-radius:12px;margin:12px 0}.toolbar input{flex:1;min-width:180px}#q{width:min(100%,420px)}#status{min-height:24px}article{background:white;border:1px solid #dce4db;border-radius:14px;overflow:hidden;padding:14px}article img{width:100%;height:145px;object-fit:cover;border-radius:8px}article h3{font-size:17px;margin:8px 0}article p{font-size:14px;margin:7px 0}article .actions{margin-top:10px}article button,article a{font-size:13px}article a{color:#17483d}details{background:#fff;border-radius:10px;padding:12px;margin:8px 0}summary{cursor:pointer;font-weight:600}pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px}input{max-width:100%}.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(235px,1fr));gap:12px;margin:12px 0}.placeholder{height:90px;background:#edf1e9;display:grid;place-items:center;color:#526b58;font-size:13px;border-radius:8px}.selected{border:2px solid #34765b}.pill{font-size:12px;color:#526b58}.notice{color:#526b58;font-size:13px}@media(max-width:500px){body{padding:12px}.cards{grid-template-columns:1fr}button{padding:10px}}
</style>
<header><h1>Cookidoo Bridge</h1><small>V0.6.4.3 · session locale · ajout au calendrier sur confirmation</small></header>
<nav id="nav"><button data-action="collections">Mes collections</button><button data-action="managed">Collections Cookidoo</button><button data-action="created">Mes créations</button><button data-action="week">Ma semaine</button><button data-action="selection" id="selectionBtn">Sélection (0)</button></nav>
<form id="search"><div class="actions"><input id="q" placeholder="Poulet, saumon, lentilles…" required maxlength="120"><button id="searchBtn">Rechercher sur Cookidoo</button><button type="button" id="resetSearch">Réinitialiser la recherche</button></div></form>
<div class="toolbar"><input id="filter" placeholder="Filtrer les résultats affichés" aria-label="Filtre local"><select id="duration" aria-label="Durée maximale"><option value="">Toutes les durées</option><option value="30">30 min ou moins</option><option value="45">45 min ou moins</option><option value="60">60 min ou moins</option></select><select id="sort" aria-label="Tri"><option value="original">Ordre d'origine</option><option value="name">Titre A–Z</option><option value="time">Durée croissante</option></select></div>
<label>Date du calendrier <input type="date" id="day"></label><section id="calendarPanel" hidden class="exportbar"></section><details id="syncJournal" class="exportbar"><summary>Journal de synchronisation (0)</summary><p>Historique local, sans identifiants de connexion.</p><div class="actions"><button id="copyJournal">Copier le journal</button><button id="clearJournal">Effacer le journal</button></div><div id="journalRows" role="log" aria-live="polite"></div></details><p id="storageNotice" class="notice">Brouillons locaux · aucune écriture automatique.</p><p id="status" role="status">Choisir une section ou lancer une recherche.</p><main id="results"></main>
<script>
const token=TOKEN_PLACEHOLDER;
const out=document.querySelector('#results'),status=document.querySelector('#status');
const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text||'';return n};
const day=document.querySelector('#day');const now=new Date();day.value=[now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
let busy=false,current=null,cache=new Map(),selected=new Map(),photoCache=new Map(),photoQueue=[],photoRunning=false,viewEpoch=0;
const norm=v=>String(v||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
const selectionBtn=document.querySelector('#selectionBtn');
function raw(v){const d=node('details');d.append(node('summary','Données techniques'),node('pre',JSON.stringify(v,null,2)));return d}
function nutritionPanel(n){const section=node('section');section.append(node('h3','Nutrition'));if(!n||!n.groups){section.append(node('p','Données nutritionnelles non fournies.'));return section}section.append(node('small','Valeurs Cookidoo · base de référence et unités originales, sans conversion.'));function showValue(value,parent,label=''){if(value===null||value===undefined)return;if(Array.isArray(value)){for(const item of value){const group=node('div');group.className='nutrition-group';showValue(item,group,label);parent.append(group)}}else if(typeof value==='object'){for(const [key,item] of Object.entries(value))showValue(item,parent,key)}else{const row=node('p',(label?label+' : ':'')+String(value));parent.append(row)}}showValue(n.groups,section);return section}
function detailPanel(d){const section=node('section');const r=d.recipe;section.append(node('h3','Ingrédients'),node('p',r.yield_value!=null?'Rendement source : '+r.yield_value+' (unité à confirmer)':'Rendement non disponible'));if(!r.ingredients.length)section.append(node('p','Aucun ingrédient structuré retourné.'));else{const ul=node('ul');ul.className='ingredients';for(const i of r.ingredients){const li=node('li',i.name+(i.original_description?' — '+i.original_description:'')+(i.preparation?' · '+i.preparation:''));const small=node('small',i.quantity===null?' · quantité à vérifier':' · '+i.quantity+(i.quantity_max!=null?'–'+i.quantity_max:'')+' '+i.unit+' (à vérifier)');small.className='review';li.append(small);ul.append(li)}section.append(ul)}if(r.unrecognized_ingredient_count)section.append(node('p',r.unrecognized_ingredient_count+' lignes non reconnues'));section.append(nutritionPanel(r.nutrition),raw(d.data));return section}
async function exportSelection(button){if(busy||!selected.size)return;busy=true;button.disabled=true;const recipes=[],failures=[];const batch=[...selected.values()];try{for(const r of batch){status.textContent='Lecture '+(recipes.length+failures.length+1)+' / '+batch.length+' : '+r.name;try{if(!cache.has('detail:'+(r.kind||'official')+':'+r.id)){cache.set('detail:'+(r.kind||'official')+':'+r.id,await call('details',{id:r.id,kind:r.kind||'official'}));await new Promise(resolve=>setTimeout(resolve,500))}const detail=cache.get('detail:'+(r.kind||'official')+':'+r.id).recipe;recipes.push({...detail,title:detail.title||r.name,image:detail.image||r.image||null,url:detail.url||r.url||null})}catch(e){failures.push({id:r.id,kind:r.kind||'official',title:r.name,error:'detail_unavailable'})}}const payload={version:'1.4',source:'cookidoo',generated_at:new Date().toISOString(),recipes,failures};const blob=new Blob([JSON.stringify(payload,null,2)],{type:'application/json'});const url=URL.createObjectURL(blob);const a=node('a');a.href=url;a.download='cookidoo-selection.json';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);status.textContent=recipes.length+' recettes exportées · '+failures.length+' échecs · quantités à valider'}finally{busy=false;button.disabled=false;void drainPhotos()}}
function recipeKey(r){return (r.kind||"official")+":"+r.id}
function clearFilters(){document.querySelector("#filter").value="";document.querySelector("#duration").value="";document.querySelector("#sort").value="original"}
function resetSearch(){if(busy){status.textContent="Une opération est en cours. Réessayer après sa fin.";return}closeCalendar();clearFilters();document.querySelector("#q").value="";viewEpoch++;photoQueue=[];current=null;out.replaceChildren();document.querySelectorAll("#nav button").forEach(b=>b.classList.remove("active"));status.textContent="Nouvelle recherche · "+selected.size+" recettes conservées";document.querySelector("#q").focus()}
function updateSelection(){selectionBtn.textContent='Sélection ('+selected.size+')';if(activeRecipe&&!selected.has(activeRecipe))activeRecipe=null;saveDraft()}
function visible(rows){const q=norm(document.querySelector('#filter').value),max=Number(document.querySelector('#duration').value),sort=document.querySelector('#sort').value;let a=rows.filter(r=>norm(r.name).includes(q)&&(!max||(Number.isFinite(r.minutes)&&r.minutes<=max)));if(sort==='name')a.sort((x,y)=>x.name.localeCompare(y.name,'fr'));if(sort==='time')a.sort((x,y)=>(x.minutes??Infinity)-(y.minutes??Infinity));return a}
function card(r){const known=photoCache.get(recipeKey(r));if(known)r={...r,...known};const a=node('article');if(selected.has((r.kind||'official')+':'+r.id))a.classList.add('selected');a.append(placeholder());if(safeMedia(r.image))setPhoto(a,r.image,r.name);else if(r.kind!=='created')observePhoto(a,r);a.append(node('h3',r.name),node('p',r.minutes==null?'Durée non disponible':r.minutes+' min'));const bar=node('div');bar.className='actions';const choose=node('button',selected.has((r.kind||'official')+':'+r.id)?'Retirer':'Sélectionner');choose.onclick=()=>{if(selected.has((r.kind||'official')+':'+r.id))selected.delete((r.kind||'official')+':'+r.id);else selected.set((r.kind||'official')+':'+r.id,{id:r.id,kind:r.kind||'official',name:r.name,minutes:r.minutes??null,image:r.image||null,url:r.url||null});updateSelection();if(current?.action==='selection')render();else{choose.textContent=selected.has((r.kind||'official')+':'+r.id)?'Retirer':'Sélectionner';a.classList.toggle('selected',selected.has((r.kind||'official')+':'+r.id))}};const b=node('button','Détails');b.onclick=async()=>{if(busy)return;busy=true;b.disabled=true;try{if(!cache.has('detail:'+(r.kind||'official')+':'+r.id))cache.set('detail:'+(r.kind||'official')+':'+r.id,await call('details',{id:r.id,kind:r.kind||'official'}));const previous=a.querySelector('.recipe-detail');if(previous){previous.hidden=!previous.hidden}else{const result=cache.get('detail:'+(r.kind||'official')+':'+r.id);rememberMedia(r,result.recipe);setPhoto(a,result.recipe.image,r.name);const d=detailPanel(result);d.className='recipe-detail';a.append(d)}}catch(e){status.textContent=e.message}finally{busy=false;b.disabled=false;void drainPhotos()}};const plan=node('button','Ajouter à ma semaine');plan.onclick=()=>pickForWeek(r);bar.append(choose,b,plan);const url=safeRecipe(r.url)||(r.kind!=='created'?'https://cookidoo.ca/recipes/recipe/fr-CA/'+r.id:null);if(url){const link=node('a','Cookidoo');link.href=url;link.target='_blank';link.rel='noopener noreferrer';bar.append(link)}a.append(bar);return a}
const calendarPanel=document.querySelector('#calendarPanel');
function closeCalendar(){if(batchRunning)return;calendarPanel.hidden=true;calendarPanel.replaceChildren()}
function calendarMessage(code){return ({ready:'Date libre. Confirmer pour ajouter la recette.',already_present:'Cette recette est déjà planifiée. Aucun ajout.',occupied:'Cette date contient déjà des recettes. Pour ce premier essai, choisir une date libre.',changed:'Le calendrier a changé depuis l’aperçu. Aucun ajout.',verified:'Ajout confirmé par une nouvelle lecture Cookidoo.',blocked:'Bloquée : aucune écriture.',missing:'Écart : recette retirée depuis la dernière confirmation. Aucun nouvel envoi.',sending:'Envoi interrompu ou non confirmé.',uncertain:'Résultat incertain. Vérifier dans Cookidoo avant tout nouvel essai. Aucun nouvel envoi automatique.'})[code]||'Résultat inconnu'}
function displayCalendar(data){calendarPanel.hidden=false;calendarPanel.replaceChildren(node('h3',data.title+' — '+data.date),node('p',calendarMessage(data.status)));if(data.entries?.length){const ul=node('ul');for(const r of data.entries)ul.append(node('li',r.title+' · '+(r.kind==='created'?'création':'officielle')));calendarPanel.append(ul)}const close=node('button','Fermer');close.onclick=closeCalendar;calendarPanel.append(close)}
function journalRender(){const panel=document.querySelector('#syncJournal'),rows=document.querySelector('#journalRows');panel.querySelector('summary').textContent='Journal de synchronisation ('+journal.length+')';rows.replaceChildren();for(const item of journal.slice(-60).reverse()){const p=node('p',item.time+' · '+item.message);p.className='log-'+(item.status||'info');rows.append(p)}}
function logSync(message,status='info'){journal.push({time:new Date().toLocaleString('fr-CA'),message,status});journal=journal.slice(-200);journalRender();document.querySelector('#syncJournal').open=true;saveDraft()}
function syncKey(date,r){return date+'|'+recipeKey(r)}
function compareState(item,remote){const previous=syncRecords.get(syncKey(item.date,item.recipe));if(!remote?.known)return 'unknown';if(remote.entries.some(r=>recipeKey(r)===recipeKey(item.recipe)))return 'present';if(remote.entries.length)return 'conflict';if(['uncertain','sending'].includes(previous?.status))return 'uncertain';if(['verified','already_present','missing'].includes(previous?.status))return 'missing';return 'ready'}
const comparisonLabels={present:'Déjà présente — aucun ajout',conflict:'Conflit — autre recette présente',missing:'Écart — recette précédemment confirmée, maintenant absente',unknown:'Lecture impossible',uncertain:'Envoi antérieur incertain',ready:'Libre — ajout possible'};
function compareSummary(items,days){return items.map(item=>({...item,remote:days.get(item.date),state:compareState(item,days.get(item.date))}))}
async function comparePlan(items,label){if(busy||batchRunning)return;closeCalendar();calendarPanel.hidden=false;calendarPanel.append(node('h3','Rapprochement '+label),node('p','Lecture seule · aucun changement dans Cookidoo.'));if(!items.length){calendarPanel.append(node('p','Aucune affectation actuelle ou future.'));return}busy=true;const revision=planRevision;try{const today=isoLocal(new Date()),limit=shiftDate(today,90),dates=[...new Set(items.map(x=>x.date).filter(d=>d>=today&&d<=limit))],days=new Map();if(dates.length){for(let i=0;i<dates.length;i+=7){const part=dates.slice(i,i+7);const data=await call('calendar_compare',{dates:part});if(!Array.isArray(data.days))throw Error('Format de rapprochement inattendu');for(const d of data.days){if(!part.includes(d.date)||typeof d.known!=='boolean'||!Array.isArray(d.entries))throw Error('Journée de rapprochement invalide');days.set(d.date,d)}}}if(revision!==planRevision)return;const rows=compareSummary(items,days),list=node('ul');for(const row of rows){const text=row.date+' · '+row.recipe.name+' · '+comparisonLabels[row.state];list.append(node('li',text));if(row.state==='present')recordResult(row,{status:'already_present'});else if(row.state==='missing')logSync(text,'blocked');else if(row.state==='conflict'||row.state==='unknown')logSync(text,'blocked')}calendarPanel.append(list);const n=rows.filter(x=>x.state==='present').length;calendarPanel.append(node('p',n+' / '+rows.length+' recettes présentes dans Cookidoo.'));logSync('Rapprochement : '+n+' / '+rows.length+' présentes ; aucune écriture.');if(current?.action==='week'){for(const d of current.data.days){const fresh=days.get(d.date);if(fresh)Object.assign(d,fresh)}current.data.complete=current.data.days.every(d=>d.known)}}catch(e){logSync('Rapprochement impossible : '+e.message,'blocked');calendarPanel.append(node('p','Lecture impossible : '+e.message))}finally{busy=false;const close=node('button','Fermer');close.onclick=closeCalendar;calendarPanel.append(close);calendarPanel.scrollIntoView({block:'nearest'});render();void drainPhotos()}}

function recordResult(item,result){const key=syncKey(item.date,item.recipe),prior=syncRecords.get(key);const sticky=['uncertain','sending','verified','already_present','missing'].includes(prior?.status);const resolved=['verified','already_present','uncertain','missing'].includes(result.status);if(!sticky||resolved)syncRecords.set(key,{status:result.status,reason:result.reason||'',time:new Date().toISOString()});logSync(item.date+' · '+item.recipe.name+' · '+calendarMessage(result.status)+(result.reason?' · '+result.reason:''),result.status)}
function syncItems(scope,start){const today=isoLocal(new Date()),end=start?shiftDate(start,6):null;return [...weekDraft.entries()].filter(([date])=>date>=today&&(scope!=='week'||(date>=start&&date<=end))).sort((a,b)=>a[0].localeCompare(b[0])).map(([date,recipe])=>({date,recipe}))}
function previewCalendar(r){return previewBatch([{date:day.value,recipe:r}],'cette recette')}
function previewBatch(items,label){if(busy||batchRunning){logSync('Opération déjà en cours ; réessayer après sa fin.','blocked');return}closeCalendar();calendarPanel.hidden=false;calendarPanel.append(node('h3','Synchroniser '+label),node('p','Aperçu local : aucune écriture. Chaque date sera relue avant son ajout. Les recettes déjà présentes seront conservées.'));if(!items.length){calendarPanel.append(node('p','Aucune recette affectée à une date future ou actuelle.'));calendarPanel.scrollIntoView({block:'nearest'});return}const snapshot=items.map(x=>({date:x.date,recipe:{...x.recipe}})),revision=planRevision;const ul=node('ul');for(const x of snapshot)ul.append(node('li',x.date+' · '+x.recipe.name));calendarPanel.append(ul);const confirm=node('button','Confirmer la synchronisation ('+snapshot.length+')');confirm.onclick=()=>{if(revision!==planRevision){logSync('Le brouillon a changé. Préparer un nouvel aperçu.','blocked');closeCalendar();return}void executeBatch(snapshot)};const cancel=node('button','Annuler');cancel.onclick=closeCalendar;calendarPanel.append(confirm,cancel);calendarPanel.scrollIntoView({block:'nearest'});logSync('Aperçu préparé : '+snapshot.length+' recette(s), aucune écriture.')}
async function executeBatch(items){if(busy||batchRunning)return;busy=true;batchRunning=true;photoQueue=[];calendarPanel.hidden=false;calendarPanel.replaceChildren(node('h3','Synchronisation en cours'),node('p','0 / '+items.length));const progress=calendarPanel.lastChild;let verified=0,blocked=0,uncertain=0;try{for(let i=0;i<items.length;i++){const item=items[i],r=item.recipe;progress.textContent=(i+1)+' / '+items.length+' · '+item.date+' · '+r.name;logSync(item.date+' · '+r.name+' · Lecture et contrôle des doublons');let phase='preview';try{let result=await call('calendar_preview',{date:item.date,id:r.id,kind:r.kind||'official'});if(result.status==='ready'&&result.confirmation){const prior=syncRecords.get(syncKey(item.date,r));if(prior?.status==='uncertain'||prior?.status==='sending'){result={status:'uncertain',reason:'Envoi antérieur incertain ; vérifier dans Cookidoo. Aucun nouvel envoi.'}}else if(['verified','already_present','missing'].includes(prior?.status)){result={status:'missing',reason:'Recette auparavant confirmée mais retirée de Cookidoo. Utiliser Réautoriser l’ajout après vérification.'}}else{phase='confirm';syncRecords.set(syncKey(item.date,r),{status:'sending',time:new Date().toISOString()});saveDraft();if(storageError){result={status:'blocked',reason:'Journal durable indisponible : aucun envoi.'}}else{logSync(item.date+' · '+r.name+' · Envoi vers Cookidoo');result=await call('calendar_confirm',{confirmation:result.confirmation})}}}recordResult(item,result);if(['verified','already_present'].includes(result.status))verified++;else if(result.status==='uncertain')uncertain++;else blocked++;}catch(e){const result={status:phase==='confirm'?'uncertain':'blocked',reason:e.message};recordResult(item,result);if(phase==='confirm')uncertain++;else blocked++} }if(current?.action==='week'){try{const data=await call('week',{date:current.data.start});if(validWeek(data,current.data.start))current.data=data;else logSync('Actualisation : format inattendu','blocked')}catch(e){logSync('Actualisation impossible : '+e.message,'blocked')}}}finally{busy=false;batchRunning=false;calendarPanel.replaceChildren(node('h3','Synchronisation terminée'),node('p',verified+' vérifiée(s) ou déjà présente(s) · '+blocked+' bloquée(s) · '+uncertain+' incertaine(s)'));const close=node('button','Fermer');close.onclick=closeCalendar;calendarPanel.append(close);logSync('Bilan : '+verified+' vérifiée(s), '+blocked+' bloquée(s), '+uncertain+' incertaine(s).');render();void drainPhotos()}}
document.querySelector('#copyJournal').onclick=async()=>{try{await navigator.clipboard.writeText(journal.map(x=>x.time+' · '+x.message).join(String.fromCharCode(10)));status.textContent='Journal copié'}catch(e){status.textContent='Copie impossible : sélectionner le texte du journal'}};
document.querySelector('#clearJournal').onclick=()=>{if(batchRunning)return;journal=[];journalRender();saveDraft()};
day.addEventListener('change',()=>{if(!batchRunning)closeCalendar()});
function safeMedia(v){try{const u=new URL(v);return u.protocol==='https:'&&!u.username&&!u.password&&['tmecosys.com','cookidoo.ca','cookidoo.com'].some(d=>u.hostname===d||u.hostname.endsWith('.'+d))?u.href:null}catch{return null}}
function safeRecipe(v){try{const u=new URL(v);return u.protocol==='https:'&&!u.username&&!u.password&&u.hostname==='cookidoo.ca'?u.href:null}catch{return null}}
function setPhoto(a,value,name){const src=safeMedia(value);if(!src||a.querySelector('img'))return;const p=a.querySelector('.placeholder');if(!p)return;const img=node('img');img.alt=name;img.loading='lazy';img.referrerPolicy='no-referrer';img.onerror=()=>{img.replaceWith(placeholder())};img.src=src;p.replaceWith(img)}
function rememberMedia(r,detail){const key=recipeKey(r),image=safeMedia(detail.image)||safeMedia(r.image),url=safeRecipe(detail.url)||safeRecipe(r.url);if(image||url){const value={image,url};photoCache.set(key,value);if(selected.has(key)){Object.assign(selected.get(key),value);saveDraft()}}}
const observer=typeof IntersectionObserver==='function'?new IntersectionObserver(entries=>{for(const e of entries){if(!e.isIntersecting)continue;observer.unobserve(e.target);const job=e.target._photoJob;if(job){photoQueue.push(job);void drainPhotos()}}},{rootMargin:'100px'}):null;
function observePhoto(a,r){const job={a,r,epoch:viewEpoch};a._photoJob=job;if(observer)observer.observe(a);else{photoQueue.push(job);void drainPhotos()}}
async function drainPhotos(){if(photoRunning||busy)return;photoRunning=true;try{while(photoQueue.length&&!busy){const {a,r,epoch}=photoQueue.shift();if(epoch!==viewEpoch||!a.isConnected)continue;const key=recipeKey(r),detailKey='detail:'+key;try{let detail=cache.get(detailKey);if(!detail){detail=await call('details',{id:r.id,kind:'official'});cache.set(detailKey,detail);await new Promise(resolve=>setTimeout(resolve,350))}rememberMedia(r,detail.recipe);if(epoch===viewEpoch&&a.isConnected)setPhoto(a,detail.recipe.image,r.name)}catch(e){/* Optional photo failure never blocks selection or search. */}}}finally{photoRunning=false}}
function placeholder(){const p=node('div','Recette Thermomix');p.className='placeholder';return p}
function cards(rows){const g=node('div');g.className='cards';for(const r of rows)g.append(card(r));return g}
async function call(action,args={}){const response=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify(args)});const data=await response.json();if(!response.ok)throw Error(data.error||'Erreur');return data}
function isoLocal(date){return [date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-')}
function shiftDate(value,n){const date=new Date(value+'T12:00:00');date.setDate(date.getDate()+n);return isoLocal(date)}
function dateLabel(value){return new Date(value+'T12:00:00').toLocaleDateString('fr-CA',{weekday:'long',month:'short',day:'numeric'})}
const weekDraft=new Map(),weekLocks=new Set();
const syncRecords=new Map();let journal=[],batchRunning=false,planRevision=0;
const storageKey='cookidoo-bridge-draft-v1';
let activeRecipe=null,storageError=false;
function cleanRecipe(r){if(!r||typeof r.id!=='string'||typeof r.name!=='string'||!r.name.trim()||r.name.length>500||!['official','created'].includes(r.kind)||!(r.kind==='official'?/^r[0-9]{1,20}$/:/^[A-Za-z0-9_-]{1,100}$/).test(r.id))return null;return {id:r.id,kind:r.kind,name:r.name,minutes:Number.isFinite(r.minutes)?r.minutes:null,image:safeMedia(r.image),url:safeRecipe(r.url)}}
function saveDraft(){try{localStorage.setItem(storageKey,JSON.stringify({version:1,selected:[...selected.values()],draft:[...weekDraft.entries()],locks:[...weekLocks],sync:[...syncRecords.entries()],journal:journal.slice(-200)}));storageError=false}catch(e){storageError=true}document.querySelector('#storageNotice').textContent=storageError?'Sauvegarde locale indisponible : ne pas fermer cet onglet.':'Brouillons sauvegardés dans ce navigateur (pas dans Cookidoo).'}
function loadDraft(){try{const raw=localStorage.getItem(storageKey);if(!raw)return;const data=JSON.parse(raw);if(data.version!==1)throw Error('version');for(const r of Array.isArray(data.selected)?data.selected:[]){const v=cleanRecipe(r);if(v)selected.set(recipeKey(v),v)}for(const pair of Array.isArray(data.draft)?data.draft:[]){if(!Array.isArray(pair)||pair.length!==2)continue;const [date,r]=pair;const v=cleanRecipe(r);if(typeof date==='string'&&/^\\d{4}-\\d{2}-\\d{2}$/.test(date)&&v)weekDraft.set(date,v)}for(const date of Array.isArray(data.locks)?data.locks:[])if(weekDraft.has(date))weekLocks.add(date);for(const pair of Array.isArray(data.sync)?data.sync:[])if(Array.isArray(pair)&&typeof pair[0]==='string'&&pair[1]&&typeof pair[1].status==='string')syncRecords.set(pair[0],pair[1]);journal=Array.isArray(data.journal)?data.journal.filter(x=>x&&typeof x.message==='string'&&typeof x.time==='string').slice(-200):[]}catch(e){storageError=true;document.querySelector('#storageNotice').textContent='Brouillon local illisible; vérifier avant de poursuivre.'}selectionBtn.textContent='Sélection ('+selected.size+')'}
function pickForWeek(r){const v=cleanRecipe({...r,kind:r.kind||'official'});if(!v)return;selected.set(recipeKey(v),v);activeRecipe=recipeKey(v);updateSelection();if(current?.action==='week')render();else void showWeek(isoLocal(new Date()))}
function assignDraft(date,r){if(busy||batchRunning||date<isoLocal(new Date())||weekLocks.has(date))return;planRevision++;closeCalendar();if(r)weekDraft.set(date,r);else weekDraft.delete(date);saveDraft();activeRecipe=null;render()}
function lockDraft(date){if(busy||batchRunning||!weekDraft.has(date)||date<isoLocal(new Date()))return;planRevision++;closeCalendar();if(weekLocks.has(date))weekLocks.delete(date);else weekLocks.add(date);saveDraft();render()}
function emptyWeek(value){const date=new Date(value+'T12:00:00');const start=shiftDate(value,-date.getDay());return {start,end:shiftDate(start,6),complete:false,loading:true,days:Array.from({length:7},(_,i)=>({date:shiftDate(start,i),known:false,entries:[]}))}}
function validWeek(d,start){return d&&d.start===start&&Array.isArray(d.days)&&d.days.length===7&&d.days.every((x,i)=>x.date===shiftDate(start,i)&&typeof x.known==='boolean'&&Array.isArray(x.entries))}
function renderWeek(d){const nav=node('div');nav.className='actions';const prev=node('button','← Semaine précédente'),next=node('button','Semaine suivante →'),today=node('button','Cette semaine'),refresh=node('button','Actualiser');const go=value=>{day.value=value;show('week',{date:value})};prev.onclick=()=>go(shiftDate(d.start,-7));next.onclick=()=>go(shiftDate(d.start,7));today.onclick=()=>go(isoLocal(new Date()));refresh.onclick=()=>go(d.start);nav.append(prev,today,next,refresh);const syncWeek=node('button','Synchroniser cette semaine'),syncAll=node('button','Synchroniser toutes les dates');syncWeek.onclick=()=>previewBatch(syncItems('week',d.start),'cette semaine');syncAll.onclick=()=>previewBatch(syncItems('all'),'toutes les dates');const compareWeek=node('button','Comparer cette semaine'),compareAll=node('button','Comparer toutes les dates');compareWeek.onclick=()=>comparePlan(syncItems('week',d.start),'de cette semaine');compareAll.onclick=()=>comparePlan(syncItems('all'),'de toutes les dates');nav.append(compareWeek,compareAll,syncWeek,syncAll);out.append(node('h2',dateLabel(d.start)+' — '+dateLabel(d.end)),nav,node('p','Recettes Cookidoo confirmées et brouillon local distinct. Ajouter des recettes à la sélection pour les distribuer.'));if(d.loading)out.append(node('p','Synchronisation du calendrier Cookidoo…'));else if(!d.complete)out.append(node('p',d.error||'Lecture partielle : les jours non vérifiables ne sont pas considérés libres.'));const pool=[...selected.values()];const tray=node('section');tray.className='recipe-tray';tray.append(node('h3','Recettes sélectionnées ('+pool.length+')'),node('p',activeRecipe?'Choisir une journée pour placer la recette active.':'Choisir une recette, puis cliquer sur Ajouter dans une journée.'));const chips=node('div');chips.className='actions';for(const r of pool){const b=node('button',r.name);b.classList.toggle('active',activeRecipe===recipeKey(r));b.setAttribute('aria-pressed',String(activeRecipe===recipeKey(r)));b.onclick=()=>{activeRecipe=activeRecipe===recipeKey(r)?null:recipeKey(r);render()};chips.append(b)}if(!pool.length){const b=node('button','Rechercher des recettes');b.onclick=()=>document.querySelector('#q').focus();chips.append(b)}tray.append(chips);out.append(tray);const grid=node('div');grid.className='week-grid';grid.setAttribute('aria-label','Calendrier de sept jours');for(const item of d.days){const a=node('article');a.className='week-day';a.dataset.date=item.date;if(item.date===isoLocal(new Date()))a.classList.add('today');a.append(node('h3',dateLabel(item.date)));if(!item.known)a.append(node('p',d.loading?'Synchronisation…':'Calendrier non vérifiable — '+(item.reason||'lecture nécessaire')));else if(!item.entries.length)a.append(node('small','Aucune recette planifiée dans Cookidoo'));for(const r of item.entries){const row=node('div');row.className='week-entry';if(safeMedia(r.image)){const img=node('img');img.src=safeMedia(r.image);img.alt=r.title;img.loading='lazy';img.referrerPolicy='no-referrer';row.append(img)}row.append(node('strong',r.title),node('small',' · Confirmé dans Cookidoo'));const url=safeRecipe(r.url)||(r.kind==='official'?'https://cookidoo.ca/recipes/recipe/fr-CA/'+r.id:null);if(url){const link=node('a',' Ouvrir');link.href=url;link.target='_blank';link.rel='noopener noreferrer';row.append(link)}a.append(row)}const previous=weekDraft.get(item.date);const past=item.date<isoLocal(new Date()),locked=weekLocks.has(item.date);const chosen=selected.get(activeRecipe);if(previous){const draft=node('div');draft.className='draft-entry';draft.append(node('strong',previous.name),node('p',locked?'Brouillon verrouillé':'Brouillon local'));const record=syncRecords.get(syncKey(item.date,previous));const state=compareState({date:item.date,recipe:previous},item);draft.append(node('small',state==='ready'?'À synchroniser':comparisonLabels[state]));if(state==='missing'&&!past){const authorize=node('button','Réautoriser l’ajout');authorize.onclick=()=>{if(busy||batchRunning)return;closeCalendar();calendarPanel.hidden=false;calendarPanel.append(node('h3','Réautoriser cet ajout'),node('p',item.date+' · '+previous.name+' · La recette a été retirée de Cookidoo. Cette action ne fait aucune écriture.'));const ok=node('button','Autoriser un nouvel ajout');ok.onclick=()=>{if(busy||batchRunning||recipeKey(weekDraft.get(item.date)||{})!==recipeKey(previous))return;syncRecords.delete(syncKey(item.date,previous));planRevision++;saveDraft();logSync('Nouvel ajout autorisé : '+item.date+' · '+previous.name);closeCalendar();render()};const cancel=node('button','Annuler');cancel.onclick=closeCalendar;calendarPanel.append(ok,cancel);calendarPanel.scrollIntoView({block:'nearest'})};draft.append(authorize)}const lock=node('button',locked?'Déverrouiller':'Verrouiller');lock.disabled=past;lock.onclick=()=>lockDraft(item.date);draft.append(lock);const remove=node('button','Retirer du brouillon');remove.disabled=past||locked;remove.onclick=()=>assignDraft(item.date,null);draft.append(remove);const b=node('button','Synchroniser vers Cookidoo');b.disabled=past;b.onclick=()=>{day.value=item.date;previewCalendar(previous)};draft.append(b);if(item.entries.length)draft.append(node('small','Jour occupé : l’aperçu vérifiera les doublons. Aucun remplacement.'));else if(!item.known)draft.append(node('small','L’aperçu relira cette journée avant toute écriture.'));a.append(draft)}const add=node('button',previous?'Remplacer le brouillon':'+ Ajouter ici');add.className='assign-day';add.disabled=past||locked||!chosen;add.onclick=()=>assignDraft(item.date,chosen);a.append(add);if(past)a.append(node('small','Journée écoulée — consultation seulement'));grid.append(a)}out.append(grid);status.textContent=d.loading?'Lecture Cookidoo…':d.complete?'Semaine lue dans Cookidoo':'Semaine partiellement vérifiée'}
function render(){if(!current)return;viewEpoch++;photoQueue=[];out.replaceChildren();const {action,data:d}=current;
if(action==='collections'||action==='managed'){let count=0;const unique=new Set();for(const c of d.items){const rows=visible(c.recipes);if(!rows.length)continue;count++;rows.forEach(r=>unique.add(r.id));const box=node('details');box.append(node('summary',c.name+' ('+rows.length+')'));box.ontoggle=()=>{if(box.open&&!box.querySelector('.cards'))box.append(cards(rows))};out.append(box)}status.textContent=count+' collections · '+unique.size+' recettes distinctes affichées'+(d.complete?'':' · première page ou pagination incomplète')}
else if(action==='search'){const rows=visible(d.recipes);status.textContent=rows.length+' recettes affichées sur '+d.recipes.length+' reconnues';if(!rows.length)out.append(node('p','Aucun résultat. Réinitialiser les filtres ou essayer un autre terme.'));out.append(cards(rows),raw(d.data))}
else if(action==='selection'){const rows=[...selected.values()];status.textContent=selected.size+' recettes sélectionnées · sauvegarde locale';const bar=node('div');bar.className='exportbar';const exportBtn=node('button','Exporter la sélection JSON');exportBtn.disabled=!selected.size;exportBtn.onclick=()=>exportSelection(exportBtn);bar.append(exportBtn,node('p','Export de toutes les recettes sélectionnées, même masquées par le filtre. Quantités à valider avant achats.'));out.append(bar,cards(rows));if(!selected.size)out.append(node('p','Sélectionne des recettes dans tes collections ou dans la recherche.'))}
else if(action==='created'){const q=norm(document.querySelector('#filter').value);const items=d.items.filter(r=>norm(r.name||r.title).includes(q));status.textContent=items.length+' créations · données du démarrage · filtre titre seulement';const g=node('div');g.className='cards';for(const r of items){if(typeof r.id==='string'&&/^[A-Za-z0-9_-]{1,100}$/.test(r.id)){const a=card({id:r.id,kind:'created',name:r.name||r.title||'Recette personnelle',minutes:Number.isFinite(r.total_time)?r.total_time/60:null,image:safeMedia(r.thumbnail)||safeMedia(r.image),url:safeRecipe(r.url)});a.append(node('small','Création personnelle'));g.append(a)}else{const a=node('article');a.append(node('h3',r.name||r.title||'Recette personnelle'),node('p','Identifiant indisponible'),raw(r));g.append(a)}}out.append(g)}
else if(action==='week'){renderWeek(d)}
if(!out.children.length)out.append(node('p','Aucun résultat avec ces filtres.'))}
async function showWeek(value){if(busy){status.textContent='Une opération est en cours.';return}busy=true;closeCalendar();viewEpoch++;photoQueue=[];const skeleton=emptyWeek(value);day.value=value;current={action:'week',data:skeleton};document.querySelectorAll('#nav button').forEach(b=>b.classList.toggle('active',b.dataset.action==='week'));render();try{const data=await call('week',{date:value});if(!validWeek(data,skeleton.start))throw Error('Format de calendrier inattendu');current={action:'week',data}}catch(e){current={action:'week',data:{...skeleton,loading:false,error:'Lecture impossible : '+e.message}}}finally{busy=false;render();void drainPhotos()}}
async function show(action,args={}){if(action==='week')return showWeek(args.date||isoLocal(new Date()));if(busy){status.textContent='Une opération est en cours. Réessayer après sa fin.';return}busy=true;closeCalendar();viewEpoch++;photoQueue=[];if(action==='search'){clearFilters();out.replaceChildren();current=null}document.querySelector('#searchBtn').disabled=true;status.textContent='Lecture Cookidoo…';try{let data;if(action==='selection')data={};else if(['collections','managed','created'].includes(action)&&cache.has(action))data=cache.get(action);else{data=await call(action,args);if(['collections','managed','created'].includes(action))cache.set(action,data)}current={action,data};document.querySelectorAll('#nav button').forEach(b=>b.classList.toggle('active',b.dataset.action===action));render()}catch(e){status.textContent=e.message}finally{busy=false;document.querySelector('#searchBtn').disabled=false;void drainPhotos()}}
document.querySelector('#resetSearch').onclick=resetSearch;
document.querySelectorAll('[data-action]').forEach(b=>b.onclick=()=>show(b.dataset.action,{date:b.dataset.action==='week'?isoLocal(new Date()):day.value}));document.querySelector('#search').onsubmit=e=>{e.preventDefault();show('search',{q:document.querySelector('#q').value})};
for(const id of ['filter','duration','sort'])document.querySelector('#'+id).addEventListener(id==='filter'?'input':'change',render);
loadDraft();
journalRender();
void showWeek(isoLocal(new Date()));
</script></html>"""

def handler(bridge):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def send(self, status, data, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' https://tmecosys.com https://*.tmecosys.com https://cookidoo.ca https://*.cookidoo.ca https://cookidoo.com https://*.cookidoo.com; frame-ancestors 'none'; connect-src 'self'")
            self.send_header("Referrer-Policy","no-referrer")
            self.end_headers()
            self.wfile.write(data.encode("utf-8"))
        def allowed(self):
            return self.headers.get("Host") == f"{HOST}:{PORT}"
        def do_GET(self):
            if not self.allowed() or self.path != "/":
                self.send(404,"Introuvable","text/plain; charset=utf-8")
                return
            self.send(200,PAGE.replace("TOKEN_PLACEHOLDER",json.dumps(TOKEN)), "text/html; charset=utf-8")
        def do_POST(self):
            if not self.allowed() or self.headers.get("X-Local-Token") != TOKEN or self.headers.get("Origin") not in (None,f"http://{HOST}:{PORT}"):
                self.send(403,'{"error":"Accès refusé"}',"application/json")
                return
            try:
                n=int(self.headers.get("Content-Length",0))
                if not 0<n<=4096:
                    raise ValueError("Taille invalide")
                args=json.loads(self.rfile.read(n))
                if not isinstance(args,dict):
                    raise ValueError("Format invalide")
                action=self.path.removeprefix("/api/")
                if action not in ("collections","managed","created","week","search","details","calendar_preview","calendar_confirm","calendar_compare"):
                    raise ValueError("Action inconnue")
                print(f"[API] {action} : début", flush=True)
                result=bridge.run(bridge.query(action,args))
                print(f"[API] {action} : OK", flush=True)
                self.send(200,json.dumps(result,ensure_ascii=False),"application/json; charset=utf-8")
            except Exception as e:
                print(f"[API] Échec : {diagnostic(e)}", flush=True)
                self.send(400,json.dumps({"error":"Échec : "+diagnostic(e)},ensure_ascii=False),"application/json; charset=utf-8")
    return Handler

def main():
    print("Cookidoo Bridge 0.6.4.3", flush=True)
    print("Fichier :", __file__, flush=True)
    print(f"Adresse de cette version : http://{HOST}:{PORT}/", flush=True)
    bridge=Bridge()
    try:
        email=input("Courriel Cookidoo : ").strip()
        password=getpass.getpass("Mot de passe Cookidoo : ")
        print("[1/3] Connexion à Cookidoo Canada...", flush=True)
        bridge.run(bridge.connect(email,password))
        del email,password
        print("[2/3] Authentification réussie.", flush=True)
        print("Vérification des appels en lecture seule :", flush=True)
        bridge.run(bridge.probe())
        with ThreadingHTTPServer((HOST,PORT),handler(bridge)) as server:
            print("[3/3] Serveur local prêt.", flush=True)
            input("Appuyez sur Entrée pour ouvrir le navigateur.")
            print(f"http://{HOST}:{PORT}/ ; Ctrl+C pour fermer.", flush=True)
            webbrowser.open(f"http://{HOST}:{PORT}/")
            server.serve_forever()
    except KeyboardInterrupt:
        print("Fermeture.")
    except Exception as e:
        print("Échec :",diagnostic(e), flush=True)
    finally:
        bridge.close()

if __name__=="__main__":
    main()
