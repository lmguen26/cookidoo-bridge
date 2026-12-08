"""Local analytics dashboard on loopback only. No Cookidoo login/network writes."""
import argparse
import datetime as dt
import datetime as dt
import json
import secrets
import ssl
from http.cookies import SimpleCookie, CookieError
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import family_memory as mem
import family_analytics as ana
import family_access as access
import family_catalog as catalog
import family_planner as planner

HOST="127.0.0.1"
PORT=8767
TOKEN=secrets.token_urlsafe(32)
PAGE="""<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Cookidoo Bridge | Analytique</title>
<style>
*{box-sizing:border-box}body{font:16px system-ui,sans-serif;background:#f4f6f5;color:#192d27;margin:0}main{max-width:1200px;margin:auto;padding:24px}h1{font-size:27px;margin:0}h2{font-size:20px}small,.muted{color:#52645e}header{margin-bottom:20px}section{background:white;border:1px solid #dce3df;border-radius:12px;padding:18px;margin:14px 0}.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.kpi{background:#eaf2ee;padding:15px;border-radius:9px}.kpi strong{font-size:28px;display:block}button,input,select{font:inherit;padding:8px;border:1px solid #bacbc2;border-radius:6px}button{cursor:pointer;background:#1c6350;color:white}button.secondary{background:white;color:#1c6350}table{border-collapse:collapse;width:100%}th,td{text-align:left;border-bottom:1px solid #e3e8e5;padding:8px;vertical-align:top}th{font-size:13px;color:#52645e}td:last-child{white-space:nowrap}.scroll{overflow:auto}.heat{display:grid;grid-auto-flow:column;grid-template-rows:repeat(7,12px);grid-auto-columns:12px;gap:3px;overflow:auto;padding-bottom:8px}.cell{border-radius:2px;background:#dfe6e2}.active{background:#1d7858}.high{background:#104630}.unknown{background:#d8a247}.atypical{background:#a6a1bf}.spacer{background:transparent}.line{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.bar{height:8px;background:#23795c;border-radius:4px;min-width:0}.legend{display:flex;gap:12px;flex-wrap:wrap;font-size:13px}.legend span:before{content:'';display:inline-block;width:12px;height:12px;background:var(--c);margin-right:5px}.error{color:#a02727}a{color:#155c49}@media(max-width:600px){main{padding:12px}section{padding:12px}td{font-size:14px}}
</style><main><header><h1>Cookidoo Bridge · Intelligence culinaire</h1><p class="muted">V0.6.6 · Affectations au calendrier</p></header>
<section><h2>Scénarios</h2>
<form id="plan" class="line"><label>Début <input id="plan-start" type="date" required></label>
<label>Horizon <select id="horizon"><option>7</option><option>30</option><option>90</option></select></label>
<button>Générer</button></form><p id="plan-status" role="status"></p><div id="scenarios"></div>
</section>
<section id="settings" hidden><details><summary>Profil familial</summary><form id="profile-form">
<label for="profile-data">Préférences (JSON)</label><br><textarea id="profile-data" rows="9" style="width:100%" required></textarea>
<button>Enregistrer</button> <span id="profile-status" role="status"></span></form></details></section>
<section id="collection-panel" hidden><details><summary>Collections et enrichissement</summary><div id="catalog-status"></div><div id="collections"></div></details></section>
<button id="logout" hidden>Fermer la session</button>
<div class="line"><label>Du <input id="start" type="date"></label><label>au <input id="end" type="date"></label><button id="refresh">Analyser</button></div><p id="status" role="status"></p><div id="out"></div>
<section><h2>Exclusions et catégories</h2><p>La mouture du café est détectée par un ensemble restreint de titres. Les autres exclusions doivent être confirmées. Rien n'est supprimé.</p><div id="policy"></div><h3>Période atypique</h3><form id="period" class="line"><input id="pstart" aria-label="Début" type="date" required><input id="pend" aria-label="Fin" type="date" required><input id="plabel" aria-label="Motif" placeholder="Voyage sabbatique" maxlength="200" required><button>Exclure de l'analyse</button></form><div id="periods"></div></section>
<script>
const token=TOKEN_PLACEHOLDER;
const rights=RIGHTS_PLACEHOLDER;
const $=id=>document.getElementById(id);
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
async function api(path,data){const options={headers:{'X-Local-Token':token}};if(data!==undefined){options.method='POST';options.headers['Content-Type']='application/json';options.body=JSON.stringify(data)}const r=await fetch(path,options);if(r.status===401){location.reload();throw Error('Session expirée')}if(!r.ok)throw Error('Requête refusée ('+r.status+')');return r.json()}
function section(title){const n=el('section');n.append(el('h2',title));$('out').append(n);return n}
function table(parent,headers,rows){const scroll=el('div',undefined,'scroll'),t=el('table'),h=el('tr');headers.forEach(x=>h.append(el('th',x)));t.append(h);rows.forEach(row=>{const tr=el('tr');row.forEach(x=>{const td=el('td');if(x instanceof Node)td.append(x);else td.textContent=x??'—';tr.append(td)});t.append(tr)});scroll.append(t);parent.append(scroll)}
function action(label,fn){const b=el('button',label,'secondary');b.type='button';b.onclick=async()=>{try{await fn();await load()}catch(e){$('status').textContent=e.message}};return b}
async function setRule(r,cat,exclude){await api('/policy',{kind:r.kind,id:r.id??r.recipe_id,category:cat,excluded:exclude,reason:'Validation locale'})}
function controls(r){if(!rights.admin)return r.category??'—';const wrap=el('div',undefined,'line'),select=el('select');for(const [v,label] of [['unclassified','Non classée'],['main','Plat principal'],['side','Accompagnement'],['sauce','Sauce'],['dessert','Dessert'],['base','Base'],['drink','Boisson'],['technical','Technique']]){const o=el('option',label);o.value=v;select.append(o)}select.value=r.category??'unclassified';wrap.append(select,action('Classer',()=>setRule(r,select.value,false)),action('Exclure',()=>setRule(r,select.value,true)));return wrap}
function render(r){$('out').replaceChildren();if(r.status!=='ok'){$('out').append(el('p','Aucun historique disponible.'));return}if(!$('start').value)$('start').value=r.start;if(!$('end').value)$('end').value=r.end;
const s=section('Synthèse brute et filtrée'),k=el('div',undefined,'kpis');for(const [label,value] of [['Affectations brutes',r.raw.entries],['Recettes brutes',r.raw.distinct],['Affectations retenues',r.filtered.entries],['Recettes retenues',r.filtered.distinct],['Jours inconnus',r.raw.unknown_days],['Affectations techniques / exclues',r.filtered.excluded_entries],['Jours atypiques',r.filtered.atypical_days]]){const a=el('div',undefined,'kpi');a.append(el('small',label),el('strong',value.toLocaleString('fr-CA')));k.append(a)}s.append(k);
const heat=section('Calendrier thermique');heat.append(el('p','Vert : affectations retenues. Gris : jour connu sans affectation retenue. Ocre : inconnu. Mauve : période atypique.','muted'));let years={};for(const d of r.heatmap)(years[d.date.slice(0,4)]??=[]).push(d);for(const [year,days] of Object.entries(years)){heat.append(el('h3',year));const g=el('div',undefined,'heat');const pad=(new Date(days[0].date+'T12:00:00Z').getUTCDay()+6)%7;for(let i=0;i<pad;i++)g.append(el('span',undefined,'cell spacer'));for(const d of days){const n=el('span',undefined,'cell '+(d.state==='active'&&d.count>=4?'high':d.state));n.title=d.date+' : '+d.state+' / '+d.count+' retenues, '+d.raw_count+' brutes';n.setAttribute('aria-label',n.title);g.append(n)}heat.append(g)}
const rank=section('50 recettes les plus récurrentes');table(rank,['Recette','Affectations','Dernière date','Score pondéré','Catégorie / exclusion'],r.ranked.map(x=>[x.title,x.count,x.last,x.recency_weighted_count,controls(x)]));
const old=section('Recettes à redécouvrir');old.append(el('p','Au moins deux affectations et dernière planification il y a 365 jours ou plus, par rapport à la fin choisie.','muted'));table(old,['Recette','Affectations','Dernière date'],r.forgotten.map(x=>[x.title,x.count,x.last]));
const pairs=section('Associations de recettes');pairs.append(el('p','Même journée, pas nécessairement même repas.','muted'));table(pairs,['Recette A','Recette B','Jours communs'],r.associations.map(x=>[x.a.title,x.b.title,x.same_day_count]));
for(const [prefix,title] of [['year:','Évolution annuelle'],['month:','Évolution mensuelle'],['season:','Saisonnalité — mois agrégés'],['weekday:','Habitudes par jour de semaine']]){const a=section(title);table(a,['Période','Jours connus','Inconnus','Affectations','Recettes distinctes','Par jour connu'],Object.entries(r.groups).filter(([k])=>k.startsWith(prefix)).map(([k,v])=>[k.slice(prefix.length),v.known,v.unknown,v.entries,v.distinct_recipes,v.entries_per_known_day]))}
const ex=section('Recettes exclues');table(ex,['Recette','Affectations','Réintégrer'],r.excluded.map(x=>[x.title,x.count,rights.admin?action('Réintégrer',()=>setRule(x,'unclassified',false)):'—']));
}
async function load(){ $('status').textContent='Analyse locale…';try{const q=new URLSearchParams();if($('start').value)q.set('start',$('start').value);if($('end').value)q.set('end',$('end').value);const [r,p]=await Promise.all([api('/analytics?'+q),api('/policy')]);render(r);$('policy').replaceChildren();$('policy').append(el('h3','Suggestions : mouture du café'));table($('policy'),['Recette','Confirmer'],p.coffee_suggestions.map(x=>[x.title,rights.admin?action('Confirmer technique',()=>setRule(x,'technical',true)):'—']));$('policy').append(el('h3','Règles enregistrées'));table($('policy'),['Identifiant','Catégorie','Exclue','Modifier'],p.rules.map(x=>[x.recipe_id,x.category,x.excluded?'Oui':'Non',controls(x)]));$('periods').replaceChildren();table($('periods'),['Début','Fin','Motif','Action'],p.periods.map(x=>[x.start_day,x.end_day,x.label,rights.admin?action('Retirer',()=>api('/period-remove',{id:x.id})):'—']));$('status').textContent='Analyse terminée.'}catch(e){$('status').textContent=e.message}}
const modes={continuity:'Continuité',balance:'Équilibre',discovery:'Découverte'};
const warnings={unknown_minutes:'Temps à vérifier',unknown_kcal_per_portion:'Nutrition à vérifier',unknown_portions:'Portions à vérifier',unknown_ingredients:'Ingrédients à vérifier',unknown_tags:'Contraintes à vérifier',unknown_equipment:'Équipement à vérifier',locked_recipe_conflicts_with_profile:'Verrouillage en conflit avec le profil',locked_during_absence:'Repas verrouillé pendant une absence',no_eligible_recipe:'Aucune recette admissible'};
async function plan(){
 const root=$('scenarios'), status=$('plan-status'); status.textContent='Calcul des scénarios…';
 try{
  const q=new URLSearchParams({start:$('plan-start').value,days:$('horizon').value});
  const r=await api('/scenarios?'+q);root.replaceChildren();
  if(r.selected.length){
   const saved=el('details');saved.append(el('summary','Plan local enregistré'));
   table(saved,['Date','Repas','Scénario'],r.selected.map(m=>[m.day,[m.main,m.side].filter(Boolean).join(' · ')||'—',modes[m.mode]]));
   root.append(saved);
  }
  for(const [mode, meals] of Object.entries(r.scenarios)){
   const box=el('details');box.open=mode==='continuity';box.append(el('summary',modes[mode]));
   table(box,['Date','Repas','Action'],meals.map(m=>{
    const cell=el('div');cell.append(el('strong',m.main?.title??'—'));
    if(m.preserved){for(const item of (m.components||[]).slice(1))cell.append(el('p',item.title));
     cell.append(el('small','Repas existant conservé'));
    }else if(m.side)cell.append(el('p',m.side.title+' (association historique)'));
    for(const warning of m.warnings)cell.append(el('p',warnings[warning]??warning));
    const button=el('button',m.locked?'Déverrouiller':'Verrouiller','secondary');
    button.type='button';button.disabled=!m.main||(m.preserved&&!m.locked);button.onclick=async()=>{
     button.disabled=true;
     try{await api('/meal-lock',{day:m.date,...(m.locked?{}:{kind:m.main.kind,id:m.main.id})});await plan()}
     catch(e){status.textContent=e.message;button.disabled=false}
    };
    return [m.date,cell,button];
   }));
   const choose=el('button','Choisir '+modes[mode]);choose.type='button';
   choose.onclick=async()=>{
    choose.disabled=true;
    try{
     await api('/scenario-selection',{start:r.start,days:r.days,mode,revision:r.revisions[mode]});
     await plan();status.textContent='Plan enregistré localement.';
    }catch(e){status.textContent=e.message;choose.disabled=false}
   };
   box.append(choose);root.append(box);
  }
  status.textContent='Scénarios calculés.';
 }catch(e){status.textContent=e.message}
}
const today=new Date();$('plan-start').value=new Date(today-today.getTimezoneOffset()*60000).toISOString().slice(0,10);
$('plan').onsubmit=e=>{e.preventDefault();void plan()};
$('logout').hidden=!rights.mobile;
$('logout').onclick=async()=>{await api('/logout',{});location.reload()};
async function collections(){
 const result=await api('/catalog'); const root=$('collections');root.replaceChildren();
 $('catalog-status').textContent=result.details.cached+' / '+result.details.eligible+' détails mis en cache';
 table(root,['Collection','Références','Fonction'],result.collections.map(r=>{
  const select=el('select');select.setAttribute('aria-label','Fonction de '+r.title);
  for(const [v,label] of [['unclassified','Non classée'],['favorites','Favoris locaux'],['weekday','Semaine'],['occasion','Occasion'],['discovery','Découverte'],['archive','Archive']]){
   const option=el('option',label);option.value=v;select.append(option);
  }
  select.value=r.function;select.onchange=async()=>{try{await api('/collection-function',{source:r.source,id:r.id,function:select.value})}catch(e){$('catalog-status').textContent=e.message;await collections()}};
  return [r.title,r.recipe_count,select];
 }));
}
if(rights.admin){
 $('settings').hidden=false;$('collection-panel').hidden=false;
 collections().catch(e=>{$('catalog-status').textContent=e.message});
 api('/profile').then(r=>{$('profile-data').value=JSON.stringify(r,null,2)}).catch(e=>{$('profile-status').textContent=e.message});
 $('profile-form').onsubmit=async e=>{e.preventDefault();try{
  const profile=await api('/profile',JSON.parse($('profile-data').value));
  $('profile-data').value=JSON.stringify(profile,null,2);$('profile-status').textContent='Profil enregistré.';
 }catch(error){$('profile-status').textContent=error.message}};
}
$('period').hidden=!rights.admin;
$('refresh').onclick=load;$('period').onsubmit=async e=>{e.preventDefault();try{await api('/period',{start:$('pstart').value,end:$('pend').value,label:$('plabel').value});await load()}catch(e){$('status').textContent=e.message}};load();
</script></main></html>"""

