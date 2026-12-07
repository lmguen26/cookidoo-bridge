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
  const page=await browser.newPage();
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
  assert.deepEqual(errors,[]);
 }finally{if(browser)await browser.close();proc.stdin.end();const [code]=await exited;assert.equal(code,0)}
}
main().catch(e=>{console.error(e);process.exitCode=1});
