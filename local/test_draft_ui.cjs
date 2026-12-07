const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
(async()=>{
const html=execFileSync('python',['-c','import sys;sys.path.insert(0,"local");from local_cookidoo import PAGE;print(PAGE.replace("TOKEN_PLACEHOLDER",chr(34)+"test"+chr(34)))'],{encoding:'utf8'});
const browser=await chromium.launch();
try{
const page=await browser.newPage({viewport:{width:1440,height:900}});
const errors=[],writes=[];page.on('pageerror',e=>errors.push(e.message));
await page.route('http://127.0.0.1:8766/**',async route=>{
const request=route.request();
if(request.method()==='GET')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
const action=new URL(request.url()).pathname.split('/').pop(),args=request.postDataJSON();
let body={};
if(action==='week'){
 const start=new Date(args.date+'T12:00:00');start.setDate(start.getDate()-start.getDay());
 const days=Array.from({length:7},(_,i)=>{const d=new Date(start);d.setDate(d.getDate()+i);return {date:d.toISOString().slice(0,10),known:i!==0,entries:i===1?[{id:'r999',kind:'official',title:'Recette existante'}]:[]}});
 body={start:days[0].date,end:days[6].date,days,complete:true};
}else if(action==='search')body={recipes:[{id:'r1',name:'Recette test A',minutes:20},{id:'r2',name:'Recette test B',minutes:25}],data:{}};
else if(action==='details')body={recipe:{title:'Test',ingredients:[],nutrition:null},data:{}};
else if(action.startsWith('calendar_')){writes.push(action);body={status:'ready',date:args.date,title:'Recette test A',entries:[],confirmation:'test'};}
return route.fulfill({contentType:'application/json',body:JSON.stringify(body)});
});
await page.goto('http://127.0.0.1:8766/');
await page.getByText('Semaine lue dans Cookidoo').waitFor();
await page.locator('#q').fill('test');
await page.getByRole('button',{name:'Rechercher sur Cookidoo'}).click();
await page.locator('article').filter({hasText:'Recette test A'}).getByRole('button',{name:'Ajouter à ma semaine'}).click();
await page.getByText('Semaine lue dans Cookidoo').waitFor();
const day=page.locator('.week-day.today');
await day.getByRole('button',{name:'+ Ajouter ici',exact:true}).click();
await day.getByText('Recette test A',{exact:true}).waitFor();
await day.getByRole('button',{name:'Verrouiller',exact:true}).click();
assert.equal(await day.getByRole('button',{name:'Retirer du brouillon'}).isDisabled(),true);
assert.equal(writes.length,0);
await page.reload();
await page.getByText('Semaine lue dans Cookidoo').waitFor();
await day.getByText('Recette test A',{exact:true}).waitFor();
assert.equal(await day.getByRole('button',{name:'Synchroniser vers Cookidoo'}).isEnabled(),true);
await day.getByRole('button',{name:'Synchroniser vers Cookidoo'}).click();
await page.getByRole('button',{name:'Confirmer l’ajout à Cookidoo'}).waitFor();
assert.deepEqual(writes,['calendar_preview']);
await page.locator('#calendarPanel').getByRole('button',{name:'Fermer'}).click();
await day.getByRole('button',{name:'Déverrouiller'}).click();
await day.getByRole('button',{name:'Retirer du brouillon'}).click();
assert.equal(await day.locator('.draft-entry').count(),0);
assert.deepEqual(writes,['calendar_preview']);
assert.deepEqual(errors,[]);
console.log('PASS: direct selection, local placement, lock, reload persistence, removal, no writes');
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