LOGIN = """<!doctype html><html lang="fr"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Connexion Cookidoo Bridge</title>
<style>body{font:18px system-ui;margin:2em auto;padding:1em;max-width:28em}
label,input,button{display:block;margin:.6em 0;font:inherit}input,button{padding:.5em}</style>
<h1>Cookidoo Bridge</h1><form><label>Identifiant<input name="username" autocomplete="username" maxlength="40" required></label>
<label>Mot de passe<input name="password" type="password" autocomplete="current-password" maxlength="256" required></label>
<button>Connexion</button><p role="status"></p></form><script>
document.querySelector('form').onsubmit=async e=>{
 e.preventDefault();
 const status=document.querySelector('[role=status]');
 try{
  const response=await fetch('/login',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify(Object.fromEntries(new FormData(e.target)))});
  if(response.ok)location.reload();else status.textContent='Connexion refusée.';
 }catch(error){status.textContent='Connexion indisponible.'}
};</script></html>"""
ADMIN_ROUTES = {"/policy", "/period", "/period-remove", "/profile", "/collection-function"}

def handler(path, port=PORT, token=TOKEN, https_host=None):
    host = https_host or HOST
    origin = f"{'https' if https_host else 'http'}://{host}:{port}"
    cookie_name = "__Host-cookidoo"

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def respond(self,status,body,kind="application/json; charset=utf-8",cookie=None):
            raw=body.encode("utf-8")
            self.send_response(status);self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(raw)))
            self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.send_header("Referrer-Policy","no-referrer")
            if cookie is not None:self.send_header("Set-Cookie",cookie)
            try:
                self.end_headers()
                self.wfile.write(raw)
            except (BrokenPipeError,ConnectionResetError):
                # A navigation can cancel an in-flight dashboard response.
                return
        def result(self,value,status=200):self.respond(status,json.dumps(value,ensure_ascii=False))
        def session(self):
            try:
                cookie = SimpleCookie(self.headers.get("Cookie", ""))
                return cookie[cookie_name].value if cookie_name in cookie else None
            except CookieError:
                return None

        def allowed(self):
            expected_origin = origin if https_host and self.command == "POST" else None
            return (self.headers.get("Host") == f"{host}:{port}" and
                    self.headers.get("Origin") in (expected_origin, origin))

        def role(self):
            if https_host:
                return access.role(path, self.session())
            supplied = self.headers.get("X-Local-Token", "")
            return "admin" if supplied.isascii() and secrets.compare_digest(supplied, token) else None

        def do_GET(self):
            if not self.allowed():
                self.result({"error":"forbidden"},403)
                return
            route = urllib.parse.urlsplit(self.path)
            try:
                role = self.role()
                if route.path == "/":
                    if https_host and not role:
                        page = LOGIN
                    else:
                        rights = {"admin": not https_host or role == "admin", "mobile": bool(https_host)}
                        page = PAGE.replace("TOKEN_PLACEHOLDER", json.dumps("" if https_host else token))
                        page = page.replace("RIGHTS_PLACEHOLDER", json.dumps(rights))
                    self.respond(200, page, "text/html; charset=utf-8")
                    return
                if not role:
                    self.result({"error":"forbidden"},401 if https_host else 403)
                    return
                query = urllib.parse.parse_qs(route.query)
                if route.path == "/analytics":
                    self.result(ana.analyze(path,query.get("start",[None])[0],query.get("end",[None])[0]))
                elif route.path == "/policy":
                    self.result(ana.read_policy(path))
                elif route.path == "/scenarios":
                    result = planner.generate(path, query["start"][0], int(query.get("days", ["7"])[0]))
                    end = dt.date.fromisoformat(result["start"]) + dt.timedelta(days=result["days"]-1)
                    self.result({**result, "selected": planner.selected(path, result["start"], end.isoformat())})
                elif route.path == "/profile" and role == "admin":
                    self.result(planner.profile(path))
                elif route.path == "/catalog" and role == "admin":
                    self.result({**catalog.catalog(path), "details": catalog.detail_progress(path)})
                else:
                    self.result({"error":"not_found"},404)
            except Exception:
                self.result({"error":"invalid_request_or_database"},400)

        def do_POST(self):
            if not self.allowed():
                self.result({"error":"forbidden"},403)
                return
            is_login = https_host and self.path == "/login"
            try:
                role = self.role() if not is_login else None
                if not is_login and (not role or self.path in ADMIN_ROUTES and role != "admin"):
                    self.result({"error":"forbidden"},401 if https_host and not role else 403)
                    return
                size = int(self.headers.get("Content-Length","0"))
                if self.headers.get_content_type() != "application/json" or not 0 < size <= 65536:
                    raise ValueError()
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError()
                if is_login:
                    session = access.login(path, data.get("username"), data.get("password"))
                    if not session:
                        self.result({"error":"forbidden"},403)
                    else:
                        self.respond(200, '{"ok":true}', cookie=f"{cookie_name}={session}; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200")
                    return
                if self.path == "/logout" and https_host:
                    access.logout(path, self.session())
                    self.respond(200, '{"ok":true}', cookie=f"{cookie_name}=; Secure; HttpOnly; SameSite=Strict; Path=/; Max-Age=0")
                    return
                if self.path == "/policy":
                    ana.set_policy(path,data["kind"],data["id"],data["category"],data["excluded"],data.get("reason",""))
                elif self.path == "/period":
                    ana.add_period(path,data["start"],data["end"],data["label"])
                elif self.path == "/period-remove":
                    ana.remove_period(path,data["id"])
                elif self.path == "/collection-function":
                    catalog.classify(path, data["source"], data["id"], data["function"])
                elif self.path == "/profile":
                    self.result(planner.save_profile(path, data))
                    return
                elif self.path == "/scenario-selection":
                    self.result(planner.select_scenario(path, data["start"], data["days"], data["mode"], data["revision"]))
                    return
                elif self.path == "/meal-lock":
                    planner.lock(path, data["day"], data.get("kind"), data.get("id"))
                else:
                    self.result({"error":"not_found"},404)
                    return
                self.result({"ok":True})
            except Exception:
                self.result({"error":"invalid_request_or_database"},400)
    return Handler

