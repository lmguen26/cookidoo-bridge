"""Recipe library, Cookidoo catalogue and collections in one visual workspace."""

CONTENT = """
<h1>Recettes</h1>
<nav class="ui-tabbar" aria-label="Bibliothèque">
<button type="button" data-library="search" aria-pressed="true">Explorer</button>
<button type="button" data-library="collections">Mes collections</button>
<button type="button" data-library="managed">Collections suivies</button>
<button type="button" data-library="created">Recettes créées</button>
<button type="button" data-library="favorites">Favoris</button>
<button type="button" data-library="suggestions">Suggestions</button>
<a href="/cooklang">Recettes personnelles</a>
</nav>
<form id="library-search" class="ui-panel">
<label>Rechercher une recette <input id="library-query" type="search" maxlength="120" placeholder="Ex. poulet, saumon, lentilles"></label>
<label>Source <select id="library-source"><option value="local">Bibliothèque locale</option>
<option value="catalogue">Catalogue Cookidoo</option></select></label>
<button>Rechercher</button></form>
<div id="library-filters" class="ui-panel">
<label>Filtrer les résultats <input id="library-filter" type="search" maxlength="120"></label>
<label>Durée maximale <select id="library-duration"><option value="">Toutes les durées</option><option value="30">30 min</option><option value="45">45 min</option><option value="60">60 min</option></select></label>
<label>Tri <select id="library-sort"><option value="original">Ordre d'origine</option><option value="name">Titre A–Z</option><option value="time">Durée croissante</option></select></label>
<button type="button" class="secondary" id="library-reset">Réinitialiser les filtres</button></div>
<p id="library-filter-count" class="ui-status"></p>
<p id="library-status" class="ui-status" role="status"></p><div id="library-results"></div>
<p><a href="/explorer?historique=1">Outils historiques : sélection, export JSON et récupération des brouillons</a></p>
"""
SCRIPT = r"""
(() => {
 const {elem:el,card,request,connection,plan}=BridgeUI;
 const $=id=>document.getElementById(id);
 const status=$('library-status'),root=$('library-results');
 const allowedTabs=['search','collections','managed','created','favorites','suggestions'];
 let generation=0, active='search', available=false;
 const enriched=new Map();
 const key=r=>r.kind+':'+r.id;
 const norm=v=>String(v||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
 function knownMinutes(r){return typeof r.minutes==='number'&&Number.isFinite(r.minutes)?r.minutes:
   typeof r.total_time==='number'&&Number.isFinite(r.total_time)?r.total_time/60:null}
 function applyFilters(){
  const q=norm($('library-filter').value),limit=Number($('library-duration').value),sort=$('library-sort').value;
  let count=0,total=0;
  for(const grid of root.querySelectorAll('.ui-recipe-grid')){
   const nodes=[...grid.children].filter(n=>n.bridgeCard);
   const info=n=>({...n.bridgeCard.recipe,...enriched.get(key(n.bridgeCard.recipe))});
   for(const node of nodes){
    const r=info(node),minutes=knownMinutes(r);
    node.hidden=!(norm(r.title||r.name).includes(q)&&(!limit||(minutes!==null&&minutes<=limit)));
    total++;if(!node.hidden)count++;
   }
   nodes.sort((a,b)=>{
    const x=info(a),y=info(b);
    if(sort==='name')return String(x.title||x.name).localeCompare(String(y.title||y.name),'fr')||Number(a.dataset.originalOrder)-Number(b.dataset.originalOrder);
    if(sort==='time')return (knownMinutes(x)??Infinity)-(knownMinutes(y)??Infinity)||Number(a.dataset.originalOrder)-Number(b.dataset.originalOrder);
    return Number(a.dataset.originalOrder)-Number(b.dataset.originalOrder);
   });
   if(nodes.some((node,i)=>grid.children[i]!==node))grid.append(...nodes);
  }
  $('library-filter-count').textContent=total?count+' / '+total+' recettes affichées'+(limit?' · durées inconnues exclues':''):'';
 }
 function cards(rows,kind='official'){
  const grid=el('div',null,'ui-recipe-grid library');
  for(const entry of rows){
   const recipe={...entry,kind:entry.kind||kind,title:entry.title||entry.name||entry.id};
   const node=card(recipe,{action:{label:'Ajouter au souper',run:plan}});
   node.dataset.originalOrder=String(grid.children.length);grid.append(node);
  }
  return grid;
 }
 async function load(){
  const pass=++generation;status.textContent='Chargement des recettes…';
  $('library-search').hidden=active!=='search';
  root.replaceChildren();$('library-filter-count').textContent='';
  try{
   const text=$('library-query').value.trim();
   if(active==='search'){
    const remote=available&&$('library-source').value==='catalogue';
    if(remote&&!text){status.textContent='Saisissez un mot pour rechercher dans Cookidoo.';return}
    const rows=remote?(await request('/api/search',{q:text})).recipes:
     await request('/calendar-candidates?'+new URLSearchParams({q:text}));
    if(pass!==generation)return;
    root.append(rows.length?cards(rows):el('p','Aucune recette trouvée. Essayez un autre mot.','ui-empty'));
   }else{
    if(!available){
     const box=el('div',null,'ui-empty'),a=el('a','Vérifier ma connexion');
     a.href='/plus#connexion';box.append(el('p','Connectez Cookidoo pour consulter cette bibliothèque.'),a);root.append(box);
     status.textContent='';return;
    }
    const source=({favorites:'bookmarks',suggestions:'recommendations'})[active];
    const value=await request('/api/'+(source?'discover':active),source?{source}:{});
    if(pass!==generation)return;
    if(active==='collections'||active==='managed'){
     for(const collection of value.items||[]){
      const panel=el('details',null,'ui-panel');panel.append(el('summary',collection.name||'Collection'),cards(collection.recipes||[]));root.append(panel);
     }
    }else{
     const rows=value.items||value.recipes||[];
     if(rows.length)root.append(cards(rows,active==='created'?'created':'official'));
    }
    if(!root.children.length)root.append(el('p','Aucune recette disponible ici.','ui-empty'));
   }
   status.textContent='';applyFilters();
  }catch(error){if(pass===generation)status.textContent=error.message}
 }
 function select(tab){
  active=tab;
  for(const button of document.querySelectorAll('[data-library]'))button.setAttribute('aria-pressed',String(button.dataset.library===tab));
  const url=new URL(location.href);url.searchParams.set('onglet',tab);history.replaceState(null,'',url);
  void load();
 }
 for(const button of document.querySelectorAll('[data-library]'))button.onclick=()=>select(button.dataset.library);
 $('library-search').onsubmit=e=>{e.preventDefault();void load()};
 $('library-filter').addEventListener('input',applyFilters);
 for(const id of ['library-duration','library-sort'])$(id).addEventListener('change',applyFilters);
 $('library-reset').onclick=()=>{$('library-filter').value='';$('library-duration').value='';$('library-sort').value='original';applyFilters()};
 document.addEventListener('bridge:recipe',event=>{enriched.set(key(event.detail),event.detail);if($('library-duration').value||$('library-sort').value!=='original')applyFilters()});
 const tab=new URLSearchParams(location.search).get('onglet');
 void connection().then(value=>{
  available=value;$('library-source').querySelector('[value=catalogue]').disabled=!available;
  select(allowedTabs.includes(tab)?tab:'search');
 });
})();
"""
