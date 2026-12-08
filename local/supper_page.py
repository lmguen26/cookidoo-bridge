"""Supper section of the existing unified dashboard."""

PANEL = """
<section id="supper"><h2>Scénarios</h2>
<form id="plan" class="line" aria-label="Scénarios de souper">
<button type="button" id="supper-prev" class="secondary">Semaine précédente</button>
<label>Dimanche <input id="plan-start" type="date" required></label>
<button type="button" id="supper-next" class="secondary">Semaine suivante</button>
<label>Stratégie <select id="supper-mode"><option value="continuity">Continuité</option>
<option value="balance">Équilibre</option><option value="discovery">Découverte</option></select></label>
<button type="submit">Afficher</button>
<button id="supper-more" type="button" class="secondary">Régénérer les propositions</button>
<button id="supper-discover" type="button" class="secondary" hidden>Explorer les recommandations Cookidoo</button>
<button id="supper-confirm" type="button">Confirmer la semaine</button>
</form>
<p id="plan-status" role="status"></p><div id="scenarios"></div>
<dialog id="supper-details"><div id="supper-detail-content"></div>
<button type="button" id="supper-close">Fermer la fiche</button></dialog>
<dialog id="supper-editor"><h3>Modifier le souper</h3><div id="supper-edit-list"></div>
<form id="supper-search" class="line"><label>Rechercher une recette <input id="supper-query" maxlength="120"></label>
<button>Rechercher</button><button type="button" class="secondary" id="supper-remote">Chercher dans Cookidoo</button></form>
<div id="supper-search-results"></div><p id="supper-edit-status" role="status"></p>
<button type="button" id="supper-edit-save">Enregistrer le souper</button>
<button type="button" id="supper-edit-close" class="secondary">Annuler</button></dialog>
</section>
<style>
#supper .supper-options{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.75rem}
#supper .supper-option,#supper .supper-picked{padding:.85rem;border:1px solid #cadbd2;border-radius:.7rem;min-width:0}
#supper .supper-picked{background:#eaf2ee;margin-bottom:.75rem}
#supper .supper-recipe{display:grid;grid-template-columns:5rem minmax(0,1fr);gap:.6rem;margin:.6rem 0;overflow-wrap:anywhere}
#supper .supper-photo{width:5rem;height:4.5rem;object-fit:cover;border-radius:.45rem;background:#eef2ef}
#supper .supper-card-data{grid-column:2}
#supper .supper-recipe h4,#supper .supper-recipe p{margin:.2rem 0}
#supper dialog{max-width:min(650px,95vw);width:100%;max-height:85vh;border:1px solid #bacbc2;border-radius:.8rem;overflow:auto}
#supper dialog::backdrop{background:#18292180}
#supper-detail-content img{width:min(100%,20rem);max-height:16rem;object-fit:contain}
#supper button:disabled{opacity:.55}
@media(max-width:650px){#supper .supper-options{grid-template-columns:1fr}}
</style>
"""

