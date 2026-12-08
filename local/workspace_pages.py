"""Views served by the unified Bridge on its existing authenticated origin."""

STYLE = """<style>
*{box-sizing:border-box}body{font:16px system-ui;background:#f4f6f5;color:#20352c;margin:auto;max-width:1050px;padding:16px}
a{color:#165c46}section,article{background:white;border:1px solid #dce5df;border-radius:10px;padding:14px;margin:12px 0}
form,.line{display:flex;gap:10px;flex-wrap:wrap;align-items:end}label{display:grid;gap:4px}button,input,select,textarea{
font:inherit;padding:9px;border:1px solid #b9c9bf;border-radius:7px;background:white;color:inherit;max-width:100%}
button{cursor:pointer}h2,h3{margin-top:0}pre{white-space:pre-wrap;overflow-wrap:anywhere}p{overflow-wrap:anywhere}
summary{cursor:pointer}input[type=number]{width:9rem}.record{border-top:1px solid #dce5df;padding:10px 0}
small{display:block;color:#52645e}textarea{width:min(100%,26rem)}
</style>"""
COMMON = """
const token=TOKEN_PLACEHOLDER, admin=ADMIN_PLACEHOLDER;
const $=id=>document.getElementById(id);
const el=(tag,text)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;return n};
const button=(text,fn)=>{const b=el('button',text);b.type='button';b.onclick=fn;return b};
function options(select,entries){select.replaceChildren();for(const [key,label] of entries){const item=el('option',label);item.value=key;select.append(item)}}
function message(text){$('status').textContent=text}
function iso(d){return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')}
async function api(url,payload){const opts={headers:{'X-Local-Token':token}};
 if(payload!==undefined){opts.method='POST';opts.headers['Content-Type']='application/json';opts.body=JSON.stringify(payload)}
 const response=await fetch(url,opts);if(response.status===401)location.reload();
 const result=await response.json();if(!response.ok)throw Error(result.error||'Requête refusée');return result;
}
function guard(fn){return async e=>{e?.preventDefault();try{await fn(e)}catch(error){message(error.message)}}}
function field(parent,label,type='text',value=''){const node=el('label',label),input=el('input');input.type=type;input.value=value??'';node.append(input);parent.append(node);return input}
function saveFile(name,content,type){const url=URL.createObjectURL(new Blob([content],{type}));const a=el('a');a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
"""
VIEWS = {
    "inventory": ("Inventaire", """
<section id="registry" hidden><h2>Référentiel des ingrédients</h2><form id="ingredient">
<label>Nom français<input name="name" maxlength="120" required></label>
<label>Identifiant stable (facultatif)<input name="id" maxlength="120"></label>
<label>Alias séparés par une virgule<input name="aliases"></label>
<label>Catégorie<input name="category" placeholder="Protéines, légumes…"></label>
<label>Unité canonique<input name="unit" placeholder="g, ml, unité…"></label>
<label>Commerce préféré<input name="store" placeholder="Costco, Maxi…"></label>
<label>Provenance<input name="provenance"></label><button>Enregistrer l’ingrédient</button></form></section>
<section><h2>Stock</h2><form id="stock">
<label>Ingrédient<select name="ingredient_id" id="ingredients" required></select></label>
<label>Type<select name="mode"><option value="pantry">Garde-manger</option><option value="frozen">Congélateur / protéines</option></select></label>
<label>Niveau<select name="level"><option value="unknown">Inconnu</option><option value="absent">Absent</option><option value="low">Faible</option><option value="sufficient">Suffisant</option><option value="abundant">Abondant</option></select></label>
<label>Quantité<input name="quantity" type="number" step="any" min="0"></label>
<label>Unité<input name="unit" placeholder="g, ml, unité…"></label>
<label>Pièces<input name="pieces" type="number" min="1"></label>
<label>Grammes par pièce<input name="piece_weight_g" type="number" step="any" min="0"></label>
<label>Acheté le<input name="purchased" type="date"></label><label>Congelé le<input name="frozen" type="date"></label>
<button>Valider le stock</button><button type="reset">Nouvelle saisie</button></form><div id="stocks"></div></section>
""", """
const stock=$('stock');let editing=null;
$('registry').hidden=!admin;
$('ingredient').onsubmit=guard(async e=>{
 const data=Object.fromEntries(new FormData(e.target));
 for(const name of Object.keys(data))if(!data[name])delete data[name];
 data.aliases=(data.aliases||'').split(',').map(x=>x.trim()).filter(Boolean);
 await api('/ingredients',data);e.target.reset();await load();message('Ingrédient enregistré.');
});
stock.onreset=()=>{editing=null};
stock.onsubmit=guard(async e=>{
 const data=Object.fromEntries(new FormData(e.target));const numeric=['quantity','pieces','piece_weight_g'];
 for(const name of Object.keys(data)){if(data[name]==='')delete data[name];else if(numeric.includes(name))data[name]=Number(data[name])}
 if(data.mode==='pantry')for(const name of [...numeric,'unit','purchased','frozen'])delete data[name];
 if(editing)Object.assign(data,{id:editing.id,revision:editing.revision});
 await api('/inventory',data);stock.reset();await load();message('Stock validé.');
});
async function load(){
 const data=await api('/inventory-data');options($('ingredients'),[['','Choisir'],...data.ingredients.map(x=>[x.id,x.name])]);
 const list=$('stocks');list.replaceChildren();for(const row of data.stock){
  const div=el('div');div.className='record';
  div.append(el('strong',row.name),el('p',row.mode==='pantry'?stock.elements.level.querySelector('option[value="'+row.level+'"]').textContent:
   [row.quantity===null?'Quantité inconnue':row.quantity+' '+row.unit,row.pieces===null?null:row.pieces+' pièces'].filter(Boolean).join(' · ')),
   el('small','Validé le '+row.validated.slice(0,10)+(row.review_due?' · Révision proposée':'')));
  div.append(button('Modifier',()=>{editing=row;for(const name of ['ingredient_id','mode','level','quantity','unit','pieces','piece_weight_g','purchased','frozen']){
   stock.elements[name].value=row[name]??''}stock.scrollIntoView()}),
   button('Retirer',guard(async()=>{if(confirm('Retirer cette entrée du stock ?')){await api('/inventory',{...row,remove:true});await load()}})));
  list.append(div)
 }
}
void guard(load)();
"""),
    "shopping": ("Épicerie", """
<section><form id="period"><label>Début <input id="start" type="date" required></label>
<label>Horizon <select id="days"><option>3</option><option>5</option><option selected>7</option><option>14</option></select></label>
<button>Calculer les besoins</button></form></section>
<section><h2>Liste consolidée</h2><div class="line"><button id="json">Exporter JSON</button><button id="txt">Exporter texte</button></div>
<form id="manual"><label>Produit <input name="name" required></label><label>Quantité <input name="override_quantity" type="number" min="0" step="any"></label>
<label>Unité <input name="display_unit"></label><label>Commerce <input name="store"></label><button>Ajouter</button></form>
<div id="list"></div><div id="missing"></div></section>
""", """
let report=null;
const availability={available:'Disponible',partial:'Partiellement disponible',missing:'Manquant',unknown:'Inconnu',manual:'Ajout manuel'};
$('start').value=iso(new Date());
function context(){return {start:$('start').value,days:Number($('days').value)}}
function formatted(lo,hi,unit){if(lo==null)return 'Quantité inconnue';const n=x=>new Intl.NumberFormat('fr-CA',{maximumFractionDigits:3}).format(x);return n(lo)+(hi!=null&&hi!==lo?'–'+n(hi):'')+' '+(unit||'')}
function line(row){return (row.purchased?'✓ ':'□ ')+row.name+' — '+formatted(row.override_quantity??row.net_min,row.override_quantity??row.net_max,row.display_unit||row.unit)}
async function load(){
 report=await api('/supply?'+new URLSearchParams(context()));const list=$('list');list.replaceChildren();let group='';
 for(const row of report.shopping){
  const label=(row.store||'Commerce à confirmer')+' · '+row.category;if(label!==group){list.append(el('h3',label));group=label}
  const details=el('details'),title=el('summary',line(row));details.append(title);
  details.append(el('p',availability[row.status]+(row.unknown?' · '+row.unknown+' quantité(s) inconnue(s)':'')+(row.approximate?' · Quantités à vérifier':'')));
  const form=el('form'),qty=field(form,'Quantité à acheter','number',row.override_quantity);qty.min=0;qty.step='any';
  const unit=field(form,'Unité','text',row.display_unit||row.unit),store=field(form,'Commerce','text',row.store);
  const validated=field(form,'Vérifié','checkbox'),purchased=field(form,'Acheté','checkbox');validated.checked=!!row.validated;purchased.checked=!!row.purchased;
  const save=el('button','Enregistrer');form.append(save);details.append(form);
  form.onsubmit=guard(async()=>{await api('/shopping-item',{...context(),key:row.key,revision:row.revision,name:row.name,
   override_quantity:qty.value===''?null:Number(qty.value),display_unit:unit.value,store:store.value,category:row.category,
   validated:validated.checked,purchased:purchased.checked});await load()});
  if(row.sources){details.append(el('p','Besoin brut : '+formatted(row.known_min,row.known_max,row.unit)));
   for(const item of row.sources)details.append(el('small',item.day+' · '+item.recipe.title+' · '+formatted(item.min,item.max,row.unit)))}
  list.append(details)
 }
 const missing=$('missing');missing.replaceChildren();
 for(const row of report.missing_recipes)missing.append(el('p',row.day+' · '+row.recipe.title+' — '+(row.subrecipe?'Sous-recette à vérifier : '+row.subrecipe:'Ingrédients indisponibles')));
 message('Liste actualisée.');
}
$('period').onsubmit=guard(load);
$('manual').onsubmit=guard(async e=>{
 const data=Object.fromEntries(new FormData(e.target));data.override_quantity=data.override_quantity===''?null:Number(data.override_quantity);
 await api('/shopping-item',{...context(),...data});e.target.reset();await load()
});
$('json').onclick=()=>{if(report)saveFile('epicerie.json',JSON.stringify(report,null,2),'application/json')};
$('txt').onclick=()=>{if(report)saveFile('epicerie.txt',report.shopping.map(r=>(r.store||'À confirmer')+' · '+r.category+' · '+line(r)).join(String.fromCharCode(10)),'text/plain;charset=utf-8')};
void guard(load)();
"""),
    "cooklang": ("Mes recettes Cooklang", """
<section id="inbox" hidden><h2>Importer des fichiers .cook</h2><form id="upload">
<label>Fichiers<input id="files" type="file" accept=".cook" multiple required></label>
<label>Provenance<select id="source"><option value="book">Livre</option><option value="photo">Photo transcrite</option><option value="website">Site Web</option><option value="personal">Personnelle</option><option value="chat">Conversation</option><option value="adapted">Adaptation</option><option value="other">Autre</option></select></label>
<label>Note<input id="note" maxlength="1000"></label><label>Nouvelle version de<select id="existing"></select></label><button>Importer</button></form></section>
<section><h2>Recettes et versions</h2><div id="versions"></div></section>
<dialog id="recipe"><div id="preview"></div><button id="close">Fermer</button></dialog>
""", """
$('inbox').hidden=!admin;let versions=[];
$('close').onclick=()=>$('recipe').close();
async function load(){
 versions=await api('/cook-documents');const target=$('versions');target.replaceChildren();
 const ids=new Map(versions.map(x=>[x.id,x]));options($('existing'),[['','Nouveau document'],...Array.from(ids.values()).map(x=>[x.id,x.filename])]);
 for(const row of versions){const div=el('div');div.className='record';div.append(button(row.filename+' · V'+row.version,guard(()=>view(row))),
 el('small',row.approved_version===row.version?'Approuvée':'À réviser ou version archivée'));target.append(div)}
}
$('upload').onsubmit=guard(async e=>{
 const files=[...$('files').files];if(files.length>12||files.some(file=>file.size>65536))throw Error('Maximum de 12 fichiers de 64 Kio');
 const prior=versions.find(x=>x.id===$('existing').value);if(prior&&files.length!==1)throw Error('Choisir un fichier pour la nouvelle version');
 const documents=[];for(const file of files){const reader=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true});
  documents.push({filename:file.name,content:reader.decode(await file.arrayBuffer()),source:$('source').value,note:$('note').value,
   ...(prior?{id:prior.id,revision:prior.revision}:{})})}
 const result=await api('/cook-import',{documents});e.target.reset();await load();message(result.map(x=>x.duplicate?'Doublon détecté':'Version '+x.version+' importée').join(' · '));
});
const names={ingredient:'ingredients',cookware:'cookware',timer:'timers',inline_quantity:'inline_quantities'};
async function view(row){
 const r=await api('/cook-document?'+new URLSearchParams({id:row.id,version:row.version}));const box=$('preview');
 box.replaceChildren(el('h2',r.filename),el('p','Provenance : '+r.provenance.source+(r.provenance.note?' · '+r.provenance.note:'')));
 if(r.warnings)box.append(el('p',r.warnings));
 const items=el('ul');for(const item of r.parsed.ingredients){const quantity=item.quantity?.value;
  const label=quantity?.type==='number'?quantity.value.value:quantity?.type==='range'?quantity.value.start.value+'–'+quantity.value.end.value:quantity?.value||'';
  items.append(el('li',[item.name,label,item.quantity?.unit,item.reference?'Sous-recette':(r.matches[item.name]?'Référentiel : '+r.matches[item.name]:'Correspondance à vérifier')].filter(Boolean).join(' · ')))}
 box.append(items);const steps=el('ol');for(const section of r.parsed.sections){
  if(section.name)box.append(el('h3',section.name));
  for(const step of section.content)if(step.type==='step')steps.append(el('li',step.value.items.map(item=>
   item.type==='text'?item.value:(r.parsed[names[item.type]]?.[item.index]?.name||'['+item.type+']')).join('')))
 }box.append(steps);
 const original=el('details');original.append(el('summary','Document original'),el('pre',r.content));box.append(original,
 button('Exporter .cook',()=>saveFile(r.filename,r.content,'text/plain;charset=utf-8')));
 if(admin){
  const form=el('form'),category=el('select'),mode=el('select');
  category.setAttribute('aria-label','Catégorie');mode.setAttribute('aria-label','Mode d’exécution');
  options(category,[['unclassified','À classer'],['main','Plat principal'],['side','Accompagnement'],['sauce','Sauce'],['dessert','Dessert'],['base','Base'],['drink','Boisson'],['technical','Technique']]);
  options(mode,[['external','Externe'],['hybrid','Hybride'],['cookidoo_adapted','Cookidoo adapté'],['cookidoo_native','Cookidoo natif']]);
  const link=field(form,'ID de création Cookidoo associé (facultatif)'),review=field(form,'J’ai vérifié les incertitudes','checkbox');
  const approval=el('button','Approuver et rendre disponible');form.append(category,mode,approval);box.append(form);
  form.onsubmit=guard(async()=>{await api('/cook-approval',{id:row.id,version:row.version,revision:row.revision,category:category.value,mode:mode.value,
   created_recipe:link.value,reviewed:review.checked});$('recipe').close();await load();message('Recette approuvée.')})
 }
 $('recipe').showModal()
}
void guard(load)();
"""),
}


def render(name,nav,token,admin):
    import json
    title,body,script=VIEWS[name]
    js=(COMMON+script).replace("TOKEN_PLACEHOLDER",json.dumps(token)).replace("ADMIN_PLACEHOLDER",json.dumps(admin))
    return f"""<!doctype html><html lang="fr-CA"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>{STYLE}
<h1>{title}</h1>{nav}<p id="status" role="status"></p><main>{body}</main><script>{js}</script></html>"""
