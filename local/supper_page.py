"""Daily supper decisions in the weekly workspace."""

PANEL = """
<section class="ui-hero" aria-labelledby="week-title">
<div><h1 id="week-title">Ma semaine</h1><p id="week-range"></p>
<div class="ui-week-summary" id="week-summary" aria-live="polite"></div></div>
<div class="ui-actions"><button type="button" id="supper-prev" class="secondary" aria-label="Semaine précédente">Précédente</button>
<button type="button" id="supper-next" aria-label="Semaine suivante">Suivante</button></div>
</section>
<div class="ui-workbench">
<nav id="supper-days" class="ui-day-nav" aria-label="Jours de la semaine"></nav>
<div>
<section class="ui-panel">
<form id="plan" aria-label="Préférences de souper">
<label>Stratégie <select id="supper-mode"><option value="continuity">Continuité</option>
<option value="balance">Équilibre</option><option value="discovery">Découverte</option></select></label>
<button id="supper-more" type="button" class="secondary" aria-label="Régénérer les propositions">Régénérer</button>
<details class="ui-jump"><summary aria-label="Aller à une date">Date</summary><div class="line">
<label>Dimanche <input id="plan-start" type="date" required></label><button type="submit" class="secondary">Afficher</button>
</div></details>
</form>
<p id="plan-status" class="ui-status" role="status"></p>
</section>
<div id="scenarios"></div>
<div class="ui-actions ui-panel"><button id="supper-confirm" type="button">Confirmer ma semaine</button>
<a class="ui-button secondary" id="supper-shopping" href="/shopping">Préparer l’épicerie</a>
<a class="ui-button secondary" href="/calendar">Comparer avec Cookidoo</a></div>
</div></div>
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
 const ui={data:null,rotation:0,load:0,day:null,alternatives:new Set(),editing:null,components:[],target:null,search:0};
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
  url.searchParams.set('jour',ui.day);url.searchParams.set('strategie',mode.value);
  history.replaceState(null,'',url);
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
   });
   control.dataset.day=row.day;control.dataset.state=row.locked?'locked':row.components.length?'chosen':'open';
   control.append(el('span',name),el('span',String(Number(row.day.slice(-2)))));
   control.setAttribute('aria-pressed',String(row.day===ui.day));
   control.setAttribute('aria-label',stamp(row.day,{weekday:'long',day:'numeric',month:'long'})+' · '+detail);
   nav.append(control);
  }
  const index=days.findIndex(row=>row.day===ui.day),row=days[index];
  section.replaceChildren();
  const day=el('div',null,'ui-supper-day');day.dataset.supperDay=row.day;
  const heading=el('h2',stamp(row.day,{weekday:'long',day:'numeric',month:'long'}));
  day.append(heading);
  if(row.components.length||row.locked){
   const kept=el('div',null,'ui-supper-picked supper-picked');
   kept.append(el('h3',row.locked?'Souper verrouillé':'Souper choisi'));
   row.components.forEach((item,i)=>kept.append(card(item,{role:roles[i]||'Complément'})));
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
    option.components.forEach((item,n)=>proposal.append(card(item,{role:roles[n]||'Complément'})));
    if(option.warnings.length){
     const notes=el('details');notes.append(el('summary','Points à vérifier'));
     for(const warning of option.warnings)notes.append(el('p',warningLabels[warning]||warning));
     proposal.append(notes);
    }
    if(editable(row))proposal.append(button('Choisir '+label,guarded(()=>save(row,option.components,false,true)),false));
    options.append(proposal);
   });
   if(!options.children.length)options.append(el('p','Aucune autre proposition pour cette journée.','ui-empty'));
   day.append(options);
   if(editable(row)&&!row.components.length)day.append(button('Composer un souper',()=>edit(row)));
  }
  section.append(day);
  $('supper-shopping').href='/shopping?start='+encodeURIComponent(start.value);
  $('supper-confirm').disabled=!picked||confirmed;
 }
 async function loadWeek(){
  const sequence=++ui.load;start.value=sunday(start.value||today);
  status.textContent='Calcul des soupers…';
  const data=await request('/supper-week?'+new URLSearchParams({start:start.value,rotation:ui.rotation}));
  if(sequence!==ui.load)return;
  ui.data=data;
  if(!data.days.some(row=>row.day===ui.day))
   ui.day=data.days.find(row=>row.day===today)?.day||data.days.find(editable)?.day||data.days[0].day;
  rememberDay();render();
  status.textContent=data.confirmed?'Semaine confirmée.':'';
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
 function edit(row){
  ui.editing=row;ui.components=row.components.map(x=>({...x}));ui.target=null;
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
 $('plan').onsubmit=e=>{e.preventDefault();void guarded(loadWeek)()};
 mode.onchange=()=>{if(ui.data){rememberDay();render()}};
 for(const [id,offset] of [['supper-prev',-7],['supper-next',7]])$(id).onclick=guarded(async()=>{start.value=step(start.value,offset);ui.rotation=0;await loadWeek()});
 $('supper-more').onclick=guarded(async()=>{ui.rotation=(ui.rotation+1)%101;await loadWeek()});
 $('supper-confirm').onclick=guarded(async()=>{
  if(ui.data){await request('/supper-confirm',{start:ui.data.start,revisions:ui.data.days.map(row=>row.etag)});await loadWeek()}
 });
 const params=new URLSearchParams(location.search),from=params.get('semaine');
 start.value=from&&/^\d{4}-\d\d-\d\d$/.test(from)?from:sunday(today);
 ui.day=params.get('jour');
 if(['continuity','balance','discovery'].includes(params.get('strategie')))mode.value=params.get('strategie');
 void connection().then(connected=>{$('supper-search-source').querySelector('[value=remote]').disabled=!connected});
 void guarded(loadWeek)();
})();
"""
