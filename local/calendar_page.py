"""Calendar comparison and advanced date editing."""
import bridge_ui

PAGE=r"""<h1>Calendrier Cookidoo</h1>
<p>Vos soupers choisis restent dans Ma semaine. La comparaison lit le calendrier Cookidoo. Tout ajout exige une confirmation séparée.</p><p><a href="/">Retour à Ma semaine</a></p>
<form id="range"><label>Début <input id="start" type="date" required></label><label>Horizon <select id="days"><option>7</option><option>30</option><option>90</option></select></label><button>Actualiser</button><button type="button" id="prev">− 7 jours</button><button type="button" id="next">+ 7 jours</button></form>
<p id="status" class="ui-status" role="status"></p><div id="grid" class="ui-recipe-grid library"></div>
<section><details open><summary>Journal de synchronisation</summary><div id="sync-journal"></div></details></section>
<dialog id="sync-dialog"><h2>Comparer à Cookidoo</h2><div id="sync-output"></div><button id="sync-close">Fermer</button></dialog>
<dialog id="editor"><h2 id="edit-title">Modifier le repas</h2><label>Rechercher une recette <input id="query" maxlength="120"></label><button id="search">Rechercher</button><p><label>Plat principal <select id="main"></select></label> <label>Portions du plat <input id="main-portions" type="number" min="1" max="100"></label></p><p><label>Accompagnement <select id="side"></select></label> <label>Portions de l’accompagnement <input id="side-portions" type="number" min="1" max="100"></label></p><div id="extra"></div><button type="button" id="add-component">Ajouter une préparation</button><p><label><input id="locked" type="checkbox"> Verrouiller</label></p><div class="line"><button id="save">Enregistrer</button><button id="cancel">Annuler</button></div><p id="edit-status" role="status"></p></dialog>
"""
SCRIPT=r"""
const {elem:el,request:api,button,card}=BridgeUI;
const $=id=>document.getElementById(id);
let active=null,rows=[],found=[],extra=[];
const key=r=>r?r.kind+':'+r.id:'';
function iso(d){return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')}
function shift(d,n){const x=new Date(d+'T12:00:00');x.setDate(x.getDate()+n);return iso(x)}
async function load(){try{const start=$('start').value,end=shift(start,Number($('days').value)-1);const data=await api('/calendar-local?'+new URLSearchParams({start,end}));rows=data.days;$('grid').replaceChildren();for(const r of rows){const a=el('section',null,'ui-panel');a.dataset.day=r.day;
a.append(el('h3',new Intl.DateTimeFormat('fr-CA',{weekday:'long',day:'numeric',month:'long'}).format(new Date(r.day+'T12:00:00'))));
for(const [i,ref] of r.components.entries())a.append(card(ref,{role:i===0?'Planifié localement':'Complément local'}));
a.append(el('p','Cookidoo observé : '+(r.observed.known?(r.observed.recipes.map(x=>x.title).join(' · ')||'Vide'):'Inconnu')),el('p',r.lock_conflict?'Verrou différent du plan : '+r.locked.title:r.locked?'Verrouillé':r.components.length?'Planifié localement':'Non planifié'));const b=button(r.locked?'Déverrouiller':'Modifier',async()=>{if(r.locked){try{await api('/calendar-edit',{day:r.day,etag:r.etag,main:r.main,side:r.side,locked:false});await load()}catch(e){$('status').textContent=e.message}}else await open(r)});b.disabled=r.day<iso(new Date())||r.day>shift(iso(new Date()),90);const actions=el('div',null,'ui-actions');actions.append(b);if(r.components.length&&!b.disabled)actions.append(button('Comparer à Cookidoo',()=>compare(r.day)));a.append(actions);$('grid').append(a)}$('status').textContent='Calendrier actualisé.';void journal(start,end)}catch(e){$('status').textContent=e.message}}
const syncLabels={failed:'Échec avant envoi',pending:'En attente de confirmation',already_present:'Déjà présent',conflict:'Conflit ou ajout composite à qualifier',uncertain:'Incertain : vérifier avant tout nouvel envoi',verified:'Synchronisé et vérifié',local_only:'Préparation locale'};
$('sync-close').onclick=()=>$('sync-dialog').close();
async function journal(start,end){
 const target=$('sync-journal');try{
 const rows=await api('/sync-journal?'+new URLSearchParams({start,end}));target.replaceChildren();
 for(const r of rows){
  const row=el('p',new Date(r.created_at).toLocaleString('fr-CA')+' · '+r.day+' · '+(syncLabels[r.status]||r.status));
  for(const item of r.plan||[])row.append(el('small',' · À envoyer : '+(item.title||item.id)));
  for(const item of r.observed||[])row.append(el('small',' · Observé avant envoi : '+(item.title||item.id)));
  if(r.status==='uncertain')row.append(button('Relire Cookidoo',async()=>{try{await api('/sync-reconcile',{id:r.id});await load()}catch(e){$('status').textContent=e.message}}));
  target.append(row);
 }
 }catch(e){target.textContent=e.message}
}
async function compare(day){
 const target=$('sync-output');target.textContent='Lecture de Cookidoo…';$('sync-dialog').showModal();
 try{
  const r=await api('/sync-preview',{day});target.replaceChildren(el('p',syncLabels[r.status]||r.status));
  for(const item of r.items)target.append(el('p',item.recipe.title+' · '+(syncLabels[item.status]||item.status)));
  if(r.status==='pending'&&!r.can_confirm)target.append(el('p','Publication désactivée : lancer avec -EnableCookidooSync et un compte gestionnaire.'));
  if(r.can_confirm){const confirm=button('Confirmer l’ajout dans Cookidoo',async()=>{
   confirm.disabled=true;
   try{const result=await api('/sync-confirm',{id:r.id});target.append(el('p',syncLabels[result.status]||result.status));await load()}
   catch(e){target.append(el('p',e.message))}
  });target.append(confirm)}
 }catch(e){target.textContent=e.message}
}
function options(){const previous=[ $('main').value,$('side').value ];const all=new Map([...found,...(active?.components||[])].filter(Boolean).map(r=>[key(r),r]));for(const [i,id] of ['main','side'].entries()){const select=$(id);select.replaceChildren();const empty=el('option','— Aucun —');empty.value='';select.append(empty);for(const [k,r] of all){const o=el('option',r.title);o.value=k;select.append(o)}select.value=all.has(previous[i])?previous[i]:''}
for(const row of extra){const value=row.select.value;row.select.replaceChildren();for(const [k,r] of all){const o=el('option',r.title);o.value=k;row.select.append(o)}if(all.has(value))row.select.value=value}
return all}
async function search(){try{const prior=[...found];found=await api('/calendar-candidates?'+new URLSearchParams({q:$('query').value}));const keys=[$('main').value,$('side').value,...extra.map(x=>x.select.value)];for(const r of prior)if(keys.includes(key(r))&&!found.some(x=>key(x)===key(r)))found.push(r);options()}catch(e){$('edit-status').textContent=e.message}}
function extraRow(ref){const wrap=el('p'),select=el('select'),amount=el('input');
select.setAttribute('aria-label','Préparation');amount.type='number';amount.min=1;amount.max=100;amount.placeholder='Portions';amount.setAttribute('aria-label','Portions');
amount.value=ref?.portions??'';const row={wrap,select,amount};const remove=button('Retirer',()=>{extra=extra.filter(x=>x!==row);wrap.remove()});wrap.append(select,amount,remove);$('extra').append(wrap);extra.push(row);options();if(ref)select.value=key(ref)}
$('add-component').onclick=()=>{if(extra.length<10)extraRow(null)};
async function open(r){active=r;found=[];extra=[];$('extra').replaceChildren();$('query').value='';$('edit-title').textContent=r.day;$('edit-status').textContent='';$('locked').checked=false;options();$('main').value=key(r.main);$('side').value=key(r.side);$('main-portions').value=r.components[0]?.portions??'';$('side-portions').value=r.components[1]?.portions??'';for(const ref of r.components.slice(2))extraRow(ref);$('editor').showModal();await search()}
$('search').onclick=search;$('cancel').onclick=()=>$('editor').close();
$('save').onclick=async()=>{const b=$('save');b.disabled=true;try{const all=options();await api('/calendar-edit',{day:active.day,etag:active.etag,components:[$('main').value,$('side').value,...extra.map(x=>x.select.value)].map((k,i)=>{const ref=all.get(k);return ref?{...ref,portions:i<2?(Number($(i===0?'main-portions':'side-portions').value)||null):(extra[i-2].amount.value?Number(extra[i-2].amount.value):null)}:null}).filter(Boolean),locked:$('locked').checked});$('editor').close();await load()}catch(e){$('edit-status').textContent=e.message}finally{b.disabled=false}};
$('range').onsubmit=e=>{e.preventDefault();void load()};const today=new Date();
const requested=new URLSearchParams(location.search).get('start');
$('start').value=requested&&/^\d{4}-\d\d-\d\d$/.test(requested)&&Number.isFinite(new Date(requested+'T12:00:00').getTime())?requested:shift(iso(today),-today.getDay());
for(const [id,n] of [['prev',-7],['next',7]])$(id).onclick=()=>{$('start').value=shift($('start').value,n);void load()};void load();
"""


def render(token):
    return bridge_ui.page("Calendrier Cookidoo","more",token,PAGE,SCRIPT)
