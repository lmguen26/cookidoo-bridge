const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
(async()=>{
const html=execFileSync('python',['-c','import sys;sys.path.insert(0,"local");from local_cookidoo import PAGE;print(PAGE.replace("TOKEN_PLACEHOLDER",chr(34)+"test"+chr(34)))'],{encoding:'utf8'});
const browser=await chromium.launch();
try{
const page=await browser.newPage({viewport:{width:1440,height:900}}),calls=[],errors=[];
page.on('pageerror',e=>errors.push(e.message));
const today=new Date();const date=n=>{const d=new Date(today);d.setDate(d.getDate()+n);return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-')};
const r={id:'r1',kind:'official',name:'Recette test',minutes:20};
await page.addInitScript(({r,d1,d2})=>{if(!localStorage.getItem('cookidoo-bridge-draft-v1'))localStorage.setItem('cookidoo-bridge-draft-v1',JSON.stringify({version:1,selected:[r],draft:[[d1,r],[d2,r]],locks:[]}))},{r,d1:date(0),d2:date(8)});
let pendingDate='';
await page.route('http://127.0.0.1:8766/**',async route=>{
const req=route.request();if(req.method()==='GET')return route.fulfill({contentType:'text/html; charset=utf-8',body:html});
const action=new URL(req.url()).pathname.split('/').pop(),args=req.postDataJSON();let body={};
if(action==='week'){const start=new Date(args.date+'T12:00:00');start.setDate(start.getDate()-start.getDay());const days=Array.from({length:7},(_,i)=>{const d=new Date(start);d.setDate(d.getDate()+i);return {date:[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-'),known:true,entries:[]}});body={start:days[0].date,end:days[6].date,days,complete:true}}
else if(action==='calendar_preview'){calls.push([action,args.date]);pendingDate=args.date;body=args.date===date(0)?{status:'ready',confirmation:'test',title:r.name,date:args.date}:{status:'blocked',reason:'Date absente',date:args.date}}
else if(action==='calendar_confirm'){calls.push([action,pendingDate]);body={status:'verified',date:pendingDate,title:r.name}}
return route.fulfill({contentType:'application/json',body:JSON.stringify(body)});
});
await page.goto('http://127.0.0.1:8766/');
await page.getByText('Semaine lue dans Cookidoo').waitFor();
await page.getByRole('button',{name:'Synchroniser cette semaine'}).click();
await page.getByRole('button',{name:'Confirmer la synchronisation (1)',exact:true}).waitFor();
assert.equal(calls.length,0);
await page.getByRole('button',{name:'Annuler',exact:true}).click();
await page.getByRole('button',{name:'Synchroniser toutes les dates'}).click();
await page.getByRole('button',{name:'Confirmer la synchronisation (2)',exact:true}).click();
await page.getByText('Synchronisation terminée',{exact:true}).waitFor();
assert.deepEqual(calls,[['calendar_preview',date(0)],['calendar_confirm',date(0)],['calendar_preview',date(8)]]);
await page.locator('#journalRows').getByText(/Date absente/).waitFor();
await page.reload();await page.getByText('Semaine lue dans Cookidoo').waitFor();await page.locator('#syncJournal summary').click();await page.locator('#journalRows').getByText(/Date absente/).waitFor();
assert.deepEqual(errors,[]);
console.log('PASS: week scope, multiweek scope, explicit confirmation, partial result, persistent log');
}finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
