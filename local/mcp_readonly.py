"""V0.6.5 experimental local MCP: read-only tools, no network listener."""
import asyncio
import datetime as dt
import json
import os
import re
import sys
from contextlib import asynccontextmanager

import aiohttp
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from cookidoo_api import Cookidoo
from cookidoo_api.types import CookidooConfig, CookidooLocalizationConfig
from local_cookidoo import plain, recipe_rows, recipe_details, created_details, calendar_window, diagnostic
from history_readonly import HistoryReader
import family_memory
import family_analytics
import family_planner
import family_calendar
import family_supply
import family_needs
import family_cooklang

READ_ONLY = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=True)
ID_OFFICIAL = re.compile(r"r[0-9]{1,20}")
ID_CREATED = re.compile(r"[A-Za-z0-9_-]{1,100}")

def bounded_int(value, low, high):
    if type(value) is not int or not low <= value <= high:
        raise ValueError("Limite invalide")
    return value

def date_value(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value):
        raise ValueError("Date ISO requise")
    return dt.date.fromisoformat(value)

class Reader:
    """Explicit allowlist of SDK reads. No arbitrary method invocation."""
    def __init__(self, api, session=None):
        self.api = api
        self.history_reader = HistoryReader(api,session) if session is not None else None
        self.lock = asyncio.Lock()

    async def search(self, query, limit=10, page=0):
        bounded_int(limit,1,20)
        bounded_int(page,0,49)
        if not isinstance(query,str) or not 1<=len(query.strip())<=120:
            raise ValueError("Recherche de 1 à 120 caractères requise")
        async with self.lock:
            options = {"page": page} if page else {}
            rows=recipe_rows(await self.api.search_recipes(query.strip(),page_size=limit,**options))
        return {"recipes":rows[:limit],"complete":False,"scope":"single_search_page","locale":"fr-CA","page":page}

    async def collections(self, kind="personal", max_pages=5):
        bounded_int(max_pages,1,10)
        if kind not in ("personal","managed"):
            raise ValueError("Type de collection inconnu")
        method=self.api.get_custom_collections if kind=="personal" else self.api.get_managed_collections
        items,seen=[],set()
        complete=False
        async with self.lock:
            for page in range(max_pages):
                data=plain(await (method() if page==0 else method(page=page)))
                if not isinstance(data,list):
                    raise ValueError("Format de collection inconnu")
                if not data:
                    complete=True
                    break
                fresh=[]
                for c in data:
                    if not isinstance(c,dict) or not isinstance(c.get("id"),str):
                        raise ValueError("Collection non identifiable")
                    if c["id"] not in seen:
                        seen.add(c["id"])
                        fresh.append({"id":c["id"],"name":c.get("name"),"recipes":recipe_rows(c)})
                if not fresh:
                    break
                items.extend(fresh)
                if page+1<max_pages:
                    await asyncio.sleep(.35)
        return {"kind":kind,"items":items,"complete":complete}

    async def created(self):
        async with self.lock:
            data=plain(await self.api.list_custom_recipes())
        if not isinstance(data,list):
            raise ValueError("Format de créations inconnu")
        return {"recipes":[{"id":r["id"],"title":r.get("name") or r.get("title") or r["id"],"kind":"created"} for r in data if isinstance(r,dict) and isinstance(r.get("id"),str) and ID_CREATED.fullmatch(r["id"])],"complete":False}

    async def details(self, recipe_id, kind="official"):
        if kind not in ("official","created") or not isinstance(recipe_id,str) or not (ID_OFFICIAL if kind=="official" else ID_CREATED).fullmatch(recipe_id):
            raise ValueError("Identifiant invalide")
        async with self.lock:
            if kind=="official":
                raw=plain(await self.api.get_recipe_details(recipe_id))
                row=recipe_details(raw,recipe_id)
                # Keep exact source timing fields. Do not infer units or nutrition basis.
                row["timing_source"]={k:raw[k] for k in ("total_time","preparation_time","active_time") if k in raw}
            else:
                raw=plain(await self.api.get_custom_recipe(recipe_id))
                row=created_details(raw,recipe_id)
                row["timing_source"]={k:raw[k] for k in ("total_time","preparation_time","active_time") if k in raw}
        row["source_fields"] = {key: raw[key] for key in (
            "ingredients", "serving_size", "unit_text", "total_time", "preparation_time",
            "active_time", "tools", "categories", "category", "machine_types", "nutrition",
            "nutrition_groups", "thumbnail", "image", "tags",
        ) if key in raw}
        return row

    async def calendar(self,start_date,days=7):
        start=date_value(start_date)
        bounded_int(days,1,30)
        today=dt.date.today()
        if start<today-dt.timedelta(days=90) or start+dt.timedelta(days=days-1)>today+dt.timedelta(days=90):
            raise ValueError("Période hors limite de qualification")
        output=[]
        async with self.lock:
            for offset in range(0,days,7):
                anchor=start+dt.timedelta(days=offset)
                try:
                    window=calendar_window(await self.api.get_recipes_in_calendar_week(anchor),anchor)
                except Exception as exc:
                    for i in range(min(7,days-offset)):
                        output.append({"date":(anchor+dt.timedelta(days=i)).isoformat(),"known":False,"entries":[],"reason":diagnostic(exc)})
                else:
                    for i in range(min(7,days-offset)):
                        date=anchor+dt.timedelta(days=i)
                        output.append({"date":date.isoformat(),"known":True,"entries":list(window[date].values())})
                if offset+7<days:
                    await asyncio.sleep(.35)
        return {"days":output,"complete":all(x["known"] for x in output),"semantics":"planned_calendar_only_not_cooked_history"}

    async def discovery(self, source, recipe_id=None, limit=10):
        if self.history_reader is None:
            return {"status": "not_configured"}
        async with self.lock:
            return await self.history_reader.discovery(source, recipe_id, limit)

    async def history(self,limit=20):
        if self.history_reader is None: return {"status":"not_configured"}
        async with self.lock:
            return await self.history_reader.history(limit)

    async def interactions(self,recipe_id,include_note=False):
        if self.history_reader is None: return {"status":"not_configured"}
        async with self.lock:
            return await self.history_reader.interactions(recipe_id,include_note)

