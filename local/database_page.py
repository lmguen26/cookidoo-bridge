"""Read-only SQLite explorer interface."""
PANEL = """
<h1>Explorateur SQLite</h1><p>Lecture seule · données enregistrées sur cet ordinateur, indépendamment de la connexion Cookidoo.</p>
<section class="ui-panel"><div id="db-summary"></div>
<form id="db-filter"><label>Table <select id="db-table"></select></label>
<label>Recherche globale <input id="db-q" maxlength="200"></label>
<label>Colonne <select id="db-column"></select></label>
<label>Valeur exacte <input id="db-value" maxlength="500"></label>
<label>Trier par <select id="db-sort"></select></label>
<label>Ordre <select id="db-direction"><option value="asc">Croissant</option><option value="desc">Décroissant</option></select></label>
<label>Lignes par page <select id="db-limit"><option>25</option><option selected>50</option><option>100</option></select></label>
<button>Appliquer</button><button type="button" id="db-reset" class="secondary">Réinitialiser</button></form>
<p id="db-status" role="status"></p>
<div style="overflow:auto;max-height:65vh"><table id="db-grid" style="border-collapse:collapse;min-width:100%"></table></div>
<div class="ui-actions"><button id="db-prev" class="secondary">Précédent</button><button id="db-next" class="secondary">Suivant</button></div>
<details><summary>Structure de la table</summary><div id="db-schema"></div></details></section>
"""
SCRIPT = r"""
(async()=>{
const {request,elem:el}=BridgeUI,$=id=>document.getElementById(id);
let page=1,seq=0;
function options(node,values){node.replaceChildren();for(const [value,label] of values){const o=el('option',label);o.value=value;node.append(o)}}
async function load(reset=false){
 const run=++seq;
 if(reset){page=1;options($('db-column'),[['','Toutes']]);options($('db-sort'),[['','Clé primaire']]);$('db-value').value=''}
 const params=new URLSearchParams({table:$('db-table').value,q:$('db-q').value,column:$('db-column').value,value:$('db-value').value,sort:$('db-sort').value,direction:$('db-direction').value,limit:$('db-limit').value,page});
 try{
  const data=await request('/database-rows?'+params);if(run!==seq)return;
  for(const id of ['db-column','db-sort']){const old=$(id).value;options($(id),[['',id==='db-column'?'Toutes':'Clé primaire'],...data.columns.map(c=>[c.name,c.name])]);$(id).value=old}
  const grid=$('db-grid'),head=el('tr');grid.replaceChildren();
  for(const c of data.columns){const th=el('th',c.name);th.style.cssText='text-align:left;padding:8px;border-bottom:1px solid gray;white-space:nowrap';head.append(th)}
  const thead=el('thead');thead.append(head);grid.append(thead);const body=el('tbody');
  for(const row of data.rows){const tr=el('tr');for(const c of data.columns){const v=row[c.name],td=el('td',v===null?'NULL':String(v));td.style.cssText='padding:8px;border-bottom:1px solid #ccc;max-width:320px;overflow-wrap:anywhere;vertical-align:top';tr.append(td)}body.append(tr)}grid.append(body);
  $('db-schema').replaceChildren(...data.columns.map(c=>el('p',c.name+' · '+c.type+(c.pk?' · clé primaire':'')+(c.notnull?' · requis':''))));
  $('db-status').textContent=data.total+' ligne(s) filtrée(s) · page '+page+' / '+Math.max(1,Math.ceil(data.total/data.limit));
  $('db-prev').disabled=page===1;$('db-next').disabled=page*data.limit>=data.total;
 }catch(e){if(run===seq)$('db-status').textContent=e.message}
}
try{
 const tables=await request('/database-tables');options($('db-table'),tables.map(t=>[t.name,t.label+' ('+t.count+')']));
 $('db-summary').textContent=tables.length+' tables opérationnelles accessibles. Les comptes et sessions sont exclus.';
 $('db-table').onchange=()=>load(true);$('db-filter').onsubmit=e=>{e.preventDefault();page=1;void load()};
 $('db-reset').onclick=()=>{$('db-q').value='';$('db-direction').value='asc';void load(true)};
 $('db-prev').onclick=()=>{if(page>1){page--;void load()}};$('db-next').onclick=()=>{page++;void load()};
 if(tables.length)await load(true);
}catch(e){$('db-status').textContent=e.message}
})();
"""
