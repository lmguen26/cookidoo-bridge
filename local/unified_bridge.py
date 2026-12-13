"""Unified family workspace. Cookidoo additions require opt-in and a durable confirmation."""
import argparse
import datetime as dt
import getpass
import json
import secrets
import ssl
import threading
import urllib.parse
import webbrowser
from pathlib import Path
from http.server import ThreadingHTTPServer

import local_cookidoo as legacy
import analytics_dashboard as analytics
import family_memory as mem
import family_analytics as ana
import family_calendar as calendar
import family_sync as sync
import family_access as access
import calendar_page
import database_browser
import database_page
import workspace_pages
import family_needs as needs
import family_supply as supply
import family_cooklang as cooklang
import family_catalog as catalog
import family_release
import family_supper as supper
import supper_page
import cookidough_live
import bridge_ui
import bridge_build
import recipe_workspace
import more_workspace

HOST="127.0.0.1"
PORT=8766

def selected_refs(path,start,end):
    start,end=mem.day_value(start),mem.day_value(end)
    if not 0 <= (dt.date.fromisoformat(end)-dt.date.fromisoformat(start)).days <= 90:
        raise ValueError("Horizon invalide")
    with mem.connection(path,True) as c:
        mem.assert_schema(c)
        c.execute("BEGIN")
        if not ana.exists(c,"bridge_selected_meal"):return []
        rows=c.execute("""SELECT p.day,p.mode,p.main_kind,p.main_id,m.title AS main_title,
                p.side_kind,p.side_id,s.title AS side_title
                FROM bridge_selected_meal p
                LEFT JOIN recipe m ON m.kind=p.main_kind AND m.id=p.main_id
                LEFT JOIN recipe s ON s.kind=p.side_kind AND s.id=p.side_id
                WHERE p.day BETWEEN ? AND ? ORDER BY p.day""",(start,end))
        return [dict(r) for r in rows]

class LocalConnection:
    """One lazy Cookidoo login per server; offline analytics remain usable."""
    def __init__(self,bridge=None):
        self.bridge=bridge
        self.guard=threading.Lock()
        self.connected=bridge is not None
        self.cookidough=None
        self.cookidough_error=None
    def connect(self,email,password):
        with self.guard:
            if self.connected:return
            bridge=legacy.Bridge()
            try:
                bridge.run(bridge.connect(email,password))
                bridge.run(bridge.probe())
            except BaseException:
                bridge.close()
                raise
            self.bridge=bridge
            self.connected=True
            try:
                self.cookidough=cookidough_live.session_for(email,password)
            except Exception as error:
                self.cookidough=None
                self.cookidough_error=legacy.diagnostic(error)
                print("Cookidough indisponible : "+self.cookidough_error,flush=True)
    def run(self,action,args):
        with self.guard:
            if not self.connected:raise RuntimeError("Connexion Cookidoo requise")
            if action in ("cookidough_discover","cookidough_history"):
                if self.cookidough is None:
                    raise ValueError("Cookidough non installé : relancer l'installation.")
                operation = (cookidough_live.discover(self.cookidough,args) if action=="cookidough_discover"
                             else cookidough_live.history(self.cookidough))
                return self.bridge.run(operation)
            return self.bridge.run(self.bridge.query(action,args))
    def confirm_addition(self, day, recipe, allow_existing=False):
        with self.guard:
            if not self.connected:
                return {"status":"failed"}
            args = {"date": day, "kind": recipe["kind"], "id": recipe["id"], "allow_existing": allow_existing}
            try:
                preview = self.bridge.run(self.bridge.query("calendar_preview", args))
            except Exception:
                return {"status":"failed"}
            if preview["status"] != "ready":
                return preview
            return self.bridge.run(self.bridge.query("calendar_confirm", {"confirmation":preview["confirmation"]}))

    def close(self):
        with self.guard:
            try:
                if self.bridge and self.cookidough:self.bridge.run(self.cookidough.aclose())
            finally:
                if self.bridge:self.bridge.close()
            self.cookidough=None
            self.bridge=None
            self.connected=False

