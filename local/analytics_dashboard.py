"""Local analytics dashboard on loopback only. No Cookidoo login/network writes."""
import argparse
import datetime as dt
import html
import json
import secrets
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import family_memory as mem
import family_analytics as ana

HOST="127.0.0.1"
PORT=8767
TOKEN=secrets.token_urlsafe(32)
PAGE="""<!doctype html><html lang="fr"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Cookidoo Bridge | Analytique</title>
<style>
*{box-sizing:border-box}body{font:16px system-ui,sans-serif;background:#f4f6f5;color:#192d27;margin:0}main{max-width:1200px;margin:auto;padding:24px}h1{font-size:27px;margin:0}h2{font-size:20px}small,.muted{color:#52645e}header{margin-bottom:20px}section{background:white;border:1px solid #dce3df;border-radius:12px;padding:18px;margin:14px 0}.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}.kpi{background:#eaf2ee;padding:15px;border-radius:9px}.kpi strong{font-size:28px;display:block}button,input,select{font:inherit;padding:8px;border:1px solid #bacbc2;border-radius:6px}button{cursor:pointer;background:#1c6350;color:white}button.secondary{background:white;color:#1c6350}table{border-collapse:collapse;width:100%}th,td{text-align:left;border-bottom:1px solid #e3e8e5;padding:8px;vertical-align:top}th{font-size:13px;color:#52645e}td:last-child{white-space:nowrap}.scroll{overflow:auto}.heat{display:grid;grid-auto-flow:column;grid-template-rows:repeat(7,12px);grid-auto-columns:12px;gap:3px;overflow:auto;padding-bottom:8px}.cell{border-radius:2px;background:#dfe6e2}.active{background:#1d7858}.high{background:#104630}.unknown{background:#d8a247}.atypical{background:#a6a1bf}.spacer{background:transparent}.line{display:flex;flex-wrap:wrap;align-items:center;gap:8px}.bar{height:8px;background:#23795c;border-radius:4px;min-width:0}.legend{display:flex;gap:12px;flex-wrap:wrap;font-size:13px}.legend span:before{content:'';display:inline-block;width:12px;height:12px;background:var(--c);margin-right:5px}.error{color:#a02727}a{color:#155c49}@media(max-width:600px){main{padding:12px}section{padding:12px}td{font-size:14px}}
</style><main><header><h1>Cookidoo Bridge · Intelligence culinaire</h1><p class="muted">V0.6.5.3.1 · Mémoire locale · Affectations au calendrier, pas consommation.</p></header>
<div class="line"><label>Du <input id="start" type="date"></label><label>au <input id="end" type="date"></label><button id="refresh">Analyser</button></div><p id="status" role="status"></p><div id="out"></div>
<section><h2>Exclusions et catégories</h2><p>La mouture du café est détectée par un ensemble restreint de titres. Les autres exclusions doivent être confirmées. Rien n'est supprimé.</p><div id="policy"></div><h3>Période atypique</h3><form id="period" class="line"><input id="pstart" aria-label="Début" type="date" required><input id="pend" aria-label="Fin" type="date" required><input id="plabel" aria-label="Motif" placeholder="Voyage sabbatique" maxlength="200" required><button>Exclure de l'analyse</button></form><div id="periods"></div></section>
<script>
const token=TOKEN_PLACEHOLDER;
const $=id=>document.getElementById(id);
function el(tag,text,cls){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n}
async function api(path,data){const options={headers:{'X-Local-Token':token}};if(data!==undefined){options.method='POST';options.headers['Content-Type']='application/json';options.body=JSON.stringify(data)}const r=await fetch(path,options);if(!r.ok)throw Error('Requête refusée ('+r.status+')');return r.json()}
function section(title){const n=el('section');n.append(el('h2',title));$('out').append(n);return n}
function table(parent,headers,rows){const scroll=el('div',undefined,'scroll'),t=el('table'),h=el('tr');headers.forEach(x=>h.append(el('th',x)));t.append(h);rows.forEach(row=>{const tr=el('tr');row.forEach(x=>{const td=el('td');if(x instanceof Node)td.append(x);else td.textContent=x??'—';tr.append(td)});t.append(tr)});scroll.append(t);parent.append(scroll)}
function action(label,fn){const b=el('button',label,'secondary');b.type='button';b.onclick=async()=>{try{await fn();await load()}catch(e){$('status').textContent=e.message}};return b}
async function setRule(r,cat,exclude){await api('/policy',{kind:r.kind,id:r.id??r.recipe_id,category:cat,excluded:exclude,reason:'Validation locale'})}
function controls(r){const wrap=el('div',undefined,'line'),select=el('select');for(const [v,label] of [['unclassified','Non classée'],['main','Plat principal'],['side','Accompagnement'],['sauce','Sauce'],['dessert','Dessert'],['base','Base'],['drink','Boisson'],['technical','Technique']]){const o=el('option',label);o.value=v;select.append(o)}select.value=r.category??'unclassified';wrap.append(select,action('Classer',()=>setRule(r,select.value,false)),action('Exclure',()=>setRule(r,select.value,true)));return wrap}
function render(r){$('out').replaceChildren();if(r.status!=='ok'){$('out').append(el('p','Aucun historique disponible.'));return}if(!$('start').value)$('start').value=r.start;if(!$('end').value)$('end').value=r.end;
const s=section('Synthèse brute et filtrée'),k=el('div',undefined,'kpis');for(const [label,value] of [['Affectations brutes',r.raw.entries],['Recettes brutes',r.raw.distinct],['Affectations retenues',r.filtered.entries],['Recettes retenues',r.filtered.distinct],['Jours inconnus',r.raw.unknown_days],['Affectations techniques / exclues',r.filtered.excluded_entries],['Jours atypiques',r.filtered.atypical_days]]){const a=el('div',undefined,'kpi');a.append(el('small',label),el('strong',value.toLocaleString('fr-CA')));k.append(a)}s.append(k);
const heat=section('Calendrier thermique');heat.append(el('p','Vert : affectations retenues. Gris : jour connu sans affectation retenue. Ocre : inconnu. Mauve : période atypique.','muted'));let years={};for(const d of r.heatmap)(years[d.date.slice(0,4)]??=[]).push(d);for(const [year,days] of Object.entries(years)){heat.append(el('h3',year));const g=el('div',undefined,'heat');const pad=(new Date(days[0].date+'T12:00:00Z').getUTCDay()+6)%7;for(let i=0;i<pad;i++)g.append(el('span',undefined,'cell spacer'));for(const d of days){const n=el('span',undefined,'cell '+(d.state==='active'&&d.count>=4?'high':d.state));n.title=d.date+' : '+d.state+' / '+d.count+' retenues, '+d.raw_count+' brutes';n.setAttribute('aria-label',n.title);g.append(n)}heat.append(g)}
const rank=section('50 recettes les plus récurrentes');table(rank,['Recette','Affectations','Dernière date','Score pondéré','Catégorie / exclusion'],r.ranked.map(x=>[x.title,x.count,x.last,x.recency_weighted_count,controls(x)]));
const old=section('Recettes à redécouvrir');old.append(el('p','Au moins deux affectations et dernière planification il y a 365 jours ou plus, par rapport à la fin choisie.','muted'));table(old,['Recette','Affectations','Dernière date'],r.forgotten.map(x=>[x.title,x.count,x.last]));
const pairs=section('Associations de recettes');pairs.append(el('p','Même journée, pas nécessairement même repas.','muted'));table(pairs,['Recette A','Recette B','Jours communs'],r.associations.map(x=>[x.a.title,x.b.title,x.same_day_count]));
for(const [prefix,title] of [['year:','Évolution annuelle'],['month:','Évolution mensuelle'],['season:','Saisonnalité — mois agrégés'],['weekday:','Habitudes par jour de semaine']]){const a=section(title);table(a,['Période','Jours connus','Inconnus','Affectations','Recettes distinctes','Par jour connu'],Object.entries(r.groups).filter(([k])=>k.startsWith(prefix)).map(([k,v])=>[k.slice(prefix.length),v.known,v.unknown,v.entries,v.distinct_recipes,v.entries_per_known_day]))}
const ex=section('Recettes exclues');table(ex,['Recette','Affectations','Réintégrer'],r.excluded.map(x=>[x.title,x.count,action('Réintégrer',()=>setRule(x,'unclassified',false))]));
}
async function load(){ $('status').textContent='Analyse locale…';try{const q=new URLSearchParams();if($('start').value)q.set('start',$('start').value);if($('end').value)q.set('end',$('end').value);const [r,p]=await Promise.all([api('/analytics?'+q),api('/policy')]);render(r);$('policy').replaceChildren();$('policy').append(el('h3','Suggestions : mouture du café'));table($('policy'),['Recette','Confirmer'],p.coffee_suggestions.map(x=>[x.title,action('Confirmer technique',()=>setRule(x,'technical',true))]));$('policy').append(el('h3','Règles enregistrées'));table($('policy'),['Identifiant','Catégorie','Exclue','Modifier'],p.rules.map(x=>[x.recipe_id,x.category,x.excluded?'Oui':'Non',controls(x)]));$('periods').replaceChildren();table($('periods'),['Début','Fin','Motif','Action'],p.periods.map(x=>[x.start_day,x.end_day,x.label,action('Retirer',()=>api('/period-remove',{id:x.id}))]));$('status').textContent='Analyse terminée.'}catch(e){$('status').textContent=e.message}}
$('refresh').onclick=load;$('period').onsubmit=async e=>{e.preventDefault();try{await api('/period',{start:$('pstart').value,end:$('pend').value,label:$('plabel').value});await load()}catch(e){$('status').textContent=e.message}};load();
</script></main></html>"""

