"""Settings and less frequent operations, separate from everyday planning."""
import json
import analytics_dashboard
import bridge_ui

OVERVIEW = """
<h1>Plus</h1>
<div class="ui-recipe-grid ui-settings-grid">
<section class="ui-panel" id="connexion"><h2>Connexion Cookidoo</h2>
<p id="more-connection" role="status"></p>
<form id="more-connect" hidden>
<label>Courriel <input name="email" type="email" autocomplete="username" required></label>
<label>Mot de passe <input name="password" type="password" autocomplete="current-password" required></label>
<button>Connecter</button></form></section>
<section class="ui-panel"><h2>Profil familial</h2><p>Préférences de repas, temps disponible et équipements.</p>
<form id="quick-profile" hidden><label>Portions <input name="portions" type="number" min="1" max="100"></label>
<label>Temps max. (min) <input name="max_minutes" type="number" min="1" max="1440"></label>
<label>Équipements séparés par des virgules <input name="equipment"></label>
<button>Enregistrer</button></form><p id="profile-message" role="status"></p></section>
<section class="ui-panel"><h2>Analytique</h2><p>Répartition des repas et recettes les plus planifiées.</p><a class="ui-button secondary" href="/plus/analytique">Voir l’analytique</a></section>
<section class="ui-panel"><h2>Calendrier Cookidoo</h2><p>Comparer vos soupers au calendrier Cookidoo et consulter le journal.</p>
<a class="ui-button secondary" href="/calendar">Comparer avec Cookidoo</a></section>
<section class="ui-panel" id="db-panel" hidden><h2>Base SQLite</h2><p>Consulter les tables et filtrer les données locales.</p><a class="ui-button secondary" href="/database">Explorer SQLite</a></section>
<section class="ui-panel"><h2>Administration</h2><details><summary>Outils avancés</summary><div class="line">
<a href="/plus/analytique#settings">Profil avancé</a><a href="/inventory#registry">Référentiel des ingrédients</a>
<a href="/explorer?historique=1">Récupérer les anciens brouillons</a></div></details>
<details id="account-panel" hidden><summary>Comptes du foyer</summary><div id="account-list"></div>
<details><summary>Créer ou réinitialiser un compte</summary>
<form id="account-form"><label>Identifiant<input name="username" required maxlength="40" pattern="[a-z0-9][a-z0-9_-]{0,39}" autocomplete="off"></label>
<label>Rôle<select name="role"><option value="planner">Planificateur</option><option value="admin">Administrateur</option></select></label>
<label>Mot de passe<input type="password" name="password" required minlength="12" maxlength="256" autocomplete="new-password"></label>
<label>Confirmer le mot de passe<input type="password" name="confirmation" required minlength="12" maxlength="256" autocomplete="new-password"></label>
<label><input type="checkbox" name="reset">Autoriser la réinitialisation si le compte existe</label><button>Enregistrer le compte</button></form></details>
<p id="account-message" role="status"></p></details>
<button id="more-logout" type="button" class="secondary" hidden>Fermer ma session</button></section>
</div>
"""

