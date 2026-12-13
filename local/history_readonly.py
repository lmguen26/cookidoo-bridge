"""Experimental Canadian read-only endpoints; not qualified until live probe.
Endpoint contracts independently implemented from Cookidough MCP session.py,
commit d1fc3b27cd428d8c694bcb60e918423dc7134012 (MIT).
"""
import datetime as dt
import json
import math
import re

ORIGIN="https://cookidoo.ca"
OFFICIAL=re.compile(r"r[0-9]{1,20}")
RECIPE_ID=re.compile(r"[A-Za-z0-9_-]{1,100}")
MAX_BODY=2*1024*1024

def parse_history(payload,limit=100):
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError("Limite invalide")
    if not isinstance(payload,dict) or not isinstance(payload.get("entries"),list):
        raise ValueError("Format historique inconnu")
    entries=payload["entries"]
    rows=[]
    invalid=0
    seen=set()
    for item in entries:
        try:
            r=item["recipe"]
            rid=r.get("id") or r.get("recipeId")
            title=r.get("title") or r.get("name")
            stamp=item["details"]["timestamp"]
            if not isinstance(rid,str) or not RECIPE_ID.fullmatch(rid) or not isinstance(title,str) or not title.strip() or len(title)>500 or not isinstance(stamp,str) or len(stamp)>64:
                raise ValueError()
            moment=dt.datetime.fromisoformat(stamp.replace("Z","+00:00"))
            if moment.tzinfo is None or moment>dt.datetime.now(dt.timezone.utc)+dt.timedelta(minutes=5):
                raise ValueError()
            key=(rid,moment)
            if key in seen:
                continue
            seen.add(key)
            rows.append({"id":rid,"title":title,"kind":"official" if OFFICIAL.fullmatch(rid) else "unknown","cooked_at":moment.astimezone(dt.timezone.utc).isoformat(),"source":"cookidoo_cooking_history"})
        except (TypeError,KeyError,ValueError,AttributeError,OverflowError):
            invalid+=1
    rows.sort(key=lambda x:x["cooked_at"],reverse=True)
    return {"status":"partial" if invalid else "observed","entries":rows[:limit],"source_count":len(entries),"invalid_count":invalid,"truncated":len(rows)>limit,"complete":False,"semantics":"recorded_cooking_history_not_consumption_or_frequency"}

def parse_rating(payload,community=False):
    if not isinstance(payload,dict):
        raise ValueError("Format evaluation inconnu")
    if community:
        value=payload.get("aggregatedRating",payload.get("averageRating"))
        count=payload.get("numberOfRatings",payload.get("count"))
        if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=5 or type(count) is not int or count<0:
            raise ValueError("Evaluation communautaire non reconnue")
        return {"average":value,"count":count}
    value=payload.get("rating",payload.get("userRating"))
    if isinstance(value,dict):
        value=value.get("value")
    if type(value) is not int or not 1<=value<=5:
        raise ValueError("Evaluation personnelle non reconnue")
    return {"rating":value}

def parse_note(payload):
    if isinstance(payload,dict):
        for key in ("text","note","content","body"):
            if isinstance(payload.get(key),str):
                text=payload[key]
                if len(text)>10000: raise ValueError("Note trop longue")
                return {"present":bool(text.strip()),"text":text or None}
        if isinstance(payload.get("notes"),list):
            payload=payload["notes"]
    if isinstance(payload,list):
        if not payload: return {"present":False,"text":None}
        if len(payload)==1: return parse_note(payload[0])
    raise ValueError("Format note inconnu")