def capability_report():
    return {"version":"0.8.1.1","transport":"stdio","mode":"read_only","locale":"fr-CA",
            "cooked_history":"experimental_live_probe_required","personal_ratings":"experimental_live_probe_required","personal_notes":"experimental_opt_in_live_probe_required",
            "nutrition":"raw_source_groups_basis_unverified","calendar":"planned_not_consumed",
            "scenario_generation":"deterministic_local_only","native_discovery":"mock_tested_live_probe_required","sqlite":"local_memory_opt_in_read_only_mcp",
            "remote_access":"disabled"}

def build_server(reader=None):
    # Credentials are read only on first actual Cookidoo request; discovery works offline.
    session=None
    connect_lock=None
    @asynccontextmanager
    async def lifespan(_server):
        nonlocal session,reader
        try:
            yield {}
        finally:
            if session is not None:
                await session.close()
                session=None
                reader=None
    server=FastMCP("Cookidoo Bridge read-only",lifespan=lifespan,instructions="Use source IDs and explicit uncertainty. Calendar entries are planned, not proof of cooking. Never infer portions or nutrition basis. No account writes are exposed.")
    async def get_reader():
        nonlocal reader,session,connect_lock
        if connect_lock is None:
            connect_lock=asyncio.Lock()
        async with connect_lock:
            if reader is not None:
                return reader
            email,password=os.environ.get("COOKIDOO_EMAIL"),os.environ.get("COOKIDOO_PASSWORD")
            if not email or not password:
                raise RuntimeError("Identifiants Cookidoo absents de l'environnement local")
            session=aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=30))
            try:
                cfg=CookidooConfig(email=email,password=password,localization=CookidooLocalizationConfig(country_code="ca",language="fr-CA",url="https://cookidoo.ca/foundation/fr-CA"))
                api=Cookidoo(session,cfg=cfg)
                await api.login()
                reader=Reader(api,session)
            except BaseException:
                await session.close()
                session=None
                raise
            return reader
    async def safe(call):
        try:
            return await call(await get_reader())
        except Exception as exc:
            # Never propagate upstream messages, auth URLs or credentials into tool output.
            return {"error":diagnostic(exc),"complete":False}
    @server.tool(annotations=READ_ONLY)
    def capabilities() -> dict:
        """Report actual qualification status and limitations; no login required."""
        return capability_report()
    @server.tool(annotations=READ_ONLY)
    async def search_recipes(query: str, limit: int=10, page: int=0) -> dict:
        """Search one bounded page of the Canadian French catalogue; page numbering starts at zero."""
        return await safe(lambda r:r.search(query,limit,page))
    @server.tool(annotations=READ_ONLY)
    async def list_collections(kind: str="personal", max_pages: int=5) -> dict:
        """Read personal or managed collections; completeness explicitly reported."""
        return await safe(lambda r:r.collections(kind,max_pages))
    @server.tool(annotations=READ_ONLY)
    async def list_created_recipes() -> dict:
        """List locally visible personal recipe references, not cooking history."""
        return await safe(lambda r:r.created())
    @server.tool(annotations=READ_ONLY)
    async def get_recipe_details(recipe_id: str, kind: str="official") -> dict:
        """Read one recipe's ingredients and original nutrition/timing fields."""
        return await safe(lambda r:r.details(recipe_id,kind))
    @server.tool(annotations=READ_ONLY)
    async def get_planned_calendar(start_date: str, days: int=7) -> dict:
        """Read planned calendar entries for up to 30 days; past is not actual consumption."""
        return await safe(lambda r:r.calendar(start_date,days))
    @server.tool(annotations=READ_ONLY)
    async def get_cooking_history(limit: int=20) -> dict:
        """Experimental recorded cooking history, not proof of consumption or full frequency. Inspect status."""
        return await safe(lambda r:r.history(limit))
    @server.tool(annotations=READ_ONLY)
    async def get_recipe_interactions(recipe_id: str, include_note: bool=False) -> dict:
        """Experimental official recipe ratings; personal note only when explicitly requested. Missing is not zero."""
        return await safe(lambda r:r.interactions(recipe_id,include_note))
    @server.tool(annotations=READ_ONLY)
    def get_family_memory_summary() -> dict:
        """Read counts only from explicitly configured private SQLite memory; no login."""
        path=os.environ.get("COOKIDOO_MEMORY_DB")
        if not path:return {"status":"not_configured"}
        try:return family_memory.summary(path)
        except Exception as exc:return {"status":"unavailable","error_type":type(exc).__name__}
    @server.tool(annotations=READ_ONLY)
    def get_family_memory_context(start_date: str,end_date: str,limit: int=300) -> dict:
        """Read local dated planning and feedback observations, not a consumption log. Explicit DB opt-in required."""
        path=os.environ.get("COOKIDOO_MEMORY_DB")
        if not path:return {"status":"not_configured"}
        try:return family_memory.context(path,start_date,end_date,limit)
        except Exception as exc:return {"status":"unavailable","error_type":type(exc).__name__}
    @server.tool(annotations=READ_ONLY)
    def get_family_analytics(start_date: str|None=None,end_date: str|None=None,limit: int=50) -> dict:
        """Local aggregated calendar analytics; exclusions applied. No consumption inference or remote reads."""
        path=os.environ.get("COOKIDOO_MEMORY_DB")
        if not path:return {"status":"not_configured"}
        try:
            result=family_analytics.analyze(path,start_date,end_date,limit)
            result.pop("heatmap",None)
            return result
        except Exception as exc:return {"status":"unavailable","error_type":type(exc).__name__}
    @server.tool(annotations=READ_ONLY)
    async def discover_cookidoo(source: str, recipe_id: str|None=None, limit: int=10) -> dict:
        """Experimental GET only: recommendations, similar or bookmarks. Live qualification remains open."""
        return await safe(lambda r:r.discovery(source,recipe_id,limit))

    @server.tool(annotations=READ_ONLY)
    def generate_family_scenarios(start_date: str, days: int=7) -> dict:
        """Generate three local scenarios from private SQLite without Cookidoo access or writes."""
        path = os.environ.get("COOKIDOO_MEMORY_DB")
        if not path:
            return {"status": "not_configured"}
        try:
            return family_planner.generate(path,start_date,days)
        except Exception as exc:
            return {"status": "unavailable", "error_type": type(exc).__name__}
    def local_only(callback, *args):
        path = os.environ.get("COOKIDOO_MEMORY_DB")
        if not path:
            return {"status":"not_configured"}
        try:
            return callback(path,*args)
        except Exception as error:
            return {"status":"unavailable","error_type":type(error).__name__}

    @server.tool(annotations=READ_ONLY)
    def get_local_calendar(start_date: str, end_date: str) -> dict:
        """Read local preparations and separately observed Cookidoo assignments."""
        return local_only(family_calendar.read,start_date,end_date)

    @server.tool(annotations=READ_ONLY)
    def get_local_ingredient_needs(start_date: str, days: int=7) -> dict:
        """Consolidate local ingredients and source uncertainty for 3, 5, 7 or 14 days."""
        return local_only(family_needs.needs,start_date,days)

    @server.tool(annotations=READ_ONLY)
    def get_local_inventory() -> dict:
        """Read confirmed pantry and freezer observations without changing quantities."""
        return local_only(family_supply.inventory)

    @server.tool(annotations=READ_ONLY)
    def get_local_recipe_versions() -> dict:
        """List private Cooklang recipe versions and their approval status."""
        result=local_only(family_cooklang.listing)
        return {"versions":result} if isinstance(result,list) else result

    @server.tool(annotations=READ_ONLY)
    def get_local_cooklang_recipe(recipe_id: str, version: int) -> dict:
        """Read one private Cooklang document and its derived structured recipe."""
        return local_only(family_cooklang.view,recipe_id,version)

    return server

if __name__=="__main__":
    build_server().run(transport="stdio")
