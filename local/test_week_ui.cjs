const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
(async()=>{
 const html=execFileSync('python',['-c','import sys;sys.path.insert(0,"local");from local_cookidoo import PAGE;print(PAGE.replace("TOKEN_PLACEHOLDER",chr(34)+"test"+chr(34)))'],{encoding:'utf8'});
 const browser=await chromium.launch({headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1440,height:900}});
 const errors=[];page.on('pageerror',e=>errors.push(e.message));
 let respond;
 const gate=new Promise(resolve=>respond=resolve);
 let calls=0;
 await page.route('http://127.0.0.1:8765/**',async route=>{
  if(route.request().method()==='GET')return route.fulfill({contentType:'text/html',body:html});
  calls++;
  if(calls===1)await gate;
  return route.fulfill({status:500,contentType:'application/json',body:JSON.stringify({error:'Test API indisponible'})});
 });
 await page.goto('http://127.0.0.1:8765/');
 await page.locator('.week-grid .week-day').last().waitFor();
 assert.equal(await page.locator('.week-day').count(),7);
 const dates=await page.locator('.week-day').evaluateAll(xs=>xs.map(x=>x.dataset.date));
 assert.equal(new Date(dates[0]+'T12:00:00').getDay(),0);
 assert.equal(new Date(dates[6]+'T12:00:00').getDay(),6);
 assert.equal(await page.locator('.week-grid').evaluate(x=>getComputedStyle(x).gridTemplateColumns.split(' ').length),7);
 respond();
 await page.getByText('Lecture impossible : Test API indisponible').waitFor();
 assert.equal(await page.locator('.week-day').count(),7);
 await page.getByRole('button',{name:'Semaine suivante →'}).click();
 await page.getByText('Lecture impossible : Test API indisponible').waitFor();
 assert.equal(await page.locator('.week-day').count(),7);
 assert.notEqual(await page.locator('.week-day').first().getAttribute('data-date'),dates[0]);
 await page.getByRole('button',{name:'Ma semaine',exact:true}).click();
 await page.getByText('Lecture impossible : Test API indisponible').waitFor();
 assert.equal(await page.locator('.week-day').first().getAttribute('data-date'),dates[0]);
 assert.deepEqual(errors,[]);
 console.log('PASS: seven columns, Sunday anchor, immediate view, API failure, navigation, current week');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
