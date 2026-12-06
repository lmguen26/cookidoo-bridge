"""Local read-only Cookidoo qualification UI. No credentials on disk."""
import asyncio
import concurrent.futures
import dataclasses
import datetime as dt
import enum
import getpass
import html
import json
import re
import secrets
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import aiohttp
from cookidoo_api import Cookidoo
from cookidoo_api.types import CookidooConfig, CookidooLocalizationConfig

HOST = "127.0.0.1"
PORT = 8765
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

def recipe_rows(value):
    """Extract stable IDs and names only; never infer cooking history."""
    rows = {}
    def walk(v):
        if isinstance(v, dict):
            rid = v.get("id", v.get("recipe_id", v.get("recipeId")))
            name = v.get("name", v.get("title"))
            if isinstance(rid, str) and isinstance(name, str) and re.fullmatch(r"r[0-9]+", rid):
                seconds = v.get("total_time")
                rows.setdefault(rid, {"id": rid, "name": name, "minutes": seconds / 60 if isinstance(seconds, (int,float)) else None})
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    walk(plain(value))
    return list(rows.values())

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

class Bridge:
    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.session = None
        self.api = None
        self.lock = None
        self.initial = {}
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
    async def query(self, action, args):
        async with self.lock:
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
                return {"items": plain(await self.api.get_recipes_in_calendar_week(day))}
            if action == "search":
                q = args.get("q","").strip()[:120]
                if not q:
                    raise ValueError("Saisir un terme de recherche")
                data = plain(await self.api.search_recipes(q, page_size=5))
                return {"recipes": recipe_rows(data), "data": data}
            if action == "details":
                rid = args.get("id","")
                if not re.fullmatch(r"r[0-9]+",rid):
                    raise ValueError("Identifiant de recette officielle invalide")
                return {"data": plain(await self.api.get_recipe_details(rid))}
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

PAGE = """<!doctype html><html lang="fr-CA"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Cookidoo Bridge local</title>
<style>*{box-sizing:border-box}body{font:16px system-ui;background:#f6f3eb;color:#243a30;max-width:900px;margin:auto;padding:20px}h1{color:#17483d}button,input{font:inherit;padding:12px;border:1px solid #c9d5cc;border-radius:12px;background:white}button{cursor:pointer;color:#17483d;font-weight:600}button:hover,button.active{background:#17483d;color:white}nav{display:flex;gap:8px;flex-wrap:wrap}article,details{background:white;border-radius:16px;padding:14px;margin:10px 0}#status{min-height:24px}pre{white-space:pre-wrap;overflow-wrap:anywhere}input{max-width:100%}small{color:#63726a}</style>
<h1>Cookidoo Bridge 0.6.0-diagnostic.4</h1><p>Session locale · lecture seule · aucune modification de Cookidoo</p>
<nav><button data-action="collections">Mes collections</button><button data-action="managed">Collections Cookidoo</button><button data-action="created">Mes créations</button><button data-action="week">Ma semaine</button></nav>
<form id="search"><p><input id="q" placeholder="Poulet, saumon, lentilles…" required> <button>Rechercher</button></p></form>
<label>Semaine du <input type="date" id="day"></label><p id="status" role="status"></p><main id="results"></main>
<script>
const token=TOKEN_PLACEHOLDER;
const out=document.querySelector('#results'),status=document.querySelector('#status');
const node=(tag,text)=>{const n=document.createElement(tag);n.textContent=text||'';return n};
const day=document.querySelector('#day');const now=new Date();day.value=[now.getFullYear(),String(now.getMonth()+1).padStart(2,'0'),String(now.getDate()).padStart(2,'0')].join('-');
let busy=false;
function raw(v){const d=node('details');d.append(node('summary','Données techniques'),node('pre',JSON.stringify(v,null,2)));return d}
function card(r){const a=node('article');a.append(node('strong',r.name),node('p',r.minutes==null?r.id:r.minutes+' min · '+r.id));const b=node('button','Ingrédients / détails');b.onclick=async()=>{if(busy)return;busy=true;b.disabled=true;try{const d=await call('details',{id:r.id});a.append(raw(d.data));a.lastChild.open=true;}catch(e){status.textContent=e.message;}finally{busy=false;b.disabled=false}};a.append(b);return a}
async function call(action,args={}){const response=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify(args)});const data=await response.json();if(!response.ok)throw Error(data.error||'Erreur');return data}
async function show(action,args={}){if(busy)return;busy=true;status.textContent='Lecture Cookidoo…';out.replaceChildren();try{const d=await call(action,args);
if(action==='collections'||action==='managed'){const unique=new Set(d.items.flatMap(c=>c.recipes.map(r=>r.id)));status.textContent=d.items.length+' collections · '+unique.size+' recettes distinctes'+(d.complete?'':' · première page ou pagination incomplète');for(const c of d.items){const box=node('details');box.append(node('summary',c.name+' ('+c.recipes.length+')'));for(const r of c.recipes)box.append(card(r));out.append(box)}}
else if(action==='search'){status.textContent=d.recipes.length+' recettes reconnues';for(const r of d.recipes)out.append(card(r));out.append(raw(d.data))}
else if(action==='created'){status.textContent=d.items.length+' créations · données en mémoire au démarrage';for(const r of d.items){const a=node('article');a.append(node('strong',r.name||r.title||'Recette personnelle'),raw(r));out.append(a)}}
else {status.textContent=d.items.length===0?'Aucune entrée retournée':'Lecture réussie';out.append(raw(d.items));out.lastChild.open=true}
}catch(e){status.textContent=e.message}finally{busy=false}}
document.querySelectorAll('[data-action]').forEach(b=>b.onclick=()=>show(b.dataset.action,{date:day.value}));document.querySelector('#search').onsubmit=e=>{e.preventDefault();show('search',{q:document.querySelector('#q').value})};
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
            self.send_header("Content-Security-Policy","default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; connect-src 'self'")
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
                if action not in ("collections","managed","created","week","search","details"):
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
    print("Cookidoo Bridge 0.6.0-diagnostic.3", flush=True)
    print("Fichier :", __file__, flush=True)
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
