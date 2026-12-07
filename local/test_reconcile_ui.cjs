const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
(async()=>{
const html=execFileSync('python',['-c','import sys;sys.path.insert(0,"local");from local_cookidoo import PAGE;print(PAGE.replace("TOKEN_PLACEHOLDER",chr(34)+"test"+chr(34)))'],{encoding:'utf8'});
const browser=await chromium.launch();
try{
const page=await browser.newPage({viewport:{width:1440,height:900}}),errors=[],mutations=[];
page.on('pageerror',e=>errors.push(e.message));
const iso=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
const date=n=>{const d=new Date();d.setDate(d.getDate()+n);return iso(d)};
const recipe={id:'r1',kind:'official',name:'Recette test',minutes:20},day=date(0),later=date(8);
const remote=new Map([[day,[{...recipe,title:recipe.name}]], [later,[]]]);
await page.addInitScript(({recipe,day,later})=>{if(!localStorage.getItem('cookidoo-bridge-draft-v1'))localStorage.setItem('cookidoo-bridge-draft-v1',JSON.stringify({version:1,selected:[recipe],draft:[[day,recipe],[later,recipe]],locks:[day],sync:[[day+'|official:r1',{status:'verified'}]]}))},{recipe,day,later});
let pending='';
const snapshot=d=>({date:d,known:true,entries:remote.get(d)||[]});
await page.route('http://127.0.0.1:8766/**',async route=>{
const req=route.request();if(req.method()==='GET')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
const action=new URL(req.url()).pathname.split('/').pop(),args=req.postDataJSON();let body={};
if(action==='week'){const start=new Date(args.date+'T12:00:00');start.setDate(start.getDate()-start.getDay());const days=Array.from({length:7},(_,i)=>{const d=new Date(start);d.setDate(d.getDate()+i);return snapshot(iso(d))});body={start:days[0].date,end:days[6].date,days,complete:true}}
else if(action==='calendar_compare')body={days:args.dates.map(snapshot)};
else if(action==='calendar_preview'){pending=args.date;body={date:pending,status:(remote.get(pending)||[]).length?'already_present':'ready',confirmation:'token'}}
else if(action==='calendar_confirm'){mutations.push(pending);remote.set(pending,[{...recipe,title:recipe.name}]);body={status:'verified',date:pending}}
return route.fulfill({contentType:'application/json',body:JSON.stringify(body)});
});
await page.goto('http://127.0.0.1:8766/');await page.getByText('Semaine lue dans Cookidoo').waitFor();
await page.getByRole('button',{name:'Comparer toutes les dates'}).click();await page.getByText('1 / 2 recettes présentes dans Cookidoo.',{exact:true}).waitFor();
assert.deepEqual(mutations,[]);
await page.locator('#calendarPanel').getByRole('button',{name:'Fermer'}).click();
await page.getByRole('button',{name:'Synchroniser toutes les dates'}).click();await page.getByRole('button',{name:'Confirmer la synchronisation (2)'}).click();await page.getByText('Synchronisation terminée',{exact:true}).waitFor();
assert.deepEqual(mutations,[later]);
await page.getByRole('button',{name:'Synchroniser toutes les dates'}).click();await page.getByRole('button',{name:'Confirmer la synchronisation (2)'}).click();await page.getByText('Synchronisation terminée',{exact:true}).waitFor();
assert.deepEqual(mutations,[later]);
remote.set(day,[]);
await page.getByRole('button',{name:'Comparer cette semaine'}).click();await page.getByText('0 / 1 recettes présentes dans Cookidoo.',{exact:true}).waitFor();
await page.locator('#calendarPanel').getByRole('button',{name:'Fermer'}).click();
await page.getByRole('button',{name:'Synchroniser cette semaine'}).click();await page.getByRole('button',{name:'Confirmer la synchronisation (1)'}).click();await page.getByText('Synchronisation terminée',{exact:true}).waitFor();
assert.deepEqual(mutations,[later]);
await page.getByRole('button',{name:'Réautoriser l’ajout'}).click();await page.getByRole('button',{name:'Autoriser un nouvel ajout'}).click();
assert.deepEqual(mutations,[later]);
await page.getByRole('button',{name:'Synchroniser cette semaine'}).click();await page.getByRole('button',{name:'Confirmer la synchronisation (1)'}).click();await page.getByText('Synchronisation terminée',{exact:true}).waitFor();
assert.deepEqual(mutations,[later,day]);
assert.deepEqual(errors,[]);
console.log('PASS: read-only comparison, multiweek, idempotent resync, external removal, explicit reauthorization');
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