CONNECT="""<section style="margin:12px 0;padding:12px;border:1px solid #bacbc1;border-radius:8px">
<h2>Connexion Cookidoo</h2><p id="connection-state" role="status"></p>
<form id="connection-form" hidden>
<label>Courriel <input type="email" id="connection-email" autocomplete="username" required></label>
<label>Mot de passe <input type="password" id="connection-password" autocomplete="current-password" required></label>
<button>Connecter</button></form>
<p>Identifiants transmis uniquement au serveur sur cet ordinateur. Aucun stockage du mot de passe.</p></section>"""
CONNECT_JS="""
async function connectionStatus(){
 const state=document.querySelector('#connection-state'),form=document.querySelector('#connection-form');
 try{const r=await fetch('/connection',{headers:{'X-Local-Token':token}});
 if(!r.ok)throw Error('Connexion indisponible');
 const d=await r.json();state.textContent=d.connected?'Cookidoo connecté':'Mode hors ligne — analytique disponible';form.hidden=d.connected||!canConnect;
 }catch(e){state.textContent=e.message}
}
document.querySelector('#connection-form').onsubmit=async e=>{
 e.preventDefault();const form=e.currentTarget,button=form.querySelector('button');button.disabled=true;
 const field=document.querySelector('#connection-password');
 try{const response=await fetch('/connect',{method:'POST',headers:{'X-Local-Token':token,'Content-Type':'application/json'},
 body:JSON.stringify({email:document.querySelector('#connection-email').value,password:field.value})});
 field.value='';if(!response.ok)throw Error('Connexion Cookidoo refusée');
 location.reload();
 }catch(e){field.value='';document.querySelector('#connection-state').textContent=e.message;button.disabled=false}
};
void connectionStatus();
"""
# Import is deliberately explicit, main only, never overwrites a draft.
# Side recipes remain visible, as the stable remote write path only supports a free date.
IMPORT_JS="""
async function migrateDraft(start,end){
 if(busy||batchRunning)return;
 busy=true;closeCalendar();calendarPanel.hidden=false;
 calendarPanel.append(node('h3','Copier les brouillons vers SQLite'),node('p','Les dates déjà planifiées sont conservées. Aucun envoi Cookidoo.'));
 try{
 const response=await fetch('/calendar-local?'+new URLSearchParams({start,end}),{headers:{'X-Local-Token':token}});
 if(!response.ok)throw Error('Lecture impossible');const data=await response.json();
 const pending=[];const list=node('ul');for(const x of data.days){const r=weekDraft.get(x.day);if(!r)continue;const eligible=!x.main&&!x.side&&!x.locked&&!x.source&&x.day>=isoLocal(new Date())&&x.day<=shiftDate(isoLocal(new Date()),90);list.append(node('li',x.day+' · '+r.name+' · '+(eligible?'À copier':'Conservé sans modification')));if(eligible)pending.push({day:x.day,etag:x.etag,main:{kind:r.kind,id:r.id,title:r.name},side:null,locked:weekLocks.has(x.day)})}calendarPanel.append(list);
 const ok=node('button','Copier '+pending.length+' brouillon(s)');ok.disabled=!pending.length;const rev=planRevision;
 ok.onclick=async()=>{if(busy||batchRunning||rev!==planRevision)return;busy=true;ok.disabled=true;let saved=0;try{for(const x of pending){const response=await fetch('/calendar-edit',{method:'POST',headers:{'Content-Type':'application/json','X-Local-Token':token},body:JSON.stringify({...x,source:'legacy_import'})});if(!response.ok)throw Error('Conflit ou erreur — actualiser avant de reprendre');saved++}calendarPanel.append(node('p',saved+' brouillon(s) copiés dans SQLite.'))}catch(e){calendarPanel.append(node('p',saved+' copie(s) validée(s). '+e.message))}finally{busy=false;void drainPhotos()}};
 const cancel=node('button','Fermer');cancel.onclick=closeCalendar;calendarPanel.append(ok,cancel);
 }catch(e){calendarPanel.append(node('p',e.message))}finally{busy=false;void drainPhotos()}
}
async function importSelected(start,end){
 if(busy||batchRunning)return;
 busy=true;closeCalendar();calendarPanel.hidden=false;
 calendarPanel.append(node('h3','Plan SQLite enregistré'),node('p','Importer les plats principaux dans le brouillon du navigateur. Aucun envoi Cookidoo. Les accompagnements sont affichés mais non importés.'));
 try{
 const response=await fetch('/selected-refs?'+new URLSearchParams({start,end}),{headers:{'X-Local-Token':token}});
 if(!response.ok)throw Error('Lecture du plan impossible');
 const rows=await response.json();const list=node('ul'),pending=[];
 const today=isoLocal(new Date()),limit=shiftDate(today,90);
 for(const x of rows){
  const r=cleanRecipe({id:x.main_id,kind:x.main_kind,name:x.main_title});
  const existing=weekDraft.has(x.day)||weekLocks.has(x.day);
  const eligible=r&&!existing&&x.day>=today&&x.day<=limit;
  list.append(node('li',x.day+' · '+(x.main_title||'Sans plat')+(x.side_title?' + '+x.side_title+' (complément non importé)':'')+' · '+(eligible?'À importer':existing?'Brouillon conservé':'Non importable')));
  if(eligible)pending.push({date:x.day,recipe:r});
 }
 calendarPanel.append(list);
 const revision=planRevision;
 const ok=node('button','Importer '+pending.length+' plat(s) dans le brouillon');
 ok.disabled=!pending.length;
 ok.onclick=()=>{
  if(busy||batchRunning||planRevision!==revision){closeCalendar();return;}
  for(const x of pending){if(weekDraft.has(x.date)||weekLocks.has(x.date))continue;weekDraft.set(x.date,x.recipe);selected.set(recipeKey(x.recipe),x.recipe)}
  planRevision++;updateSelection();closeCalendar();render();status.textContent='Import local terminé — aucune écriture Cookidoo.';
 };
 const cancel=node('button','Annuler');cancel.onclick=closeCalendar;
 calendarPanel.append(ok,cancel);
 }catch(e){calendarPanel.append(node('p',e.message))}
 finally{busy=false;calendarPanel.scrollIntoView({block:'nearest'});void drainPhotos()}
}
"""
PLAN_RECIPE_JS = """
function planRecipe(r){
 if(busy||batchRunning)return;
 closeCalendar();calendarPanel.hidden=false;
 const today=isoLocal(new Date()), date=node('input'), confirm=node('button','Ajouter au plan SQLite'), info=node('p');
 date.type='date';date.value=today;date.min=today;date.max=shiftDate(today,90);
 date.setAttribute('aria-label','Jour du repas');
 calendarPanel.append(node('h3',r.name),date,confirm,info);
 confirm.onclick=async()=>{
  confirm.disabled=true;
  try{
   const args=new URLSearchParams({start:date.value,end:date.value});
   const opts={headers:{'X-Local-Token':token}};
   const response=await fetch('/calendar-local?'+args,opts);
   if(!response.ok)throw Error('Calendrier indisponible');
   const [day]=(await response.json()).days;
   const item={kind:r.kind||'official',id:r.id,title:r.name};
   if(day.components.some(x=>x.kind===item.kind&&x.id===item.id))throw Error('Préparation déjà planifiée');
   opts.method='POST';opts.headers['Content-Type']='application/json';
   opts.body=JSON.stringify({day:day.day,etag:day.etag,components:[...day.components,item],locked:false});
   const result=await fetch('/calendar-edit',opts);
   if(!result.ok)throw Error((await result.json()).error||'Calendrier indisponible');
   info.textContent='Préparation enregistrée dans SQLite.';
  }catch(error){info.textContent=error.message;confirm.disabled=false}
 };
}
"""
def page_explorer(token,admin=True):
    page=legacy.PAGE.replace("TOKEN_PLACEHOLDER",json.dumps(token))
    page=page.replace("V0.6.4.3 · session locale",f"V{bridge_ui.VERSION} · Explorer").replace("Cookidoo Bridge 0.6.4.3",f"Cookidoo Bridge {bridge_ui.VERSION}")
    page=page.replace("</header>","</header>"+CONNECT,1)
    page=page.replace("</body>",bridge_ui.release_notes()+"</body>",1)
    page=page.replace("<body>",'<body><div class="ui-compat-nav">'+bridge_ui.nav("more")+'</div>',1)
    page=page.replace("</head>",'<link rel="stylesheet" href="/ui/bridge.css?v='+bridge_build.CACHE_KEY+'"></head>',1)
    page=page.replace("nav.append(compareWeek,compareAll,syncWeek,syncAll);",
        "const loadPlan=node('button','Importer le plan SQLite');loadPlan.onclick=()=>importSelected(d.start,d.end);const migratePlan=node(\'button\',\'Copier les brouillons vers SQLite\');migratePlan.onclick=()=>migrateDraft(d.start,d.end);nav.append(loadPlan,migratePlan);",1)
    page=page.replace("bar.append(choose,b,plan);","const direct=node('button','Planifier dans SQLite');direct.onclick=()=>planRecipe(r);bar.append(choose,b,direct);")
    return page.replace("journalRender();\nvoid showWeek(isoLocal(new Date()));","journalRender();\n"+IMPORT_JS+PLAN_RECIPE_JS+("const canConnect="+json.dumps(admin)+";")+CONNECT_JS+"void showWeek(isoLocal(new Date()));",1)