def handler(path,port=PORT,token=TOKEN):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):pass
        def respond(self,status,body,kind="application/json; charset=utf-8"):
            raw=body.encode("utf-8")
            self.send_response(status);self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(raw)))
            self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
            self.send_header("Referrer-Policy","no-referrer");self.end_headers();self.wfile.write(raw)
        def result(self,value,status=200):self.respond(status,json.dumps(value,ensure_ascii=False))
        def allowed(self,auth=True):
            return self.headers.get("Host")==f"{HOST}:{port}" and self.headers.get("Origin") in (None,f"http://{HOST}:{port}") and (not auth or secrets.compare_digest(self.headers.get("X-Local-Token",""),token))
        def do_GET(self):
            route=urllib.parse.urlsplit(self.path)
            if not self.allowed(route.path!="/"):self.result({"error":"forbidden"},403);return
            try:
                if route.path=="/":self.respond(200,PAGE.replace("TOKEN_PLACEHOLDER",json.dumps(token)),"text/html; charset=utf-8")
                elif route.path=="/analytics":
                    q=urllib.parse.parse_qs(route.query)
                    self.result(ana.analyze(path,q.get("start",[None])[0],q.get("end",[None])[0]))
                elif route.path=="/policy":self.result(ana.read_policy(path))
                else:self.result({"error":"not_found"},404)
            except Exception:self.result({"error":"invalid_request_or_database"},400)
        def do_POST(self):
            if not self.allowed():self.result({"error":"forbidden"},403);return
            try:
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=4096:raise ValueError()
                data=json.loads(self.rfile.read(size))
                if self.path=="/policy":ana.set_policy(path,data["kind"],data["id"],data["category"],data["excluded"],data.get("reason",""))
                elif self.path=="/period":ana.add_period(path,data["start"],data["end"],data["label"])
                elif self.path=="/period-remove":ana.remove_period(path,data["id"])
                else:self.result({"error":"not_found"},404);return
                self.result({"ok":True})
            except Exception:self.result({"error":"invalid_request_or_database"},400)
    return Handler

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--db",type=Path,default=mem.default_path())
    p.add_argument("--no-browser",action="store_true")
    a=p.parse_args()
    mem.verify(a.db)
    with ThreadingHTTPServer((HOST,PORT),handler(a.db)) as server:
        print(f"Cookidoo Bridge V0.6.5.3.1 : http://{HOST}:{PORT}/",flush=True)
        if not a.no_browser:webbrowser.open(f"http://{HOST}:{PORT}/")
        try:server.serve_forever()
        except KeyboardInterrupt:pass

if __name__=="__main__":main()
