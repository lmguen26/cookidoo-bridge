"""Daily supper decisions in the weekly workspace."""

PANEL = """
<section class="ui-hero" aria-labelledby="week-title">
<div><h1 id="week-title">Ma semaine</h1><p id="week-range"></p>
<div class="ui-week-summary" id="week-summary" aria-live="polite"></div>
<p id="supper-connection-state" role="status">Vérification de la connexion Cookidoo…</p></div>
<div class="ui-actions"><button type="button" id="supper-prev" class="secondary" aria-label="Semaine précédente">Précédente</button>
<button type="button" id="supper-today" class="secondary">Cette semaine</button>
<button type="button" id="supper-next" class="secondary" aria-label="Semaine suivante">Suivante</button></div>
</section>
<details id="supper-connection-panel" class="ui-panel" hidden><summary>Connecter Cookidoo</summary>
<form id="supper-connect"><label>Courriel <input name="email" type="email" autocomplete="username" required></label>
<label>Mot de passe <input name="password" type="password" autocomplete="current-password" required></label>
<button>Connecter</button></form><p id="supper-connect-status" role="status"></p></details>
<div class="ui-workbench">
<section class="ui-panel ui-plan-controls">
<form id="plan" aria-label="Préférences de souper">
<label>Stratégie <select id="supper-mode"><option value="continuity">Continuité</option>
<option value="balance">Équilibre</option><option value="discovery">Découverte</option></select></label>
<label>Cuisine <select id="supper-theme"><option value="varie">Cuisines variées</option><option value="libre">Sans préférence</option><option value="italien">Italienne</option><option value="francais">Française</option><option value="mexicain">Mexicaine</option><option value="quebecois">Québécoise</option><option value="thai">Thaïlandaise</option><option value="indien">Indienne</option><option value="japonais">Japonaise</option><option value="mediterraneen">Méditerranéenne</option><option value="chinois">Chinoise</option><option value="libanais">Libanaise</option><option value="grec">Grecque</option></select></label>
<label>Semaine du <input id="plan-start" type="date" required></label>
<button id="supper-generate" type="submit">Générer les scénarios</button>
<button id="supper-more" type="button" class="secondary" aria-label="Régénérer les propositions">Régénérer</button><button id="supper-publish" type="button" disabled>Publier ma sélection dans Cookidoo</button><a class="ui-button secondary" href="/session-log" target="_blank" rel="noopener">Journal de session</a><button id="supper-confirm" type="button">Confirmer ma semaine</button><small>Confirmation locale uniquement. Publication séparée dans Cookidoo.</small>
</form>
<div class="ui-actions ui-week-tools">
<button id="supper-discover" type="button" class="secondary" hidden>Intégrer les suggestions Cookidoo</button>
<div id="cookidough-panel" class="ui-panel">
<strong>Cookidough · découverte du catalogue</strong>
<p id="cookidough-status" role="status">Connectez Cookidoo pour utiliser Cookidough.</p>
<label>Recherche ou ingrédients (séparés par virgules) <input id="cookidough-query" maxlength="120"></label>
<button id="cookidough-recommend" type="button" disabled>Recommandations Cookidough</button>
<button id="cookidough-search" type="button" disabled>Rechercher de nouvelles recettes</button>
<button id="cookidough-ingredients" type="button" disabled>Selon mes ingrédients</button>
<button id="cookidough-history" type="button" disabled>Historique cuisiné</button>
<div id="cookidough-results"></div><p id="mcp-status">MCP : serveur stdio distinct, non lancé par cette interface.</p></div>
<button id="catalog-refresh" type="button" disabled>Actualiser mon catalogue SQLite</button><button id="supper-read-remote" type="button" class="secondary" hidden>Actualiser Cookidoo</button>
<a class="ui-button secondary" href="/explorer">Explorer les recettes</a>
<div class="ui-view-switch" role="group" aria-label="Présentation de la semaine">
<button id="supper-view-week" type="button" class="secondary">Vue semaine</button>
<button id="supper-view-day" type="button" class="secondary">Vue journée</button></div>
</div>
<p id="publication-state" role="status">Sélection et confirmation : SQLite uniquement.</p><p id="scenario-diagnostics" role="status"></p><p id="plan-status" class="ui-status" role="status"></p>
</section>
<nav id="supper-days" class="ui-day-nav" aria-label="Jours de la semaine"></nav>
<div id="scenarios" aria-label="Propositions de soupers"></div>
<div class="ui-actions ui-panel">
<a class="ui-button secondary" id="supper-shopping" href="/shopping">Préparer l’épicerie</a>
<a class="ui-button secondary" id="supper-compare" href="/calendar">Comparer avec Cookidoo</a></div>
</div>
<dialog id="supper-editor" aria-labelledby="supper-editor-title"><h2 id="supper-editor-title">Modifier le souper</h2>
<div id="supper-edit-list"></div>
<form id="supper-search"><label>Rechercher une recette <input id="supper-query" type="search" maxlength="120"></label>
<label>Source <select id="supper-search-source"><option value="local">Mes recettes et historique</option>
<option value="remote">Catalogue Cookidoo</option></select></label>
<button>Rechercher</button></form>
<div id="supper-search-results" class="ui-recipe-grid library"></div><p id="supper-edit-status" role="status"></p>
<div class="ui-actions"><button type="button" id="supper-edit-save">Enregistrer le souper</button>
<button type="button" id="supper-edit-close" class="secondary">Annuler</button></div></dialog>
<dialog id="supper-mover" aria-labelledby="supper-move-title"><h2 id="supper-move-title">Déplacer le souper</h2>
<form id="supper-move-form"><label>Nouvelle date <input id="supper-destination" type="date" required></label>
<button>Déplacer</button><button id="supper-move-close" type="button" class="secondary">Annuler</button></form>
<p id="supper-move-status" role="status"></p></dialog>
"""

