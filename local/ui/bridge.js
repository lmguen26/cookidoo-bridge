/* Shared controls, recipe cards and detail drawer for the unified Bridge. */
window.BridgeUI = (() => {
  const elem = (tag, text, className) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (className) node.className = className;
    return node;
  };
  const button = (label, action, secondary = true) => {
    const control = elem('button', label, secondary ? 'secondary' : '');
    control.type = 'button';
    control.addEventListener('click', action);
    return control;
  };
  const key = recipe => recipe.kind + ':' + recipe.id;
  const cache = new Map(), pending = new Map();
  let remoteQueue = Promise.resolve(), connected;
  function media(value, original = false) {
    try {
      const url = new URL(value);
      if (url.protocol !== 'https:' || url.username || url.password || url.port) return null;
      const origins = original ? ['cookidoo.ca'] : ['cookidoo.ca', 'cookidoo.com', 'tmecosys.com'];
      return origins.some(domain => url.hostname === domain || url.hostname.endsWith('.' + domain)) ? url.href : null;
    } catch { return null; }
  }
  async function request(url, data) {
    const headers = {'X-Local-Token': document.querySelector('meta[name=bridge-token]')?.content || ''};
    const options = {headers};
    if (data !== undefined) {
      options.method = 'POST';
      headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(data);
    }
    const result = await fetch(url, options);
    if (result.status === 401) {
      location.reload();
      throw Error('La session a expiré.');
    }
    const body = await result.json();
    if (!result.ok) {
      const generic = result.status === 409 ? 'Les données ont changé. Actualisez et réessayez.' :
        result.status === 403 ? 'Votre compte ne permet pas cette action.' : 'Action indisponible. Réessayez.';
      throw Error(body.error && !['forbidden','Période invalide'].includes(body.error) ? body.error : generic);
    }
    return body;
  }
  async function connection() {
    if (!connected) connected = request('/connection').then(result => result.connected).catch(() => false);
    return connected;
  }
  const photo = recipe => {
    const frame = elem('div', null, 'ui-photo');
    const placeholder = () => {
      const mark = elem('span', '◇', 'ui-photo-placeholder');
      mark.setAttribute('aria-hidden', 'true');
      frame.replaceChildren(mark);
    };
    const source = media(recipe.image);
    if (source) {
      const img = elem('img');
      img.alt = ''; img.loading = 'lazy'; img.decoding = 'async'; img.referrerPolicy = 'no-referrer';
      img.addEventListener('error', placeholder, {once:true});
      img.src = source; frame.append(img);
    } else placeholder();
    return frame;
  };
  function link(recipe) {
    const known = media(recipe.url, true);
    let href = known;
    if (!href && recipe.kind === 'official' && /^r[0-9]{1,20}$/.test(recipe.id)) href = 'https://cookidoo.ca/recipes/recipe/fr-CA/' + recipe.id;
    if (!href && recipe.kind === 'created' && /^[A-Za-z0-9_-]{1,100}$/.test(recipe.id)) href = 'https://cookidoo.ca/created-recipes/fr-CA/' + recipe.id;
    if (!href) return null;
    const node = elem('a', 'Ouvrir dans Cookidoo');
    node.href = href; node.target = '_blank'; node.rel = 'noopener noreferrer';
    return node;
  }
  function facts(recipe, detailed = false) {
    const values = [];
    if (recipe.minutes != null) values.push(recipe.minutes + ' min au total');
    if (recipe.active_minutes != null) values.push(recipe.active_minutes + ' min actives');
    if (recipe.portions != null) values.push(recipe.portions + ' portions');
    if (recipe.equipment?.length) values.push(recipe.equipment.join(', '));
    if (detailed && recipe.kcal_per_portion != null) values.push(recipe.kcal_per_portion + ' kcal/portion');
    return values;
  }
  async function lookup(recipe, update) {
    const id = key(recipe);
    if (cache.has(id)) { update(cache.get(id)); return cache.get(id); }
    if (!pending.has(id)) {
      const params = new URLSearchParams({kind: recipe.kind, id: recipe.id});
      const task = (async () => {
        const current = await request('/supper-recipe?' + params);
        cache.set(id, current);
        document.dispatchEvent(new CustomEvent('bridge:recipe', {detail:current}));
        if (current.can_refresh && await connection()) {
          const refresh = remoteQueue.catch(() => {}).then(() => request('/supper-enrich', {kind:recipe.kind,id:recipe.id}));
          remoteQueue = refresh.catch(() => {});
          try {
            const enriched = await refresh;
            cache.set(id,enriched);
            document.dispatchEvent(new CustomEvent('bridge:recipe', {detail:enriched}));
          } catch {}
        }
        return cache.get(id);
      })();
      pending.set(id,task);
      void task.finally(() => pending.delete(id)).catch(() => {});
    }
    const result = await pending.get(id);
    update(result);
    return result;
  }
  function drawCard(node, recipe, options) {
    const image = photo(recipe), body = elem('div', null, 'ui-card-content');
    if (options.role) body.append(elem('small', options.role, 'ui-pill'));
    body.append(elem('h4', recipe.title || recipe.name));
    for (const value of (options.compact?facts(recipe).filter(v=>v.includes('min au total')||v.includes('portions')):facts(recipe))) body.append(elem('small',value,'ui-recipe-fact'));
    if(options.plannedPortions!=null)body.append(elem('small','Portions prévues : '+options.plannedPortions,'ui-recipe-fact'));
    if(recipe.assignments!=null)body.append(elem('small',recipe.assignments?'Familière · '+recipe.assignments+' affectation(s)':'Nouvelle','ui-recipe-fact'));
    const actions = elem('div',null,'ui-actions');
    actions.append(button('Voir la recette', e => options.view ? options.view(recipe,e.currentTarget) : detail(recipe,options.action)));
    if (options.action) actions.append(button(options.action.label, () => options.action.run(recipe)));
    const original = link(recipe); if (original) actions.append(original);
    body.append(actions);
    const focused = node.contains(document.activeElement);
    const drawer=document.querySelector('#bridge-recipe-dialog');
    if(drawer?.open&&node.contains(drawer.bridgeReturnFocus)){node.bridgeDeferred={recipe,options};return;}
    node.replaceChildren(image,body);
    if (focused) actions.querySelector('button').focus({preventScroll:true});
  }
  const observer = new IntersectionObserver(entries => {
    for (const {target,isIntersecting} of entries) if (isIntersecting) {
      observer.unobserve(target);
      const {recipe,options} = target.bridgeCard;
      if (options.lookup !== false) void lookup(recipe,data => {
        if (target.isConnected) drawCard(target,{...recipe,...data},options);
      }).catch(() => {});
    }
  },{rootMargin:'150px'});
  document.addEventListener('bridge:recipe', event => {
    const updated = event.detail;
    for (const node of document.querySelectorAll('.ui-recipe')) {
      const payload = node.bridgeCard;
      if (payload && key(payload.recipe) === key(updated)) drawCard(node,{...payload.recipe,...updated},payload.options);
    }
  });
  function card(recipe, options = {}) {
    const node = elem('article',null,'ui-recipe supper-recipe');
    node.bridgeCard = {recipe,options};
    drawCard(node,{...recipe,...cache.get(key(recipe))},options);
    observer.observe(node);
    return node;
  }
  function ingredients(recipe) {
    const panel=elem('section');
    panel.append(elem('h3','Ingrédients'));
    const list=elem('ul');
    for(const item of recipe.ingredients || []) {
      const qty=item.quantity == null ? '' : item.quantity + (item.quantity_max == null ? '' : '–' + item.quantity_max) + ' ' + (item.unit || '');
      list.append(elem('li', [item.name,qty || item.original_description || 'Quantité à vérifier'].join(' · ')));
    }
    panel.append(list.children.length ? list : elem('p','Les ingrédients ne sont pas disponibles.'));
    return panel;
  }
  function nutrition(data) {
    const box=elem('details');box.append(elem('summary','Nutrition et portions de référence'));
    for(const group of Array.isArray(data.groups) ? data.groups : []) {
      if (!group || !Array.isArray(group.recipe_nutritions)) continue;
      box.append(elem('h4',group.name));
      for (const amount of group.recipe_nutritions) {
        if(!amount || !Array.isArray(amount.nutritions))continue;
        box.append(elem('p',[amount.quantity, amount.unit_notation].filter(x=>x!=null).join(' ')));
        const list=elem('ul');
        for(const value of amount.nutritions) if(value?.number!=null)
          list.append(elem('li',[value.type,value.number,value.unittype].filter(x=>x!=null).join(' ')));
        box.append(list);
      }
    }
    if(box.children.length===1)box.append(elem('p','Base nutritionnelle à vérifier.'));
    return box;
  }
  function detail(recipe, action) {
    const dialog = document.querySelector('#bridge-recipe-dialog');
    const body = dialog.querySelector('.ui-drawer-content');
    const heading = dialog.querySelector('h2');
    const active = document.activeElement;
    const originCard=active?.closest('.ui-recipe');const originLabel=active?.textContent;
    const id = key(recipe);
    dialog.dataset.recipe = id;
    const show = data => {
      if (!dialog.open || dialog.dataset.recipe !== id) return;
      heading.textContent = data.title || data.name;
      body.replaceChildren(photo(data));
      if (data.description) body.append(elem('p',data.description));
      const values = facts(data,true);
      if (values.length) body.append(elem('p',values.join(' · ')));
      const actions = elem('div',null,'ui-actions');
      if(action) actions.append(button(action.label,()=>{dialog.close();action.run(data)},false));
      const original=link(data);if(original)actions.append(original);
      body.append(actions, ingredients(data));
      if(data.instructions?.length) {
        const steps=elem('ol');
        for(const step of data.instructions)steps.append(elem('li',step));
        body.append(elem('h3','Préparation'),steps);
      }
      const secondary = elem('details'); secondary.append(elem('summary','Provenance et historique'));
      if(data.kind)secondary.append(elem('p',({official:'Cookidoo',created:'Recette créée Cookidoo',unknown:'Recette personnelle'})[data.kind] || data.kind));
      if(data.assignments != null)secondary.append(elem('p',data.assignments ? data.assignments + ' affectation(s) au calendrier' : 'Nouvelle recette'));
      if(data.last_planned)secondary.append(elem('p','Dernière planification : ' + data.last_planned));
      if(data.associations?.length)secondary.append(elem('p','Associations historiques : '+data.associations.map(x=>x.title).join(' · ')));
      body.append(secondary);
      if(data.nutrition)body.append(nutrition(data.nutrition));
    };
    if(!dialog.open) {
      dialog.bridgeReturnFocus=active;
      dialog.addEventListener('close',()=>{dialog.bridgeReturnFocus=null;const deferred=originCard?.bridgeDeferred;if(deferred&&originCard.isConnected){delete originCard.bridgeDeferred;drawCard(originCard,deferred.recipe,deferred.options)}const target=active?.isConnected?active:[...(originCard?.querySelectorAll('button,a')||[])].find(x=>x.textContent===originLabel);if(target?.isConnected)target.focus({preventScroll:true})},{once:true});
      dialog.showModal();
    }
    show({...recipe,...cache.get(id)});
    const listener = event => {if (key(event.detail) === id) show(event.detail)};
    document.addEventListener('bridge:recipe',listener);
    dialog.addEventListener('close',()=>document.removeEventListener('bridge:recipe',listener),{once:true});
    void lookup(recipe,show).catch(()=>{if(dialog.open&&dialog.dataset.recipe===id)body.append(elem('p','Détails indisponibles pour le moment.','ui-status'))});
  }
  function plan(recipe, preferredDate) {
    const get=id=>document.getElementById(id);
    const dialog=get('library-plan'), form=get('library-plan-form'), date=get('library-date');
    const today=new Date();
    date.value=[today.getFullYear(),String(today.getMonth()+1).padStart(2,'0'),String(today.getDate()).padStart(2,'0')].join('-');
    date.min=date.value;
    const limit=new Date(today);limit.setDate(limit.getDate()+90);
    date.max=[limit.getFullYear(),String(limit.getMonth()+1).padStart(2,'0'),String(limit.getDate()).padStart(2,'0')].join('-');
    if(typeof preferredDate==='string'&&preferredDate>=date.min&&preferredDate<=date.max)date.value=preferredDate;
    get('library-plan-title').textContent='Ajouter '+recipe.title+' au souper';
    get('library-plan-status').textContent='';
    get('library-plan-close').onclick=()=>dialog.close();
    form.onsubmit=async event=>{
      event.preventDefault();const submit=form.querySelector('button');submit.disabled=true;
      try{
        const [day]=(await request('/calendar-local?'+new URLSearchParams({start:date.value,end:date.value}))).days;
        if(day.locked)throw Error('Ce souper est verrouillé. Choisissez une autre journée.');
        const item={kind:recipe.kind,id:recipe.id,title:recipe.title||recipe.name};
        if(day.components.some(x=>key(x)===key(item)))throw Error('Cette recette est déjà dans le souper.');
        await request('/calendar-edit',{day:date.value,etag:day.etag,components:[...day.components,item],locked:false});
        dialog.close();
        const result=document.querySelector('#library-status,#status');
        if(result)result.textContent='Recette ajoutée au souper du '+date.value+'.';
        document.dispatchEvent(new CustomEvent('bridge:planned',{detail:{day:date.value,recipe:item}}));
      }catch(error){get('library-plan-status').textContent=error.message}finally{submit.disabled=false}
    };
    dialog.showModal();
  }
  return {elem,button,card,detail,request,connection,plan};
})();