def dashboard_server(path, listen, port, https_host=None, tls=None, handler_factory=None):
    if (https_host is None) != (tls is None) or (listen != HOST and tls is None):
        raise ValueError("HTTPS requis hors boucle locale")
    class DashboardServer(ThreadingHTTPServer):
        def get_request(self):
            socket, address = super().get_request()
            socket.settimeout(10)
            if tls:
                socket = tls.wrap_socket(socket, server_side=True, do_handshake_on_connect=False)
            return socket, address

    factory = handler_factory or (lambda p: handler(path, p, https_host=https_host))
    server = DashboardServer((listen, port), factory(port))
    server.RequestHandlerClass = factory(server.server_port)
    return server


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",type=Path,default=mem.default_path())
    p.add_argument("--no-browser",action="store_true")
    p.add_argument("--listen", default=HOST)
    p.add_argument("--port", type=int, default=PORT)
    p.add_argument("--https-host")
    p.add_argument("--cert", type=Path)
    p.add_argument("--key", type=Path)
    a=p.parse_args()
    tls = None
    if a.https_host or a.cert or a.key or a.listen != HOST:
        if not a.https_host or not a.cert or not a.key or not 1024 <= a.port <= 65535:
            p.error("HTTPS exige un hôte, un certificat, une clé et un port de 1024 à 65535")
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version = ssl.TLSVersion.TLSv1_2
        tls.load_cert_chain(a.cert, a.key)
    mem.verify(a.db)
    address = f"{'https' if tls else 'http'}://{a.https_host or HOST}:{a.port}/"
    with dashboard_server(a.db, a.listen, a.port, a.https_host, tls) as server:
        print(f"Cookidoo Bridge V0.6.6 : {address}",flush=True)
        if not a.no_browser:webbrowser.open(address)
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
