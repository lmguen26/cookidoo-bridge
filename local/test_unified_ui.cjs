const {chromium}=require('playwright');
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
  connected=True
  def run(self,action,args):
   if action=="week":
    import local_cookidoo as l
    start=l.sunday_of(dt.date.fromisoformat(args["date"]))
    dates=[(start+dt.timedelta(days=i)).isoformat() for i in range(7)]
    return {"start":dates[0],"end":dates[-1],"complete":True,"days":[{"date":d,"known":True,"entries":[]} for d in dates]}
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
  browser=await chromium.launch();
  const page=await browser.newPage({viewport:{width:390,height:844},acceptDownloads:true});
  await page.route('https://assets.tmecosys.com/synthetic-supper.png',route=>route.fulfill({
   contentType:'image/png',body:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jC5kAAAAASUVORK5CYII=','base64')
  }));
  const errors=[];page.on('pageerror',e=>errors.push(e.message));
  await page.goto('http://127.0.0.1:'+port);
  await page.getByRole('link',{name:'Explorer · Collections · Calendrier'}).click();
  await page.getByText('Semaine lue dans Cookidoo').waitFor();
  await page.getByRole('button',{name:'Importer le plan SQLite'}).click();
  await page.getByRole('button',{name:/Importer \d+ plat\(s\) dans le brouillon/}).click();
  await page.getByText('Import local terminé — aucune écriture Cookidoo.').waitFor();
  assert.ok(await page.locator('.draft-entry').count()>0);
  await page.getByRole('link',{name:'Accueil · Scénarios et analytique'}).click();
  await page.getByRole('heading',{name:'Scénarios',exact:true}).waitFor();
  await page.getByRole('button',{name:'Semaine suivante',exact:true}).click();
  const day=page.locator('.supper-day').first();
  await day.getByRole('button',{name:'Choisir B',exact:true}).waitFor();
  await page.waitForFunction(()=>document.querySelectorAll('.supper-option').length===14);
  const first=day.locator('.supper-option').first();
  const second=day.locator('.supper-option').nth(1);
  const savedTitle=await first.locator('.supper-recipe h4').textContent();
  const link=first.getByRole('link',{name:'Ouvrir dans Cookidoo'});
  await link.waitFor();
  assert.match(await link.getAttribute('href'),/^https:\/\/cookidoo.ca\/(recipes\/recipe|created-recipes)\/fr-CA\//);
  assert.equal(await link.getAttribute('target'),'_blank');
  await first.getByRole('button',{name:'Détails',exact:true}).click();
  await page.locator('#supper-details').getByText(savedTitle,{exact:true}).waitFor();
  await page.getByRole('button',{name:'Fermer la fiche',exact:true}).click();
  const keptTitle=await second.locator('.supper-recipe h4').textContent();
  await day.getByText('30 min au total',{exact:true}).first().waitFor();
  await second.getByRole('button',{name:'Choisir B',exact:true}).click();
  await day.locator('.supper-picked').getByText(keptTitle,{exact:true}).waitFor();
  await day.getByRole('button',{name:'Verrouiller',exact:true}).click();
  await day.getByText('Souper verrouillé',{exact:true}).waitFor();
  await page.locator('#supper-mode').selectOption('discovery');
  await page.getByRole('button',{name:'Régénérer les propositions',exact:true}).click();
  await day.locator('.supper-picked').getByText(keptTitle,{exact:true}).waitFor();
  await page.getByRole('button',{name:'Confirmer la semaine',exact:true}).click();
  await page.getByText('Semaine confirmée.',{exact:true}).waitFor();
  const week=await page.locator('#plan-start').inputValue();
  await page.reload();
  await page.locator('#plan-start').fill(week);
  await page.getByRole('button',{name:'Afficher',exact:true}).click();
  await day.locator('.supper-picked').getByText(keptTitle,{exact:true}).waitFor();
  await page.getByText('Semaine confirmée.',{exact:true}).waitFor();
  const cached=page.locator('.supper-recipe').filter({has:page.getByRole('heading',{name:'Soupe synthétique',exact:true})}).first();
  await cached.scrollIntoViewIfNeeded();
  await cached.locator('img').waitFor({state:'attached'});
  await page.waitForFunction(()=>Array.from(document.querySelectorAll('.supper-recipe img')).some(img=>img.naturalWidth>0));
  await cached.getByRole('button',{name:'Détails',exact:true}).click();
  await page.locator('#supper-details').getByText('Carotte de test · 100 g',{exact:true}).waitFor();
  await page.getByRole('button',{name:'Fermer la fiche',exact:true}).click();

  await page.waitForFunction(()=>document.querySelectorAll('#home-week .kpi').length===7);
  assert.equal(await page.locator('#home-week .kpi').count(),7);
  await page.getByRole('link',{name:'Mes recettes',exact:true}).click();
  await page.locator('#files').setInputFiles({name:'Fixture.cook',mimeType:'text/plain',
   buffer:Buffer.from('---\ntitle: Repas synthétique\nservings: 4\n---\nAjouter @carotte{400%g}.')});
  await page.getByRole('button',{name:'Importer',exact:true}).click();
  await page.getByText('Version 1 importée').waitFor();
  await page.getByRole('button',{name:'Fixture.cook · V1'}).click();
  await page.getByLabel('J’ai vérifié les incertitudes').check();
  const download=page.waitForEvent('download');
  await page.getByRole('button',{name:'Exporter .cook'}).click();
  assert.equal((await download).suggestedFilename(),'Fixture.cook');
  await page.getByRole('button',{name:'Approuver et rendre disponible'}).click();
  await page.getByText('Recette approuvée.').waitFor();
  await page.getByRole('link',{name:'Planification',exact:true}).click();
  await page.getByText('Calendrier SQLite actualisé.').waitFor();
  const today=await page.evaluate(()=>{
   const d=new Date();
   return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')
  });
  await page.locator('[data-day="'+today+'"]').getByRole('button',{name:'Modifier'}).click();
  await page.locator('#side').locator('option').filter({hasText:'Repas synthétique'}).waitFor({state:'attached'});
  await page.locator('#side').selectOption({label:'Repas synthétique'});
  await page.getByRole('button',{name:'Enregistrer',exact:true}).click();
  await page.locator('[data-day="'+today+'"]').getByText('Compléments : Repas synthétique').waitFor();
  await page.getByRole('link',{name:'Inventaire',exact:true}).click();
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
  const product=page.getByText('Carotte — 300 g');
  await product.click();
  const purchase=product.locator('..');
  await purchase.getByLabel('Acheté',{exact:true}).check();
  await purchase.getByRole('button',{name:'Enregistrer',exact:true}).click();
  await page.getByText('✓ Carotte — 300 g').waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  assert.deepEqual(errors,[]);
 }finally{if(browser)await browser.close();proc.stdin.end();const [code]=await exited;assert.equal(code,0)}
}
main().catch(e=>{console.error(e);process.exitCode=1});
