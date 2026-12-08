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
with tempfile.TemporaryDirectory() as tmp:
 db=m.initialize(Path(tmp)/"family.sqlite3")
 with m.write(db) as c:m.upsert_recipe(c,{"kind":"official","id":"r1","title":"Soupe synthétique"})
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
  await page.getByLabel('Acheté',{exact:true}).check();
  await page.getByRole('button',{name:'Enregistrer',exact:true}).click();
  await page.getByText('✓ Carotte — 300 g').waitFor();
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
  assert.deepEqual(errors,[]);
 }finally{if(browser)await browser.close();proc.stdin.end();const [code]=await exited;assert.equal(code,0)}
}
main().catch(e=>{console.error(e);process.exitCode=1});