def handler(path,connection,port,token,https_host=None,enable_sync=False):
    from collections import deque
    from threading import Lock
    from datetime import datetime
    events=deque(maxlen=2000)
    events_lock=Lock()
    def emit(message):
        with events_lock:
            events.append(datetime.now().isoformat(timespec='seconds')+' | '+message)
    base=analytics.handler(path,port,token=token,https_host=https_host)
    page_token = "" if https_host else token
    views = {"/inventory":"inventory","/shopping":"shopping","/cooklang":"cooklang"}
    get_routes = {"/inventory-data","/supply","/cook-documents","/cook-document","/supper-week","/supper-recipe","/account-list"}
    post_routes = {"/ingredients","/inventory","/shopping-item","/cook-import","/cook-approval","/supper-confirm","/supper-move","/supper-enrich","/catalog-refresh","/account-revoke","/account-set"}
    admin_routes = {"/ingredients","/cook-import","/cook-approval","/account-revoke","/account-set"}
    actions={"collections","managed","created","week","search","details","calendar_preview","calendar_confirm","calendar_compare","discover","cookidough_discover","cookidough_history"}
    class Handler(base):
        def log_request(self, code='-', size='-'):
            route=urllib.parse.urlsplit(self.path).path
            if route not in ('/session-log-data','/session-log','/ui/bridge.js','/ui/bridge.css'):
                emit(str(self.command)+' '+route+' | HTTP '+str(code))
        def authorized(self):
            return self.allowed() and bool(self.role())
        def sync_owner(self):
            return access.digest(self.session() or "") if https_host else "loopback"

        def html_page(self,page):
            # Only these existing allowlisted Cookidoo image origins are enabled.
            raw=page.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(raw)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' https://tmecosys.com https://*.tmecosys.com https://cookidoo.ca https://*.cookidoo.ca https://cookidoo.com https://*.cookidoo.com; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.send_header("Referrer-Policy","no-referrer")
            try:
                self.end_headers()
                self.wfile.write(raw)
            except (BrokenPipeError,ConnectionResetError):
                return
        def do_GET(self):
            route=urllib.parse.urlsplit(self.path)
            if route.path in ("/session-log","/session-log-data"):
                if not self.allowed() or self.role()!="admin":
                    self.result({"error":"forbidden"},403);return
                if route.path=="/session-log-data":
                    with events_lock:
                        data=list(events)
                    self.result(data);return
                self.html_page(bridge_ui.page("Journal de session","more",page_token,
                    '<h1>Journal de session</h1><pre id="console" style="background:#080b08;color:#7cff78;font:14px monospace;padding:16px;height:70vh;overflow:auto;white-space:pre-wrap" role="log"></pre>',
                    "async function refresh(){try{const rows=await BridgeUI.request('/session-log-data');const box=document.getElementById('console');const follow=box.scrollHeight-box.scrollTop-box.clientHeight<40;box.textContent=rows.join('\\n');if(follow)box.scrollTop=box.scrollHeight}catch(e){document.getElementById('console').textContent=e.message}} refresh();setInterval(refresh,1000);"));return
            if route.path in ("/database","/database-tables","/database-rows"):
                if not self.allowed() or self.role()!="admin":
                    self.result({"error":"forbidden"},403);return
                if route.path=="/database":
                    self.html_page(bridge_ui.page("Explorateur SQLite","more",page_token,database_page.PANEL,database_page.SCRIPT));return
                try:
                    q=urllib.parse.parse_qs(route.query)
                    def val(name,default=""):return q.get(name,[default])[0]
                    data=database_browser.overview(path) if route.path=="/database-tables" else database_browser.browse(path,val("table"),q=val("q"),column=val("column"),value=val("value"),sort=val("sort"),direction=val("direction","asc"),page=int(val("page","1")),limit=int(val("limit","50")))
                    self.result(data)
                except (ValueError,KeyError):
                    self.result({"error":"Table ou filtre invalide."},400)
                return
            if route.path == "/version":
                if not self.allowed():
                    self.result({"error":"forbidden"},403);return
                self.result(bridge_build.BUILD);return
            if route.path in bridge_ui.ASSETS:
                if not self.allowed():
                    self.result({"error":"forbidden"},403);return
                kind, text = bridge_ui.asset(route.path)
                self.respond(200,text,kind)
                return
            if route.path not in views and route.path not in get_routes and route.path not in ("/","/explorer","/connection","/selected-refs","/calendar","/calendar-local","/calendar-candidates","/sync-journal","/plus","/plus/analytique"):
                return super().do_GET()
            if not self.allowed():
                self.result({"error":"forbidden"},403);return
            if https_host and not self.role() and (route.path in views or route.path in ("/", "/explorer", "/calendar", "/plus", "/plus/analytique")):
                self.html_page(more_workspace.login(page_token))
                return
            if route.path in views:
                self.html_page(workspace_pages.render(views[route.path],page_token,not https_host or self.role()=="admin"))
                return
            if route.path=="/":
                self.html_page(bridge_ui.page("Ma semaine","week",page_token,supper_page.PANEL,supper_page.SCRIPT.replace("CONNECT_ADMIN_PLACEHOLDER",json.dumps(not https_host or self.role()=="admin"))));return
            if route.path in ("/plus","/plus/analytique"):
                render = more_workspace.overview if route.path=="/plus" else more_workspace.analytical
                self.html_page(render(page_token,not https_host or self.role()=="admin",bool(https_host)));return
            if route.path=="/explorer":
                if urllib.parse.parse_qs(route.query).get("historique")==["1"]:
                    page=page_explorer(page_token,not https_host or self.role()=="admin")
                else:
                    page=bridge_ui.page("Recettes","recipes",page_token,recipe_workspace.CONTENT,recipe_workspace.SCRIPT)
                self.html_page(page);return
            if route.path=="/calendar":
                self.html_page(calendar_page.render(page_token));return
            if not self.authorized():
                self.result({"error":"forbidden"},401 if https_host else 403);return
            if route.path=="/connection":
                self.result({"connected":connection.connected,"sync_enabled":enable_sync and self.role()=="admin","cookidough_error":getattr(connection,"cookidough_error",None),"cookidough":getattr(connection,"cookidough",None) is not None,"version":bridge_ui.VERSION,"mcp_transport":"stdio séparé, non démarré par le serveur Web"});return
            try:
                q=urllib.parse.parse_qs(route.query)
                if route.path in get_routes:
                    if route.path=="/account-list":
                        if self.role()!="admin":
                            self.result({"error":"forbidden"},403);return
                        with mem.connection(path,True) as c:
                            data=[dict(row) for row in c.execute("SELECT name,role FROM bridge_account ORDER BY name")] if ana.exists(c,"bridge_account") else []
                    elif route.path=="/supper-week":
                        data=supper.week(path,q["start"][0],int(q.get("rotation",["0"])[0]),q.get("theme",["varie"])[0])
                    elif route.path=="/supper-recipe":
                        data=supper.recipe_card(path,q["kind"][0],q["id"][0])
                    elif route.path=="/inventory-data":
                        data=supply.inventory(path)
                    elif route.path=="/supply":
                        data=supply.supply(path,q["start"][0],int(q["days"][0]))
                    elif route.path=="/cook-documents":
                        data=cooklang.listing(path)
                    else:
                        data=cooklang.view(path,q["id"][0],int(q["version"][0]))
                    self.result(data);return
                if route.path=="/sync-journal":self.result(sync.journal(path,q["start"][0],q["end"][0]))
                elif route.path=="/calendar-local":self.result(calendar.read(path,q["start"][0],q["end"][0]))
                elif route.path=="/calendar-candidates":self.result(calendar.candidates(path,q.get("q",[""])[0]))
                else:self.result(selected_refs(path,q["start"][0],q["end"][0]))
            except Exception:self.result({"error":"Période invalide"},400)
        def do_POST(self):
            sync_routes = {"/sync-preview", "/sync-confirm", "/sync-reconcile", "/sync-publish-day"}
            if self.path not in ("/connect","/calendar-edit") and self.path not in sync_routes and self.path not in post_routes and not self.path.startswith("/api/"):
                return super().do_POST()
            if not self.authorized():
                self.result({"error":"forbidden"},403);return
            try:
                n=int(self.headers.get("Content-Length",0))
                limit = 1024*1024 if self.path=="/cook-import" else 32768 if self.path in post_routes or self.path=="/calendar-edit" else 4096
                if not 0<n<=limit or self.headers.get_content_type()!="application/json":raise ValueError()
                args=json.loads(self.rfile.read(n))
                if not isinstance(args,dict):raise ValueError()
                if self.path in post_routes:
                    if self.path in admin_routes and self.role()!="admin":
                        self.result({"error":"forbidden"},403);return
                    if self.path=="/account-set":
                        if args["password"]!=args["confirmation"]:
                            raise ValueError("Les mots de passe ne correspondent pas.")
                        access.set_account(path,args["username"],args["password"],args["role"],allow_reset=args.get("reset") is True)
                        self.result({"ok":True});return
                    if self.path=="/account-revoke":
                        access.revoke_user(path,args["username"]);self.result({"ok":True});return
                    if self.path=="/supper-confirm":
                        self.result(supper.confirm(path,args["start"],args["revisions"]));return
                    if self.path=="/supper-move":
                        self.result(calendar.move(path,args["day"],args["etag"],args["destination"],args["destination_etag"]));return
                    if self.path=="/catalog-refresh":
                        if not connection.connected:
                            self.result({"error":"Connecter Cookidoo avant d'actualiser le catalogue."},409);return
                        counts={}
                        for action in ("collections","managed","created"):
                            try:
                                payload=connection.run(action,{})
                                catalog.remember_browsed(path,action,payload)
                                counts[action]="ok"
                            except Exception:
                                counts[action]="unavailable"
                        with mem.connection(path,True) as c:
                            total=c.execute("SELECT count(*) FROM recipe").fetchone()[0]
                        self.result({"sources":counts,"catalogue":total});return
                    if self.path=="/supper-enrich":
                        self.result(supper.refresh_card(path,connection,args["kind"],args["id"]));return
                    endpoint={"/ingredients":needs.save_ingredient,"/inventory":supply.save_stock,
                              "/shopping-item":supply.save_item,"/cook-import":cooklang.ingest,
                              "/cook-approval":cooklang.approval}[self.path]
                    data=args["documents"] if self.path=="/cook-import" else args
                    self.result(endpoint(path,data));return
                if self.path in sync_routes:
                    if self.role() != "admin" or self.path in ("/sync-confirm","/sync-publish-day") and not enable_sync:
                        self.result({"error":"Synchronisation non autorisée."},403);return
                    owner = self.sync_owner()
                    if self.path == "/sync-publish-day":
                        data = sync.publish_day(path,connection,args["day"],args["etag"],owner,emit)
                    elif self.path == "/sync-preview":
                        data = sync.preview(path,connection,args["day"],owner)
                        data["can_confirm"] = enable_sync and data["status"] == "pending"
                    elif self.path == "/sync-confirm":
                        data = sync.confirm(path,connection,args["id"],owner)
                    else:
                        data = sync.reconcile(path,connection,args["id"],owner)
                    self.result(data);return
                if self.path=="/calendar-edit":
                    self.result(calendar.edit(path,args["day"],args["etag"],args.get("main"),args.get("side"),args["locked"],args.get("source","manual"),args.get("components")));return
                if self.path=="/connect":
                    if self.role()!="admin":
                        self.result({"error":"forbidden"},403);return
                    email,password=args.get("email"),args.get("password")
                    if not isinstance(email,str) or not 1<=len(email)<=320 or not isinstance(password,str) or not 1<=len(password)<=1024:raise ValueError()
                    connection.connect(email,password)
                    self.result({"connected":True});return
                action=self.path.removeprefix("/api/")
                if action not in actions:raise ValueError()
                if action in {"calendar_preview","calendar_confirm"}:
                    self.result({"error":"Utiliser la synchronisation du calendrier SQLite."},403);return
                if not connection.connected:
                    self.result({"error":"Connecter Cookidoo pour utiliser cette fonction."},409);return
                result=connection.run(action,args)
                catalog.remember_browsed(path,"cookidough_discover" if action=="cookidough_discover" else action,result)
                self.result(result)
            except calendar.Conflict as e:
                self.result({"error":str(e)},409)
            except ValueError as e:
                self.result({"error":str(e) if self.path in post_routes else "Requête invalide"},400)
            except Exception as e:
                self.result({"error":"Échec : "+legacy.diagnostic(e)},400)
    return Handler

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--version",action="version",version=bridge_build.LABEL)
    p.add_argument("--db",type=Path,default=mem.default_path())
    p.add_argument("--no-browser",action="store_true")
    p.add_argument("--prepare-only",action="store_true",
                   help="Sauvegarder et migrer SQLite, puis quitter")
    p.add_argument("--login",action="store_true",help="Connexion préalable facultative dans le terminal")
    p.add_argument("--listen",default=HOST)
    p.add_argument("--rebuild-cooklang-index",action="store_true",
                   help="Recalculer l’index depuis les documents .cook, puis quitter")
    p.add_argument("--enable-cookidoo-sync",action="store_true",help="Autoriser les ajouts après confirmation explicite")
    p.add_argument("--port",type=int,default=PORT)
    p.add_argument("--https-host")
    p.add_argument("--cert",type=Path)
    p.add_argument("--key",type=Path)
    a=p.parse_args()
    tls=None
    if a.listen!=HOST or a.https_host or a.cert or a.key:
        if not a.https_host or not a.cert or not a.key:
            p.error("Accès hors boucle locale : hôte, certificat et clé TLS requis.")
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version=ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(a.cert,a.key)
    backup = family_release.prepare(a.db)
    if backup:
        print("Sauvegarde SQLite vérifiée :",backup,flush=True)
    if a.rebuild_cooklang_index:
        print("Versions Cooklang réindexées :",cooklang.rebuild(a.db),flush=True)
        return
    if a.prepare_only:
        print("Migrations et intégrité SQLite vérifiées.",flush=True)
        return
    connection=LocalConnection()
    token=secrets.token_urlsafe(32)
    try:
        if a.login:
            connection.connect(input("Courriel Cookidoo : ").strip(),getpass.getpass("Mot de passe Cookidoo : "))
        factory=lambda port:handler(a.db,connection,port,token,a.https_host,a.enable_cookidoo_sync)
        with analytics.dashboard_server(a.db,a.listen,a.port,a.https_host,tls,factory) as server:
            url=f"{'https' if tls else 'http'}://{a.https_host or HOST}:{server.server_port}/"
            print(f"Cookidoo Bridge {bridge_build.LABEL} : {url}",flush=True)
            print(f"Code : {Path(__file__).resolve()} ; SQLite : {a.db.resolve()}",flush=True)
            if not a.no_browser:webbrowser.open(url)
            server.serve_forever()
    except KeyboardInterrupt:pass
    finally:connection.close()

if __name__=="__main__":main()
