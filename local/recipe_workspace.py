"""Recipe library, Cookidoo catalogue and collections in one visual workspace."""

CONTENT = """
<h1>Recettes</h1>
<nav class="ui-tabbar" aria-label="Bibliothèque">
<button type="button" data-library="search" aria-pressed="true">Explorer</button>
<button type="button" data-library="collections">Mes collections</button>
<button type="button" data-library="managed">Collections suivies</button>
<button type="button" data-library="created">Recettes créées</button>
<button type="button" data-library="favorites">Favoris</button>
<a href="/cooklang">Recettes personnelles</a>
</nav>
<form id="library-search" class="ui-panel">
<label>Rechercher une recette <input id="library-query" type="search" maxlength="120" placeholder="Ex. poulet, saumon, lentilles"></label>
<label>Source <select id="library-source"><option value="local">Bibliothèque locale</option>
<option value="catalogue">Catalogue Cookidoo</option></select></label>
<button>Rechercher</button></form>
<p id="library-status" class="ui-status" role="status"></p><div id="library-results"></div>
<dialog id="library-plan" aria-labelledby="library-plan-title"><h2 id="library-plan-title">Ajouter au souper</h2>
<form id="library-plan-form"><label>Date <input id="library-date" type="date" required></label>
<button>Ajouter au souper</button><button class="secondary" type="button" id="library-plan-close">Annuler</button></form>
<p id="library-plan-status" role="status"></p></dialog>
"""
SCRIPT = r"""
(() => {
 const {elem:el,card,request,connection}=BridgeUI;
 const $=id=>document.getElementById(id);
 const status=$('library-status'),root=$('library-results');
 const allowedTabs=['search','collections','managed','created','favorites'];
 let generation=0, active='search', available=false, target;
 const iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
 function plan(item){
  target=item;$('library-plan-title').textContent='Ajouter '+item.title+' au souper';
  $('library-date').value=iso(new Date());$('library-date').min=iso(new Date());
  $('library-plan-status').textContent='';$('library-plan').showModal()
 }
 function cards(rows,kind='official'){
  const grid=el('div',null,'ui-recipe-grid library');
  for(const entry of rows){
   const recipe={...entry,kind:entry.kind||kind,title:entry.title||entry.name||entry.id};
   grid.append(card(recipe,{action:{label:'Ajouter au souper',run:plan}}));
  }
  return grid;
 }
 async function load(){
  const pass=++generation;status.textContent='Chargement des recettes…';
  $('library-search').hidden=active!=='search';
  root.replaceChildren();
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
    const action=active==='favorites'?'discover':active;
    const value=await request('/api/'+action,active==='favorites'?{source:'bookmarks'}:{});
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
   status.textContent='';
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
 $('library-plan-close').onclick=()=>$('library-plan').close();
 $('library-plan-form').onsubmit=async e=>{
  e.preventDefault();const control=e.currentTarget.querySelector('button');control.disabled=true;
  try{
   const date=$('library-date').value,query=new URLSearchParams({start:date,end:date});
   const [day]=(await request('/calendar-local?'+query)).days;
   const item={kind:target.kind,id:target.id,title:target.title};
   if(day.components.some(x=>x.kind===item.kind&&x.id===item.id))throw Error('Cette recette est déjà dans le souper.');
   await request('/calendar-edit',{day:date,etag:day.etag,components:[...day.components,item],locked:false});
   $('library-plan').close();status.textContent='Recette ajoutée au souper.';
  }catch(error){$('library-plan-status').textContent=error.message}finally{control.disabled=false}
 };
 const tab=new URLSearchParams(location.search).get('onglet');
 void connection().then(value=>{
  available=value;$('library-source').querySelector('[value=catalogue]').disabled=!available;
  select(allowedTabs.includes(tab)?tab:'search');
 });
})();
"""