SCRIPT = r"""
const {request:moreRequest,elem:moreElement,button:moreButton}=BridgeUI;
const accessRights=RIGHTS_PLACEHOLDER;
const id=x=>document.getElementById(x);
async function showConnection(){
 const connected=await BridgeUI.connection();
 id('more-connection').textContent=connected?'Cookidoo est connecté.':'Mode hors ligne. Les soupers et recettes en cache restent disponibles.';
 id('more-connect').hidden=connected||!accessRights.admin;
}
id('more-connect').onsubmit=async e=>{
 e.preventDefault();const form=e.currentTarget;const button=form.querySelector('button');button.disabled=true;
 try{await moreRequest('/connect',Object.fromEntries(new FormData(form)));location.reload()}
 catch(error){id('more-connection').textContent=error.message}finally{form.elements.password.value='';button.disabled=false}
};
if(accessRights.admin){
 id('db-panel').hidden=false;
 const form=id('quick-profile');let initial;
 void moreRequest('/profile').then(value=>{
  initial=value;form.hidden=false;
  form.elements.portions.value=value.portions??'';form.elements.max_minutes.value=value.max_minutes??'';
  form.elements.equipment.value=(value.equipment||[]).join(', ');
 }).catch(error=>id('profile-message').textContent=error.message);
 form.onsubmit=async e=>{
  e.preventDefault();const button=form.querySelector('button');button.disabled=true;
  try{
   const values=Object.fromEntries(new FormData(form));
   initial=await moreRequest('/profile',{...initial,portions:values.portions?Number(values.portions):null,
    max_minutes:values.max_minutes?Number(values.max_minutes):null,equipment:values.equipment.split(',').map(x=>x.trim()).filter(Boolean)});
   id('profile-message').textContent='Profil enregistré.';
  }catch(error){id('profile-message').textContent=error.message}finally{button.disabled=false}
 };
 id('account-panel').hidden=false;
 async function loadAccounts(){
  const rows=await moreRequest('/account-list');
  const container=id('account-list');container.replaceChildren();
  if(!rows.length)container.append(moreElement('p','Aucun compte HTTPS configuré. La gestion des comptes reste disponible sur le PC.'));
  for(const row of rows){
   const line=moreElement('p',row.name+' · '+(row.role==='admin'?'Administrateur':'Planificateur')+' ');
   line.append(moreButton('Révoquer les sessions',async e=>{
    const control=e.currentTarget;if(!confirm('Fermer les sessions actives de '+row.name+' ?'))return;
    control.disabled=true;
    try{await moreRequest('/account-revoke',{username:row.name});id('account-message').textContent='Sessions révoquées.'}
    catch(error){id('account-message').textContent=error.message}finally{control.disabled=false}
   }));container.append(line);
  }
 }
 void loadAccounts().catch(error=>id('account-message').textContent=error.message);
 id('account-form').onsubmit=async e=>{
  e.preventDefault();const form=e.currentTarget,button=form.querySelector('button');button.disabled=true;
  const data=Object.fromEntries(new FormData(form));data.reset=!!data.reset;
  try{await moreRequest('/account-set',data);form.reset();await loadAccounts();id('account-message').textContent='Compte enregistré.'}
  catch(error){id('account-message').textContent=error.message}finally{button.disabled=false}
 };
}
id('more-logout').hidden=!accessRights.mobile;
id('more-logout').onclick=async()=>{await moreRequest('/logout',{});location.href='/'};
void showConnection();
"""


def overview(token, admin, mobile):
    rights=json.dumps({"admin":admin,"mobile":mobile})
    return bridge_ui.page("Plus","more",token,OVERVIEW,SCRIPT.replace("RIGHTS_PLACEHOLDER",rights))


def analytical(token, admin, mobile):
    page=analytics_dashboard.PAGE
    content=page[page.index('<section id="settings"'):page.index("<script>")]
    start=page.index("<script>")+len("<script>")
    script=page[start:page.rindex("</script>")]
    left,right=script.index("async function plan(){"),script.index("$('logout').hidden")
    script=script[:left]+script[right:]
    script=script.replace("TOKEN_PLACEHOLDER",json.dumps(token)).replace(
        "RIGHTS_PLACEHOLDER",json.dumps({"admin":admin,"mobile":mobile}))
    return bridge_ui.page("Analytique","more",token,'<h1>Analytique</h1><div class="ui-panel">'+content+'</div>',script)


def login(token):
    source=analytics_dashboard.LOGIN
    form=source[source.index("<form"):source.index("<script>")]
    script=source[source.index("<script>")+len("<script>"):source.index("</script>")]
    content='<h1>Connexion</h1><section class="ui-panel">'+form+'</section>'
    return bridge_ui.page("Connexion","",token,content,script)