SCRIPT = r"""
(() => {
 const {elem:el,button,card,request,connection}=BridgeUI;
 const $=id=>document.getElementById(id);
 const wide=matchMedia('(min-width:1024px)');
 const canConnect=CONNECT_ADMIN_PLACEHOLDER;
 const ui={data:null,rotation:0,load:0,day:null,alternatives:new Set(),editing:null,components:[],target:null,search:0,
           view:wide.matches?'week':'day',explicitView:false,connected:false,remote:null,facts:new Map()};
 const section=$('scenarios'),status=$('plan-status'),start=$('plan-start'),mode=$('supper-mode');
 const key=r=>r.kind+':'+r.id;
 const dayString=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
 const step=(day,n)=>{const d=new Date(day+'T12:00:00');d.setDate(d.getDate()+n);return dayString(d)};
 const sunday=day=>step(day,-new Date(day+'T12:00:00').getDay());
 const stamp=(day,options)=>new Intl.DateTimeFormat('fr-CA',options).format(new Date(day+'T12:00:00'));
 const today=dayString(new Date());
 const editable=row=>row.day>=today&&row.day<=step(today,90);
 const roles=['Plat principal','Accompagnement'];
 const warningLabels={unknown_minutes:'Temps à vérifier',unknown_kcal_per_portion:'Nutrition à vérifier',
  unknown_portions:'Portions à vérifier',unknown_ingredients:'Ingrédients à vérifier',
  unknown_tags:'Contraintes à vérifier',unknown_equipment:'Équipement à vérifier'};
 function guarded(fn,target=status){return async event=>{
  const control=event?.currentTarget;if(control?.tagName==='BUTTON')control.disabled=true;
  try{await fn()}catch(error){target.textContent=error.message}
  finally{if(control?.tagName==='BUTTON'&&control.isConnected)control.disabled=false}
 }}
 function rememberDay(){
  const url=new URL(location.href);url.searchParams.set('semaine',start.value);
  url.searchParams.set('jour',ui.day);url.searchParams.set('strategie',mode.value);url.searchParams.set('theme',$('supper-theme').value);
  history.replaceState(null,'',url);
 }
 function mealCard(item,i,day){
  return card({...ui.facts.get(key(item)),...item},{role:roles[i]||'Complément',plannedPortions:item.portions,compact:ui.view==='week',action:{label:'Ajouter à ma semaine',run:recipe=>BridgeUI.plan(recipe,day)}});
 }
 function totalsLine(totals){
  if(!totals)return '';
  const parts=[];
  if(totals.minutes!=null)parts.push(totals.minutes+' min au total');
  if(totals.active_minutes!=null)parts.push(totals.active_minutes+' min actives');
  if(totals.kcal_per_portion!=null)parts.push(totals.kcal_per_portion+' kcal/portion');
  return parts.join(' · ');
 }
 function render(){
  const {days,strategies,confirmed}=ui.data;
  const begin=days[0].day,end=days[6].day;
  $('week-range').textContent=begin.slice(0,7)===end.slice(0,7)?
   Number(begin.slice(-2))+'–'+stamp(end,{day:'numeric',month:'long',year:'numeric'}):
   stamp(begin,{day:'numeric',month:'short'})+' – '+stamp(end,{day:'numeric',month:'long',year:'numeric'});
  const picked=days.filter(x=>x.components.length).length;
  const locked=days.filter(x=>x.locked).length;
  $('week-summary').replaceChildren(el('span',picked+' / 7 soupers choisis'),el('span',locked+' verrouillé(s)'),
   el('span',confirmed?'Semaine confirmée':7-picked+' à planifier'));
  const nav=$('supper-days');nav.replaceChildren();
  for(const row of days){
   const name=stamp(row.day,{weekday:'short'}),detail=row.locked?'Verrouillé':row.components.length?'Choisi':'À choisir';
   const control=button('',()=>{
    ui.day=row.day;rememberDay();render();
    nav.querySelector('[aria-pressed=true]').focus({preventScroll:true});
    if(ui.view==='week')section.querySelector('[data-supper-day="'+row.day+'"]')?.scrollIntoView({block:'nearest',inline:'nearest'});
   });
   control.dataset.day=row.day;control.dataset.state=row.locked?'locked':row.components.length?'chosen':'open';
   control.append(el('span',name),el('span',String(Number(row.day.slice(-2)))));
   control.setAttribute('aria-pressed',String(row.day===ui.day));
   control.setAttribute('aria-label',stamp(row.day,{weekday:'long',day:'numeric',month:'long'})+' · '+detail);
   nav.append(control);
  }
  section.replaceChildren();section.classList.toggle('ui-week-board',ui.view==='week');
  $('supper-view-week').setAttribute('aria-pressed',String(ui.view==='week'));
  $('supper-view-day').setAttribute('aria-pressed',String(ui.view==='day'));
  const visible=ui.view==='week'?days:days.filter(row=>row.day===ui.day);
  for(const row of visible){
  const index=days.indexOf(row);
  const day=el('section',null,'ui-supper-day');day.dataset.supperDay=row.day;
  if(row.day===today)day.classList.add('ui-today');
  const heading=el('h2',stamp(row.day,{weekday:'long',day:'numeric',month:'long'}));
  day.append(heading);
  const live=ui.remote?.start===ui.data.start?ui.remote.days.find(d=>d.date===row.day):null;
  const observed=live?{known:live.known,recipes:live.entries}:row.observed;
  const remote=el('div',null,'ui-observed');
  remote.append(el('small',live?'Cookidoo · lecture actuelle':'Cookidoo · dernier relevé'));
  if(!observed?.known)remote.append(el('small','Non vérifié'));
  else if(!observed.recipes?.length)remote.append(el('small','Aucune recette relevée'));
  else for(const entry of observed.recipes)remote.append(el('p',entry.title||entry.name||entry.id));
  day.append(remote);
  if(row.components.length||row.locked){
   const kept=el('div',null,'ui-supper-picked supper-picked');
   kept.append(el('h3',row.locked?'Souper verrouillé':'Souper choisi'));
   row.components.forEach((item,i)=>{
    kept.append(mealCard(item,i,row.day));
    const present=observed?.known&&observed.recipes?.some(r=>key(r)===key(item));
    const eligible=['official','created'].includes(item.kind)&&!item.id.startsWith('cook-');
    kept.append(el('p',!eligible?'Préparation locale uniquement':present?(live?'Présent dans Cookidoo · vérifié maintenant':'Présent au dernier relevé Cookidoo'):observed?.known?(live?'À publier · absent de Cookidoo':'Absent au dernier relevé · à vérifier'):'Publication non vérifiée','ui-status'));
   });
   if(row.components.length&&editable(row)){
    const publish=el('a','Publication et journal Cookidoo','ui-button secondary');
    publish.href='/calendar?start='+encodeURIComponent(row.day);
    kept.append(publish);
   }
   if(editable(row)){
    const actions=el('div',null,'ui-actions');
    actions.append(button(row.locked?'Déverrouiller':'Verrouiller',guarded(()=>save(row,row.components,!row.locked))));
    if(!row.locked)actions.append(button('Modifier le repas',()=>edit(row)),button('Déplacer',()=>move(row)),
     button(ui.alternatives.has(row.day)?'Masquer les alternatives':'Voir les alternatives',()=>{
      if(ui.alternatives.has(row.day))ui.alternatives.delete(row.day);else ui.alternatives.add(row.day);render();
     }));
    kept.append(actions);
   }
   day.append(kept);
  }
  if(!row.locked&&(!row.components.length||ui.alternatives.has(row.day))){
   const options=el('div',null,'ui-supper-options');
   strategies[mode.value][index].options.forEach((option,i)=>{
    const label=i===0?'A':'B',proposal=el('div',null,'ui-supper-option supper-option');
    proposal.append(el('h3','Proposition '+label));
    if(option.cuisine&&option.cuisine!=='unknown'){const label=[...$('supper-theme').options].find(x=>x.value===option.cuisine)?.textContent||option.cuisine;proposal.append(el('small',label+(option.cuisine_confidence==='inferred'?' · estimée':''),'ui-cuisine'));}
    option.components.forEach((item,n)=>proposal.append(mealCard(item,n,row.day)));
    const timing=totalsLine(option.totals);if(timing)proposal.append(el('small',timing,'ui-meal-total'));
    if(option.warnings.length){
     const notes=el('details');notes.append(el('summary','Points à vérifier'));
     for(const warning of option.warnings)notes.append(el('p',warningLabels[warning]||warning));
     proposal.append(notes);
    }
    if(editable(row)){proposal.append(button('Choisir '+label,guarded(()=>save(row,option.components,false,true)),false));proposal.append(button('Adapter ce souper',()=>edit(row,option.components)));}
    options.append(proposal);
   });
   const offered=strategies[mode.value][index].options;
   if(editable(row)&&offered.length>1){
    options.append(button('Sélectionner A et B',guarded(()=>{
     const combined=new Map(row.components.map(item=>[key(item),item]));
     for(const option of offered)for(const item of option.components)if(!combined.has(key(item)))combined.set(key(item),item);
     return save(row,[...combined.values()],false);
    })));
   }
   if(!options.children.length)options.append(el('p',strategies[mode.value][index].reason==='absence'?'Absence prévue.':'Aucune recette admissible. Actualisez le catalogue ou changez de cuisine.','ui-empty'));
   day.append(options);
   if(editable(row)&&!row.components.length)day.append(button('Composer un souper',()=>edit(row)));
  }
  section.append(day);
  }
  $('supper-shopping').href='/shopping?start='+encodeURIComponent(start.value);
  $('supper-compare').href='/calendar?start='+encodeURIComponent(start.value);
  $('supper-confirm').disabled=!picked||confirmed;
 }
 async function loadWeek(regenerate=false){
  const sequence=++ui.load;start.value=sunday(start.value||today);
  status.textContent='Calcul des soupers…';
  const data=await request('/supper-week?'+new URLSearchParams({start:start.value,rotation:ui.rotation,theme:$('supper-theme').value}));
  if(sequence!==ui.load)return;
  const previous=ui.data;
  if(regenerate)for(const row of data.days)if(!row.locked&&row.components.length)ui.alternatives.add(row.day);
  ui.data=data;ui.facts=new Map((data.recipes||[]).map(item=>[key(item),item]));
  if(!data.days.some(row=>row.day===ui.day))
   ui.day=data.days.find(row=>row.day===today)?.day||data.days.find(editable)?.day||data.days[0].day;
  rememberDay();render();
  const candidates=data.strategies[mode.value],total=candidates.reduce((n,d)=>n+d.options.length,0);
  $('scenario-diagnostics').textContent='Catalogue : '+data.catalogue_count+' recettes · '+data.main_count+' plats avant filtres · '+data.theme_main_count+' correspondant à la cuisine · '+total+' propositions · génération '+data.rotation;
  if(regenerate&&previous){
   const signature=options=>JSON.stringify(options.map(o=>key(o.components[0])).sort());
   const old=previous.strategies[mode.value],fresh=data.strategies[mode.value];
   const changed=fresh.filter((d,i)=>signature(d.options)!==signature(old[i]?.options||[])).length;
   status.textContent=changed?'Régénération '+ui.rotation+' : '+changed+' jour(s) avec des propositions différentes. Choix conservés.':'Aucune nouvelle alternative disponible avec ces critères. Changez de cuisine ou enrichissez le catalogue.';
  }else status.textContent=data.confirmed?'Semaine confirmée.':'Scénarios calculés. Choisissez vos soupers.';
 }
 async function save(row,components,locked,advance=false){
  await request('/calendar-edit',{day:row.day,etag:row.etag,components,locked});
  ui.alternatives.delete(row.day);
  if(advance){
   const days=ui.data.days,index=days.findIndex(item=>item.day===row.day);
   const next=[...days.slice(index+1),...days.slice(0,index)].find(item=>editable(item)&&!item.components.length&&!item.locked);
   if(next)ui.day=next.day;
  }
  await loadWeek();
 }
 function move(row){
  const dialog=$('supper-mover'),date=$('supper-destination'),result=$('supper-move-status');
  date.min=today;date.max=step(today,90);date.value=step(row.day,1);result.textContent='';
  $('supper-move-form').onsubmit=async e=>{
   e.preventDefault();const submit=e.currentTarget.querySelector('button');submit.disabled=true;
   try{
    const target=(await request('/calendar-local?'+new URLSearchParams({start:date.value,end:date.value}))).days[0];
    await request('/supper-move',{day:row.day,etag:row.etag,destination:target.day,destination_etag:target.etag});
    dialog.close();ui.day=target.day;start.value=sunday(target.day);await loadWeek();
   }catch(error){result.textContent=error.message}finally{submit.disabled=false}
  };dialog.showModal();
 }
 function edit(row,proposal=null){
  ui.editing=row;ui.components=(proposal||row.components).map(x=>({...x}));ui.target=null;
  $('supper-query').value='';$('supper-edit-status').textContent='';$('supper-search-results').replaceChildren();
  renderEditor();$('supper-editor').showModal();
 }
 function renderEditor(){
  const list=$('supper-edit-list');list.replaceChildren();
  ui.components.forEach((item,i)=>{
   const row=el('div',null,'ui-panel');
   row.append(card(item,{role:roles[i]||'Complément',view:(recipe)=>BridgeUI.detail(recipe)}));
   const tools=el('div',null,'ui-actions'),label=el('label','Portions'),quantity=el('input');
   quantity.type='number';quantity.min=1;quantity.max=100;quantity.value=item.portions??'';
   quantity.addEventListener('change',()=>{item.portions=quantity.value===''?null:Number(quantity.value)});
   label.append(quantity);tools.append(label);
   tools.append(button(i===0?'Remplacer le plat principal':i===1?'Remplacer l’accompagnement':'Remplacer',
    ()=>{ui.target=i;focusSearch()}),button('Retirer',()=>{
    ui.components.splice(i,1);ui.target=null;renderEditor();$('supper-search-results').replaceChildren();
   }));
   row.append(tools);list.append(row);
  });
  list.append(button('Ajouter une préparation',()=>{ui.target=null;focusSearch()}));
 }
 function focusSearch(){$('supper-query').focus();void guarded(search,$('supper-edit-status'))()}
 async function search(){
  const sequence=++ui.search,q=$('supper-query').value,remote=$('supper-search-source').value==='remote';
  if(remote&&!q.trim())return;
  const rows=remote?(await request('/api/search',{q})).recipes.map(r=>({...r,kind:'official',title:r.name})):
    await request('/calendar-candidates?'+new URLSearchParams({q}));
  if(sequence!==ui.search)return;
  const results=$('supper-search-results');results.replaceChildren();
  if(!rows.length)results.append(el('p','Aucune recette trouvée. Essayez un autre mot.','ui-empty'));
  for(const item of rows){
   const pick=recipe=>{
    if(ui.components.some((component,i)=>i!==ui.target&&key(component)===key(recipe))){
     $('supper-edit-status').textContent='Cette préparation est déjà dans le souper.';return;
    }
    const clean={kind:recipe.kind,id:recipe.id,title:recipe.title||recipe.name};
    if(ui.target===null)ui.components.push(clean);else ui.components[ui.target]=clean;
    ui.target=null;results.replaceChildren();renderEditor();
   };
   results.append(card(item,{action:{label:ui.target===null?'Ajouter au souper':'Remplacer',run:pick}}));
  }
 }
 $('supper-search').onsubmit=e=>{e.preventDefault();void guarded(search,$('supper-edit-status'))()};
 $('supper-edit-close').onclick=()=>$('supper-editor').close();
 $('supper-move-close').onclick=()=>$('supper-mover').close();
 $('supper-edit-save').onclick=guarded(async()=>{await save(ui.editing,ui.components,false);$('supper-editor').close()},$('supper-edit-status'));
 $('supper-theme').onchange=guarded(async()=>{ui.rotation=0;await loadWeek()});
 $('plan').onsubmit=e=>{e.preventDefault();void guarded(async()=>{ui.rotation=ui.data?(ui.rotation+1)%101:0;await loadWeek(Boolean(ui.data))})({currentTarget:$('supper-generate')})};
 mode.onchange=()=>{if(ui.data){rememberDay();render()}};
 for(const [id,offset] of [['supper-prev',-7],['supper-next',7]])$(id).onclick=guarded(async()=>{start.value=step(start.value,offset);ui.rotation=0;await loadWeek()});
 $('supper-more').onclick=guarded(async()=>{ui.rotation=(ui.rotation+1)%101;await loadWeek(true)});
 $('supper-today').onclick=guarded(async()=>{start.value=sunday(today);ui.day=today;ui.rotation=0;await loadWeek()});
 for(const [id,view] of [['supper-view-week','week'],['supper-view-day','day']])$(id).onclick=()=>{
  ui.view=view;ui.explicitView=true;if(ui.data)render();
 };
 wide.addEventListener('change',event=>{if(!ui.explicitView){ui.view=event.matches?'week':'day';if(ui.data)render()}});
 async function cookidoughDiscover(source){
  const query=$('cookidough-query').value.trim(),result=await request('/api/cookidough_discover',{source,query,ingredients:query.split(',').map(x=>x.trim()).filter(Boolean)});
  const box=$('cookidough-results');box.replaceChildren();
  for(const item of result.recipes)box.append(el('p',item.title+' · Cookidough'));
  $('cookidough-status').textContent=result.recipes.length+' recette(s) reçue(s) de Cookidough et indexée(s) dans le catalogue.';
  ui.rotation=(ui.rotation+1)%101;await loadWeek(true);
 }
 for(const [id,source] of [['cookidough-recommend','recommendations'],['cookidough-search','search'],['cookidough-ingredients','ingredients']])$(id).onclick=guarded(()=>cookidoughDiscover(source),$('cookidough-status'));
 $('cookidough-history').onclick=guarded(async()=>{
  const result=await request('/api/cookidough_history',{}),box=$('cookidough-results');box.replaceChildren();
  for(const item of result.entries)box.append(el('p',(item.cooked_at||'Date inconnue')+' · '+item.recipe.title));
  $('cookidough-status').textContent=result.entries.length+' entrée(s) d’historique Cookidough (distinctes du calendrier).';
 },$('cookidough-status'));
 $('catalog-refresh').onclick=guarded(async()=>{
  const result=await request('/catalog-refresh',{});
  ui.rotation=0;await loadWeek();
  status.textContent='Catalogue : '+result.catalogue+' recettes. Sources : '+Object.entries(result.sources).map(([k,v])=>k+'='+v).join(', ');
 });
 $('supper-discover').onclick=guarded(async()=>{
  const result=await request('/api/discover',{source:'recommendations'});
  if(!result.recipes?.length){status.textContent='Aucune suggestion Cookidoo disponible.';return}
  await loadWeek();status.textContent=result.recipes.length+' suggestion(s) ajoutée(s) au catalogue de candidats. Les choix sont conservés.';
 });
 $('supper-read-remote').onclick=guarded(async()=>{
  const week=ui.data?.start||sunday(start.value||today);
  const result=await request('/api/week',{date:week});
  if(result.start!==week||!Array.isArray(result.days)||result.days.length!==7)throw Error('Calendrier Cookidoo non vérifiable.');
  ui.remote=result;if(ui.data)render();status.textContent=result.complete?'Calendrier Cookidoo relu.':'Lecture Cookidoo partielle : les jours inconnus restent non vérifiés.';
 });
 $('supper-connect').onsubmit=async e=>{
  e.preventDefault();const form=e.currentTarget,b=form.querySelector('button');
  b.disabled=true;
  try{await request('/connect',Object.fromEntries(new FormData(form)));location.reload()}
  catch(error){$('supper-connect-status').textContent=error.message}
  finally{form.elements.password.value='';b.disabled=false}
 };
 $('supper-publish').onclick=guarded(async()=>{
  if(!ui.data)return;
  const rows=ui.data.days.filter(r=>editable(r)&&r.components.length);
  if(!rows.length){status.textContent='Aucune recette sélectionnée à publier.';return}
  const total=rows.reduce((n,r)=>n+r.components.length,0);
  let done=0;const counts={};
  for(const row of rows){
   status.textContent='Publication '+done+' / '+total+' recettes…';
   try{
    const result=await request('/sync-publish-day',{day:row.day,etag:row.etag});
    for(const item of result.items){counts[item.status]=(counts[item.status]||0)+1;done++}
   }catch(error){counts.failed=(counts.failed||0)+row.components.length;done+=row.components.length}
  }
  ui.remote=null;await loadWeek();
  status.textContent='Publication terminée : '+Object.entries(counts).map(([k,n])=>n+' '+({verified:'vérifié(s)',already_present:'déjà présent(s)',uncertain:'incertain(s)',local_only:'local(aux)',failed:'échec(s)',conflict:'conflit(s)'}[k]||k)).join(' · ');
 });
 $('supper-confirm').onclick=guarded(async()=>{
  if(ui.data){await request('/supper-confirm',{start:ui.data.start,revisions:ui.data.days.map(row=>row.etag)});await loadWeek()}
 });
 document.addEventListener('bridge:planned',event=>{ui.day=event.detail.day;start.value=sunday(ui.day);void guarded(loadWeek)()});
 const params=new URLSearchParams(location.search),from=params.get('semaine');
 if([...$('supper-theme').options].some(x=>x.value===params.get('theme')))$('supper-theme').value=params.get('theme');
 start.value=from&&/^\d{4}-\d\d-\d\d$/.test(from)?from:sunday(today);
 ui.day=params.get('jour');
 if(['continuity','balance','discovery'].includes(params.get('strategie')))mode.value=params.get('strategie');
 void connection().then(connected=>{
  ui.connected=connected;$('catalog-refresh').disabled=!connected;
  if(connected)void request('/connection').then(d=>{
   $('supper-publish').disabled=!d.sync_enabled;
   $('publication-state').textContent=d.sync_enabled?'Publication autorisée après confirmation séparée.':'Publication désactivée. Lancer avec -EnableCookidooSync pour autoriser les ajouts.';
   for(const id of ['cookidough-recommend','cookidough-search','cookidough-ingredients','cookidough-history'])$(id).disabled=!d.cookidough;
   $('cookidough-status').textContent=d.cookidough?'Cookidough disponible · lecture seule':'Cookidough indisponible : '+(d.cookidough_error||'relancer l’installation.');
  }).catch(e=>$('cookidough-status').textContent=e.message);
  $('supper-connection-state').textContent=connected?'Cookidoo connecté':canConnect?'Cookidoo non connecté — scénarios locaux disponibles':'Cookidoo non connecté — demander au gestionnaire';
  $('supper-connection-panel').hidden=connected||!canConnect;
  $('supper-discover').hidden=!connected;$('supper-read-remote').hidden=!connected;
  $('supper-search-source').querySelector('[value=remote]').disabled=!connected;
 });
 void guarded(loadWeek)();
})();
"""
