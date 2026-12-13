const {chromium,webkit}=require('playwright');
const assert=require('node:assert/strict');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
async function main(){
 const fixture=String.raw`
import datetime as dt,sys,tempfile,threading
from pathlib import Path
from http.server import ThreadingHTTPServer
sys.path.insert(0,"local")
import unified_bridge as u
import family_memory as m
import family_planner as p
import family_catalog as catalog
with tempfile.TemporaryDirectory() as tmp:
 db=m.initialize(Path(tmp)/"family.sqlite3")
 with m.write(db) as c:
  m.upsert_recipe(c,{"kind":"official","id":"r1","title":"Soupe synthétique"})
  m.upsert_recipe(c,{"kind":"official","id":"r2","title":"Rôti synthétique"})
  m.upsert_recipe(c,{"kind":"created","id":"fixture-created","title":"Ragoût synthétique"})
 catalog.remember_browsed(db,"details",{"recipe":{"kind":"official","id":"r1","title":"Soupe synthétique",
  "source":"cookidoo","image":"https://assets.tmecosys.com/synthetic-supper.png",
  "ingredients":[{"name":"Carotte de test","quantity":100,"unit":"g"}]},"data":{"active_time":600}})
 start=dt.date.today().isoformat()
 r=p.generate(db,start,7)
 p.select_scenario(db,start,7,"continuity",r["revisions"]["continuity"])
 class Fake:
  connected=False
  cookidough=True
  def connect(self,email,password):
   assert email=="fixture@example.invalid" and password=="fixture-only"
   self.connected=True
  def run(self,action,args):
   if action=="week":
    import local_cookidoo as l
    start=l.sunday_of(dt.date.fromisoformat(args["date"]))
    dates=[(start+dt.timedelta(days=i)).isoformat() for i in range(7)]
    return {"start":dates[0],"end":dates[-1],"complete":True,"days":[{"date":d,"known":True,"entries":[]} for d in dates]}
   if action=="cookidough_discover":
    return {"provider":"cookidough","recipes":[{"kind":"official","id":"r2","title":"Rôti synthétique"}]}
   if action=="cookidough_history":
    return {"provider":"cookidough","entries":[{"cooked_at":"2026-12-01","recipe":{"kind":"official","id":"r2","title":"Rôti synthétique"}}]}
   if action=="discover":
    return {"recipes":[{"kind":"official","id":"r2","title":"Rôti synthétique"}]}
   if action=="details":
    title={"r2":"Rôti synthétique","fixture-created":"Ragoût synthétique"}.get(args["id"])
    if title:
     return {"recipe":{"kind":args["kind"],"id":args["id"],"title":title,"source":"cookidoo",
      "ingredients":[{"name":"Oignon de test","quantity":2}]},"data":{"total_time":1800}}
   raise AssertionError("unexpected remote action")
 with ThreadingHTTPServer(("127.0.0.1",0),u.handler(db,Fake(),0,"test")) as server:
  server.RequestHandlerClass=u.handler(db,Fake(),server.server_port,"test")
  print(server.server_port,flush=True)
  threading.Thread(target=lambda:(sys.stdin.read(),server.shutdown()),daemon=True).start()
  server.serve_forever()
`;
 const proc=spawn('python',['-B','-c',fixture],{stdio:['pipe','pipe','inherit']});
 const exited=once(proc,'exit');let browser;
 try{
  const port=await Promise.race([once(proc.stdout,'data').then(([x])=>Number(x.toString().trim())),exited.then(()=>{throw Error('fixture exited')})]);
  browser=await (process.env.BRIDGE_BROWSER==='webkit'?webkit:chromium).launch();
  const page=await browser.newPage({viewport:{width:390,height:844},acceptDownloads:true});
  await page.route('https://assets.tmecosys.com/synthetic-supper.png',route=>route.fulfill({
   contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jC5kAAAAASUVORK5CYII=','base64')
  }));
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  const base='http://127.0.0.1:'+port;
  const nav=page.getByRole('navigation',{name:'Navigation principale'});
  await page.goto(base+'/');
  await page.getByRole('heading',{name:'Ma semaine',exact:true}).waitFor();
  await page.locator('#supper-connection-panel').waitFor({state:'visible'});
  await page.locator('#supper-connection-panel summary').click();
  await page.locator('#supper-connect input[name=email]').fill('fixture@example.invalid');
  await page.locator('#supper-connect input[name=password]').fill('fixture-only');
  await page.locator('#supper-connect button').click();
  await page.getByText('Cookidoo connecté',{exact:true}).waitFor();
  const build=await (await page.request.get(base+'/version')).json();
  assert.equal(build.version,'0.8.3.3');
  assert.match(build.commit,/^[a-f0-9]{40}$/);
  assert.equal(await page.locator('#bridge-version').textContent(),'V'+build.version+' · '+build.commit.slice(0,10));
  assert.ok((await page.title()).includes('V'+build.version));
  assert.equal(await nav.getByRole('link').count(),5);
  await page.goto(base+'/explorer?historique=1');
  await page.getByText('Semaine lue dans Cookidoo').waitFor();
  await page.getByRole('button',{name:'Importer le plan SQLite'}).click();
  await page.getByRole('button',{name:/Importer \d+ plat\(s\) dans le brouillon/}).click();
  await page.getByText('Import local terminé — aucune écriture Cookidoo.').waitFor();
  assert.ok(await page.locator('.draft-entry').count()>0);
  await page.goto(base+'/');
  await page.getByRole('button',{name:'Semaine suivante',exact:true}).click();
  await page.getByRole('button',{name:'Semaine suivante',exact:true}).click();
  const day=page.locator('.ui-supper-day');
  await day.getByRole('button',{name:'Choisir B',exact:true}).waitFor();
  assert.equal(await page.locator('.supper-option').count(),2);
  assert.equal(await page.locator('#supper-days button').count(),7);
  const first=day.locator('.supper-option').first();
  const second=day.locator('.supper-option').nth(1);
  const savedTitle=await first.locator('.supper-recipe h4').textContent();
  const link=first.getByRole('link',{name:'Ouvrir dans Cookidoo'});
  assert.match(await link.getAttribute('href'),/^https:\/\/cookidoo.ca\/(recipes\/recipe|created-recipes)\/fr-CA\//);
  assert.equal(await link.getAttribute('target'),'_blank');
  const open=first.getByRole('button',{name:'Voir la recette',exact:true});
  await open.focus();
  await page.keyboard.press('Enter');
  await page.locator('#bridge-recipe-dialog').getByText(savedTitle,{exact:true}).waitFor();
  await page.keyboard.press('Escape');
  await page.locator('#bridge-recipe-dialog').waitFor({state:'hidden'});
  await page.waitForFunction(()=>document.activeElement?.textContent==='Voir la recette');
  await first.getByRole('button',{name:'Ajouter à ma semaine',exact:true}).first().click();
  await page.locator('#library-plan').waitFor({state:'visible'});
  assert.equal(await page.locator('#library-date').inputValue(),await day.getAttribute('data-supper-day'));
  await page.locator('#library-plan-close').click();
  await page.locator('#library-plan').waitFor({state:'hidden'});
  assert.equal(await page.getByRole('button',{name:'Publier ma sélection dans Cookidoo'}).isDisabled(),true);
  await page.getByRole('link',{name:'Journal de session'}).waitFor();
  const keptTitle=await second.locator('.supper-recipe h4').textContent();
  await day.getByText('30 min au total',{exact:true}).first().waitFor();
  const selectedDay=await day.getAttribute('data-supper-day');
  await second.getByRole('button',{name:'Choisir B',exact:true}).click();
  await page.locator('#supper-days button[data-day="'+selectedDay+'"][data-state=chosen]').waitFor();
  await page.locator('#supper-days button[data-day="'+selectedDay+'"]').click();
  await day.locator('.supper-picked').getByText(keptTitle,{exact:true}).waitFor();
  await day.getByRole('link',{name:'Publication et journal Cookidoo'}).waitFor();
  assert.equal(await day.locator('.supper-option').count(),0);
  await day.getByRole('button',{name:'Voir les alternatives'}).click();
  await day.getByRole('button',{name:'Masquer les alternatives'}).waitFor();
  await day.getByRole('button',{name:'Verrouiller',exact:true}).click();
  await day.getByText('Souper verrouillé',{exact:true}).waitFor();
  await page.locator('#supper-mode').selectOption('discovery');
  await page.getByRole('button',{name:'Régénérer les propositions',exact:true}).click();
  await day.locator('.supper-picked').getByText(keptTitle,{exact:true}).waitFor();
  await page.getByRole('button',{name:'Confirmer ma semaine',exact:true}).click();
  await page.getByText('Semaine confirmée.',{exact:true}).waitFor();
  await page.reload();
  await day.locator('.supper-picked').getByText(keptTitle,{exact:true}).waitFor();
  await page.getByText('Semaine confirmée.',{exact:true}).waitFor();
  await nav.getByRole('link',{name:'Recettes',exact:true}).click();
  const cached=page.locator('.ui-recipe').filter({has:page.getByRole('heading',{name:'Soupe synthétique',exact:true})}).first();
  await cached.scrollIntoViewIfNeeded();
  await cached.locator('img').waitFor({state:'attached'});
  await page.waitForFunction(()=>Array.from(document.querySelectorAll('.ui-recipe img')).some(img=>img.naturalWidth>0));
  const missing=page.locator('.ui-recipe').filter({has:page.getByRole('heading',{name:'Rôti synthétique',exact:true})}).first();
  await missing.locator('.ui-photo-placeholder').waitFor();
  await cached.getByRole('button',{name:'Voir la recette',exact:true}).click();
  await page.locator('#bridge-recipe-dialog').getByText('Carotte de test · 100 g',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Fermer la fiche',exact:true}).click();

  await page.getByRole('button',{name:'Suggestions',exact:true}).click();
  await page.locator('#library-results').getByRole('heading',{name:'Rôti synthétique',exact:true}).waitFor();
  await page.getByRole('button',{name:'Favoris',exact:true}).click();
  await page.locator('#library-results').getByRole('heading',{name:'Rôti synthétique',exact:true}).waitFor();
  await page.getByRole('link',{name:'Recettes personnelles',exact:true}).click();
  await page.getByText('Importer une recette',{exact:true}).click();
  await page.locator('#files').setInputFiles({name:'Fixture.cook',mimeType:'text/plain',
   buffer:Buffer.from('---\ntitle: Repas synthétique\nservings: 4\n---\nAjouter @carotte{400%g}.')});
  await page.getByRole('button',{name:'Importer',exact:true}).click();
  await page.getByText('Version 1 importée').waitFor();
  await page.locator('#versions').getByRole('button',{name:'Voir la recette'}).click();
  await page.getByLabel('J’ai vérifié les incertitudes').check();
  const download=page.waitForEvent('download');
  await page.getByRole('button',{name:'Exporter .cook'}).click();
  assert.equal((await download).suggestedFilename(),'Fixture.cook');
  await page.getByRole('button',{name:'Approuver et rendre disponible'}).click();
  await page.getByText('Recette approuvée.').waitFor();
  await nav.getByRole('link',{name:'Ma semaine',exact:true}).click();
  await page.getByRole('button',{name:'Modifier le repas',exact:true}).click();
  await page.locator('#supper-query').fill('Repas synthétique');
  await page.locator('#supper-search').getByRole('button',{name:'Rechercher',exact:true}).click();
  await page.locator('#supper-search-results').getByRole('button',{name:'Ajouter au souper',exact:true}).click();
  await page.getByRole('button',{name:'Enregistrer le souper',exact:true}).click();
  await page.locator('.supper-picked').getByText('Repas synthétique',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Modifier le repas',exact:true}).click();
  await page.getByRole('button',{name:'Remplacer l’accompagnement',exact:true}).click();
  await page.locator('#supper-query').fill('Repas synthétique');
  await page.locator('#supper-search').getByRole('button',{name:'Rechercher',exact:true}).click();
  await page.locator('#supper-search-results .ui-recipe').filter({hasText:'Repas synthétique'}).getByRole('button',{name:'Remplacer',exact:true}).click();
  await page.getByRole('button',{name:'Enregistrer le souper',exact:true}).click();
  await page.locator('.supper-picked').getByText('Repas synthétique',{exact:true}).waitFor();
  await nav.getByRole('link',{name:'Plus',exact:true}).click();
  await page.getByRole('link',{name:'Comparer avec Cookidoo',exact:true}).click();
  await page.getByText('Calendrier actualisé.').waitFor();
  await page.locator('[data-day] .ui-recipe').filter({hasText:'Repas synthétique'}).first().waitFor();
  await page.getByRole('link',{name:'Inventaire',exact:true}).click();
  await page.getByText('Référentiel des ingrédients',{exact:true}).click();
  const ingredient=page.locator('#ingredient');
  await ingredient.getByLabel('Nom français').fill('Carotte');
  await ingredient.getByLabel('Unité canonique').fill('g');
  await ingredient.getByLabel('Commerce préféré').fill('Maxi');
  await page.getByRole('button',{name:'Enregistrer l’ingrédient'}).click();
  await page.getByText('Ingrédient enregistré.').waitFor();
  const stock=page.locator('#stock');
  await stock.getByLabel('Ingrédient').selectOption({label:'Carotte'});
  await stock.getByLabel('Type').selectOption('frozen');
  await stock.getByLabel('Quantité').fill('100');
  await stock.getByLabel('Unité').fill('g');
  await stock.getByRole('button',{name:'Valider le stock'}).click();
  await page.getByText('Stock validé.').waitFor();
  await page.getByRole('link',{name:'Épicerie',exact:true}).click();
  const product=page.locator('.shopping-row').filter({hasText:'Carotte — 300 g'});
  await product.getByRole('checkbox',{name:'Acheté : Carotte',exact:true}).check();
  await product.locator('[aria-label="Acheté : Carotte"]:checked').waitFor();
  await page.getByText(/^1 \/ [0-9]+ achetés$/).waitFor();
  await page.reload();
  await page.getByRole('checkbox',{name:'Acheté : Carotte',exact:true}).waitFor();
  assert.equal(await page.getByRole('checkbox',{name:'Acheté : Carotte',exact:true}).isChecked(),true);
  const desktop=await browser.newPage({viewport:{width:1440,height:900}});
  desktop.on('pageerror',e=>errors.push(e.message));
  await desktop.goto(base+'/');
  await desktop.getByRole('button',{name:'Générer les scénarios',exact:true}).waitFor();
  await desktop.locator('#scenarios .ui-supper-day').first().waitFor();
  assert.equal(await desktop.locator('#scenarios .ui-supper-day').count(),7);
  const positions=await desktop.locator('#scenarios .ui-supper-day').evaluateAll(nodes=>nodes.map(n=>({x:n.offsetLeft,y:n.offsetTop})));
  assert.equal(new Set(positions.map(p=>p.y)).size,1);
  assert.ok(positions.every((p,i)=>i===0||p.x>positions[i-1].x));
  await desktop.getByText('Cookidoo connecté',{exact:true}).waitFor();
  await desktop.getByRole('button',{name:'Recommandations Cookidough'}).click();
  await desktop.locator('#cookidough-results').getByText('Rôti synthétique · Cookidough').waitFor();
  await desktop.getByRole('button',{name:'Historique cuisiné'}).click();
  await desktop.locator('#cookidough-results').getByText('2026-12-01 · Rôti synthétique').waitFor();
  await desktop.getByRole('button',{name:'Intégrer les suggestions Cookidoo'}).click();
  await desktop.getByText(/suggestion\(s\) ajoutée\(s\) au catalogue/).waitFor();
  await desktop.getByRole('button',{name:'Actualiser Cookidoo'}).click();
  await desktop.getByText('Calendrier Cookidoo relu.',{exact:true}).waitFor();
  assert.equal(await desktop.getByText('Cookidoo · lecture actuelle',{exact:true}).count(),7);
  await desktop.getByRole('button',{name:'Vue journée',exact:true}).click();
  assert.equal(await desktop.locator('#scenarios .ui-supper-day').count(),1);
  await desktop.getByRole('button',{name:'Vue semaine',exact:true}).click();
  assert.equal(await desktop.locator('#scenarios .ui-supper-day').count(),7);
  await desktop.getByRole('button',{name:'Semaine suivante',exact:true}).click();
  await desktop.getByRole('button',{name:'Générer les scénarios',exact:true}).click();
  await desktop.locator('#plan-status').filter({hasText:/Régénération|Aucune nouvelle alternative/}).waitFor();
  assert.equal(await desktop.locator('#scenarios .ui-supper-day').count(),7);
  const date=await desktop.locator('#plan-start').inputValue();
  await Promise.all([desktop.waitForURL('**/calendar?start='+date),desktop.locator('#supper-compare').click()]);
  assert.equal(await desktop.locator('#start').inputValue(),date);
  await desktop.goto(base+'/explorer');
  await desktop.locator('#library-results .ui-recipe').first().waitFor();
  await desktop.getByLabel('Filtrer les résultats',{exact:true}).fill('Rôti');
  assert.equal(await desktop.locator('#library-results .ui-recipe:visible').count(),1);
  await desktop.getByRole('button',{name:'Réinitialiser les filtres'}).click();
  assert.ok(await desktop.locator('#library-results .ui-recipe:visible').count()>=2);
  await desktop.goto(base+'/database');
  await desktop.locator('#db-grid tbody tr').first().waitFor();
  await desktop.locator('#db-q').fill('Soupe synthétique');
  await desktop.locator('#db-filter').getByRole('button',{name:'Appliquer'}).click();
  await desktop.locator('#db-status').filter({hasText:'1 ligne(s)'}).waitFor();
  assert.equal(await desktop.locator('#db-grid tbody tr').count(),1);
  await desktop.close();
  for(const width of [375,390,430,768,1024,1440]){
   await page.setViewportSize({width,height:844});
   for(const route of ['/','/explorer','/shopping','/inventory','/cooklang','/plus','/plus/analytique']){
    await page.goto(base+route);
    assert.ok((await page.locator('#bridge-version').textContent()).includes(build.commit.slice(0,10)),route+' version absente');
    const overflow=await page.evaluate(()=>{
     if(document.documentElement.scrollWidth<=innerWidth)return [];
     return [...document.querySelectorAll('body *')].filter(x=>x.getBoundingClientRect().right>innerWidth+1).slice(0,10)
      .map(x=>[x.tagName,x.id||x.name||x.className,Math.round(x.getBoundingClientRect().right)]);
    });
    assert.deepEqual(overflow,[],route+' déborde à '+width);
   }
  }
  console.log('PASS: navigation V0.8.1, fiches, choix, Cooklang, approvisionnement et six largeurs');
  assert.deepEqual(errors,[]);
 }finally{if(browser)await browser.close();proc.stdin.end();const [code]=await exited;assert.equal(code,0)}
}
main().catch(e=>{console.error(e);process.exitCode=1});