SCRIPT = r"""
(() => {
 const ui={data:null,rotation:0,load:0,cards:new Map(),pending:new Map(),queue:Promise.resolve(),
           facts:new Map(),connected:false,editing:null,components:[],target:null};
 const key=r=>r.kind+':'+r.id;
 const section=$('scenarios'),status=$('plan-status'),start=$('plan-start');
 const step=(day,n)=>{const d=new Date(day+'T12:00:00');d.setDate(d.getDate()+n);return dayString(d)};
 function dayString(d){return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')}
 function sunday(day){const d=new Date(day+'T12:00:00');return step(day,-d.getDay())}
 function button(text,fn){const b=el('button',text,'secondary');b.type='button';b.onclick=fn;return b}
 function run(fn){return async event=>{const b=event?.currentTarget;if(b)b.disabled=true;try{await fn()}
  catch(error){status.textContent=error.message}finally{if(b?.isConnected)b.disabled=false}}}
 async function request(path,payload){
  const opts={headers:{'X-Local-Token':token}};
  if(payload!==undefined){opts.method='POST';opts.headers['Content-Type']='application/json';opts.body=JSON.stringify(payload)}
  const r=await fetch(path,opts);if(r.status===401)location.reload();const result=await r.json();
  if(!r.ok)throw Error(result.error||'Requête refusée');return result;
 }
 function metadata(card){
  const fields=[];
  if(card.active_minutes!=null)fields.push(card.active_minutes+' min actives');
  if(card.minutes!=null)fields.push(card.minutes+' min au total');
  if(card.portions!=null)fields.push(card.portions+' portions');
  if(card.kcal_per_portion!=null)fields.push(card.kcal_per_portion+' kcal/portion');
  if(card.equipment?.length)fields.push(card.equipment.join(', '));
  return fields;
 }
 function photo(card,cls){
  if(!card.image)return null;
  const image=el('img',undefined,cls);image.loading='lazy';image.decoding='async';image.referrerPolicy='no-referrer';
  image.src=card.image;image.alt='';image.onerror=()=>image.remove();return image;
 }
 function original(card){
  if(!card.url)return null;
  const a=el('a','Ouvrir dans Cookidoo');a.href=card.url;a.target='_blank';a.rel='noopener noreferrer';return a;
 }
 function cardInfo(card,details){
  const box=el('div',undefined,'supper-card-data');box.append(el('h4',card.title));
  for(const info of metadata(card))box.append(el('small',info));
  const known=card.assignments??0;box.append(el('small',(known?'Familière · '+known+' affectation(s)':'Nouvelle')
   +(card.last_planned?' · dernière le '+card.last_planned:'')));
  const actions=el('div',undefined,'line');if(details)actions.append(button('Détails',run(()=>detail(card))));
  const a=original(card);if(a)actions.append(a);box.append(actions);return box;
 }
 function hydrate(target,card){target.replaceChildren();const image=photo(card,'supper-photo');if(image)target.append(image);
  target.append(cardInfo(card,true))}
 async function getCard(ref,notify){
  const id=key(ref),existing=ui.cards.get(id);
  if(existing){notify(existing);return existing}
  if(ui.pending.has(id)){const result=await ui.pending.get(id);notify(result);return result}
  const params=new URLSearchParams({kind:ref.kind,id:ref.id});
  const fetchCard=(async()=>{
   let result=await request('/supper-recipe?'+params);
   ui.cards.set(id,result);notify(result);
   if(ui.connected&&result.can_refresh){
    ui.queue=ui.queue.catch(()=>{}).then(async()=>{
     result=await request('/supper-enrich',{kind:ref.kind,id:ref.id});
     ui.cards.set(id,result);notify(result);
    });
    await ui.queue;
   }
   return result;
  })();
  ui.pending.set(id,fetchCard);
  try{return await fetchCard}finally{ui.pending.delete(id)}
 }
 function nutritionPanel(nutrition){
  const panel=el('details');panel.append(el('summary','Données nutritionnelles de la source'));
  if(Array.isArray(nutrition.groups)){
   for(const group of nutrition.groups){
    if(!group||!Array.isArray(group.recipe_nutritions))continue;
    if(group.name)panel.append(el('h4',group.name));
    for(const amount of group.recipe_nutritions){
     if(!amount||!Array.isArray(amount.nutritions))continue;
     if(amount.quantity!=null||amount.unit_notation)
      panel.append(el('p',[amount.quantity,amount.unit_notation].filter(x=>x!=null).join(' ')));
     const list=el('ul');for(const value of amount.nutritions)
      if(value&&value.number!=null)list.append(el('li',[value.type,value.number,value.unittype].filter(x=>x!=null).join(' ')));
     panel.append(list);
    }
   }
  }
  if(panel.children.length===1)panel.append(el('pre',JSON.stringify(nutrition.groups??nutrition,null,2)));
  return panel;
 }
 async function detail(ref){
  const dialog=$('supper-details'),body=$('supper-detail-content');dialog.showModal();
  const show=card=>{
   if(!dialog.open||body.dataset.recipe!==key(ref))return;
   body.replaceChildren();const image=photo(card);if(image)body.append(image);body.append(cardInfo(card,false));
   body.append(el('h4','Ingrédients'));const list=el('ul');
   for(const ingredient of card.ingredients||[]){
    const quantity=ingredient.quantity==null?'':String(ingredient.quantity)+(ingredient.quantity_max==null?'':'–'+ingredient.quantity_max)+' '+(ingredient.unit||'');
    list.append(el('li',[ingredient.name,quantity||ingredient.original_description||'Quantité inconnue'].join(' · ')));
   }
   body.append(list);if(!list.children.length)body.append(el('p','Ingrédients indisponibles.'));
   if(card.nutrition)body.append(nutritionPanel(card.nutrition));
   if(card.associations?.length)body.append(el('p','Associations historiques : '+card.associations.map(x=>x.title+' ('+x.occurrences+')').join(' · ')));
  };
  body.dataset.recipe=key(ref);show(ui.cards.get(key(ref))||ref);
  try{show(await getCard(ref,show))}catch(error){body.append(el('p','Détails indisponibles.'))}
 }
 $('supper-close').onclick=()=>$('supper-details').close();
 const observer=new IntersectionObserver(entries=>{
  for(const entry of entries)if(entry.isIntersecting){
   const node=entry.target;observer.unobserve(node);
   void getCard(node.recipe,card=>{
    for(const target of section.querySelectorAll('.supper-recipe'))
     if(key(target.recipe)===key(card))hydrate(target,card);
   }).catch(()=>{});
  }
 },{rootMargin:'180px'});
 function recipe(ref){
  const node=el('div',undefined,'supper-recipe');node.recipe=ref;
  hydrate(node,ui.cards.get(key(ref))||{...ref,...ui.facts.get(key(ref))});
  observer.observe(node);return node;
 }
 const isoToday=dayString(new Date());
 function editable(row){return row.day>=isoToday&&row.day<=step(isoToday,90)}
 function render(){
  observer.disconnect();section.replaceChildren();
  const mode=$('supper-mode').value;
  ui.data.days.forEach((row,i)=>{
   const day=el('section',undefined,'supper-day');day.dataset.supperDay=row.day;
   day.append(el('h3',new Intl.DateTimeFormat('fr-CA',{weekday:'long',day:'numeric',month:'long'}).format(new Date(row.day+'T12:00:00'))));
   if(row.components.length||row.locked){
    const picked=el('div',undefined,'supper-picked');picked.append(el('h4',row.locked?'Souper verrouillé':'Souper choisi'));
    for(const item of row.components)picked.append(recipe(item));
    if(editable(row)){
     const tools=el('div',undefined,'line');
     tools.append(button(row.locked?'Déverrouiller':'Verrouiller',run(()=>save(row,row.components,!row.locked))));
     if(!row.locked)tools.append(button('Modifier les préparations',()=>edit(row)),button('Déplacer',run(()=>move(row))));
     picked.append(tools);
    }
    day.append(picked);
   }
   if(!row.locked){
    const options=el('div',undefined,'supper-options');
    ui.data.strategies[mode][i].options.forEach((option,index)=>{
     const label=index===0?'A':'B', card=el('article',undefined,'supper-option');
     card.append(el('h4','Proposition '+label));for(const item of option.components)card.append(recipe(item));
     const timing=metadata(option.totals);
     if(timing.length)card.append(el('small','Repas · '+timing.join(' · ')));
     for(const warning of option.warnings)card.append(el('small',warnings[warning]||warning));
     if(editable(row))card.append(button('Choisir '+label,run(()=>save(row,option.components,false))));
     options.append(card);
    });
    if(!options.children.length)options.append(el('p','Aucune autre proposition disponible.'));
    day.append(options);
    if(editable(row)&&!row.components.length)day.append(button('Composer un souper',()=>edit(row)));
   }
   section.append(day);
  });
 }
 async function loadWeek(){
  const sequence=++ui.load;start.value=sunday(start.value||isoToday);
  status.textContent='Calcul des soupers…';
  const data=await request('/supper-week?'+new URLSearchParams({start:start.value,rotation:ui.rotation}));
  if(sequence!==ui.load)return;
  ui.data=data;ui.facts=new Map(data.recipes.map(x=>[key(x),x]));render();
  status.textContent=data.confirmed?'Semaine confirmée.':'Choisissez un souper pour chaque journée voulue.';
 }
 async function save(row,components,locked){
  await request('/calendar-edit',{day:row.day,etag:row.etag,components,locked});
  await loadWeek();
 }
 async function move(row){
  const destination=window.prompt('Déplacer vers quelle date (AAAA-MM-JJ) ?',step(row.day,1));
  if(!destination)return;
  const target=(await request('/calendar-local?'+new URLSearchParams({start:destination,end:destination}))).days[0];
  await request('/supper-move',{day:row.day,etag:row.etag,destination,destination_etag:target.etag});await loadWeek();
 }
 function edit(row){
  ui.editing=row;ui.components=[...row.components];ui.target=null;$('supper-query').value='';
  $('supper-edit-status').textContent='';$('supper-search-results').replaceChildren();renderEditor();
  $('supper-editor').showModal();
 }
 function renderEditor(){
  const list=$('supper-edit-list');list.replaceChildren();
  ui.components.forEach((item,i)=>{
   const p=el('p');p.append(el('strong',item.title+' '));
   p.append(button(i===0?'Remplacer le plat principal':i===1?'Remplacer l’accompagnement':'Remplacer',()=>{
    ui.target=i;$('supper-query').focus();void search(false).catch(error=>$('supper-edit-status').textContent=error.message);
   }),button('Retirer',()=>{ui.components.splice(i,1);ui.target=null;renderEditor();$('supper-search-results').replaceChildren()}));
   list.append(p);
  });
  list.append(button('Ajouter une préparation',()=>{ui.target=null;$('supper-query').focus();void search(false).catch(error=>$('supper-edit-status').textContent=error.message)}));
 }
 async function search(remote){
  const q=$('supper-query').value;
  const rows=remote?(await request('/api/search',{q})).recipes.map(r=>({kind:'official',id:r.id,title:r.name})):
   await request('/calendar-candidates?'+new URLSearchParams({q}));
  const results=$('supper-search-results');results.replaceChildren();
  if(!rows.length)results.append(el('p','Aucun résultat.'));
  for(const item of rows)results.append(button(item.title,()=>{
   if(ui.components.some((component,i)=>i!==ui.target&&key(component)===key(item))){
    $('supper-edit-status').textContent='Préparation déjà présente.';return;
   }
   if(ui.target===null)ui.components.push(item);else ui.components[ui.target]=item;
   ui.target=null;results.replaceChildren();renderEditor();
  }));
 }
 $('supper-search').onsubmit=e=>{e.preventDefault();void search(false).catch(error=>$('supper-edit-status').textContent=error.message)};
 $('supper-remote').onclick=()=>void search(true).catch(error=>$('supper-edit-status').textContent=error.message);
 $('supper-edit-close').onclick=()=>$('supper-editor').close();
 $('supper-edit-save').onclick=async e=>{const button=e.currentTarget;button.disabled=true;
  try{await save(ui.editing,ui.components,false);$('supper-editor').close()}
  catch(error){$('supper-edit-status').textContent=error.message}finally{button.disabled=false}
 };
 $('plan').onsubmit=e=>{e.preventDefault();void run(loadWeek)()};
 $('supper-mode').onchange=()=>{if(ui.data)render()};
 for(const [id,offset] of [['supper-prev',-7],['supper-next',7]])$(id).onclick=run(async()=>{start.value=step(start.value,offset);ui.rotation=0;await loadWeek()});
 $('supper-more').onclick=run(async()=>{ui.rotation=(ui.rotation+1)%101;await loadWeek()});
 $('supper-confirm').onclick=run(async()=>{
  if(!ui.data)return;
  await request('/supper-confirm',{start:ui.data.start,revisions:ui.data.days.map(row=>row.etag)});await loadWeek();
 });
 $('supper-discover').onclick=run(async()=>{
  const result=await request('/api/discover',{});
  if(!result.recipes?.length){status.textContent='Aucune recommandation Cookidoo disponible.';return}
  await loadWeek();
 });
 start.value=sunday(isoToday);
 void request('/connection').then(result=>{ui.connected=result.connected;$('supper-discover').hidden=!ui.connected;
  $('supper-remote').hidden=!ui.connected;}).catch(()=>{}).finally(()=>run(loadWeek)());
})();
"""