def parse_discovery(payload, source, limit):
    if source == "recommendations" and isinstance(payload, dict) and isinstance(payload.get("stripes"), list):
        groups = payload["stripes"]
        if any(not isinstance(group, dict) or not isinstance(group.get("recipes"), list) for group in groups):
            raise ValueError("Groupe de recommandations inconnu")
        items = [recipe for group in groups for recipe in group["recipes"]]
    elif source == "similar" and isinstance(payload, list):
        items = payload
    elif source == "bookmarks" and isinstance(payload, dict) and isinstance(payload.get("bookmarks"), list):
        items = [item.get("recipe") if isinstance(item, dict) else None for item in payload["bookmarks"]]
    else:
        raise ValueError("Format de découverte inconnu")
    recipes = {}
    invalid = 0
    for item in items:
        rid = item.get("id") if isinstance(item, dict) else None
        title = (item.get("title") or item.get("name")) if isinstance(item, dict) else None
        if not isinstance(rid, str) or not OFFICIAL.fullmatch(rid) or not isinstance(title, str) or not 1 <= len(title.strip()) <= 500:
            invalid += 1
            continue
        recipes.setdefault(rid, {"kind": "official", "id": rid, "title": title})
    return {"source": source, "status": "partial" if invalid else "observed",
            "recipes": list(recipes.values())[:limit], "invalid_count": invalid,
            "truncated": len(recipes) > limit, "complete": False}


class HistoryReader:
    def __init__(self,api,session):
        self.api=api
        self.session=session

    async def _read(self,path,parser):
        # Internal fixed path only, no supplied URL, no redirects or unsafe TLS options.
        auth=self.api.auth_data
        token=getattr(auth,"access_token",None)
        if not isinstance(token,str) or not token:
            return {"status":"auth_unavailable"}
        try:
            async with self.session.get(ORIGIN+path,headers={"Authorization":"Bearer "+token,"Accept":"application/json"},allow_redirects=False) as response:
                status=response.status
                if status!=200:
                    return {"status":{401:"auth_failed",403:"forbidden",404:"not_found",429:"rate_limited"}.get(status,"http_error"),"http_status":status}
                if response.content_type not in ("application/json","application/problem+json") and not response.content_type.endswith("+json"):
                    return {"status":"unexpected_content","http_status":status}
                buf=bytearray()
                async for chunk in response.content.iter_chunked(65536):
                    buf.extend(chunk)
                    if len(buf)>MAX_BODY:
                        return {"status":"response_too_large","http_status":status}
                try:
                    parsed=parser(json.loads(buf))
                except (ValueError,TypeError,RecursionError):
                    return {"status":"unknown_shape","http_status":status}
                return {"status":"observed","http_status":status,**parsed}
        except Exception as exc:
            # Do not return upstream messages or credentials.
            return {"status":"request_failed","error_type":type(exc).__name__}

    async def discovery(self, source, recipe_id=None, limit=10):
        if type(limit) is not int or not 1 <= limit <= 20:
            raise ValueError("Limite invalide")
        if source == "similar":
            if not isinstance(recipe_id, str) or not OFFICIAL.fullmatch(recipe_id):
                raise ValueError("Identifiant officiel requis")
            path = "/recommender/mobile/simrec/" + recipe_id
        elif source == "recommendations" and recipe_id is None:
            path = "/recommender/web/fr-CA/foryou"
        elif source == "bookmarks" and recipe_id is None:
            path = "/organize/fr-CA/api/bookmark"
        else:
            raise ValueError("Source de découverte invalide")
        return await self._read(path, lambda data: parse_discovery(data, source, limit))

    async def history(self,limit=20):
        if type(limit) is not int or not 1<=limit<=100: raise ValueError("Limite invalide")
        return await self._read("/organize/fr-CA/api/cooking-history",lambda data:parse_history(data,limit))

    async def interactions(self,recipe_id,include_note=False):
        if not isinstance(recipe_id,str) or not OFFICIAL.fullmatch(recipe_id) or type(include_note) is not bool:
            raise ValueError("Identifiant officiel requis")
        own=await self._read("/rating/fr-CA/user-ratings/recipes/"+recipe_id,parse_rating)
        community=await self._read("/rating/fr-CA/aggregated-ratings/recipes/"+recipe_id,lambda data:parse_rating(data,True))
        note={"status":"not_requested"}
        if include_note:
            note=await self._read("/recipe-notes/fr-CA/recipes/"+recipe_id,parse_note)
        return {"recipe_id":recipe_id,"personal_rating":own,"community_rating":community,"personal_note":note}
