const {chromium}=require('playwright');
const {spawn}=require('node:child_process');
const {once}=require('node:events');
const fs=require('node:fs');
const path=require('node:path');
(async()=>{
 const output=path.resolve(process.argv[2]||'captures');
 const phase=process.argv[3]||'apres';
 fs.mkdirSync(output,{recursive:true});
 const child=spawn('python',['-B',path.join(__dirname,'fixture.py')],{stdio:['pipe','pipe','inherit']});
 const exited=once(child,'exit');let browser;
 try{
  const port=await Promise.race([once(child.stdout,'data').then(([chunk])=>Number(chunk.toString().trim())),
   exited.then(()=>{throw Error('fixture failed')})]);
  browser=await chromium.launch();
  for(const [screen,viewport] of Object.entries({ordinateur:{width:1440,height:900},iphone:{width:390,height:844}})){
   const page=await browser.newPage({viewport});
   const base='http://127.0.0.1:'+port;
   for(const [label,route] of Object.entries({semaine:'/',recettes:'/explorer',calendrier:'/calendar',epicerie:'/shopping',inventaire:'/inventory',cooklang:'/cooklang'})){
    await page.goto(base+route);await page.waitForTimeout(450);
    await page.screenshot({path:path.join(output,screen+'-'+label+'.png')});
   }
   if(phase==='apres'){
    await page.goto(base+'/plus');await page.waitForTimeout(450);
    await page.screenshot({path:path.join(output,screen+'-plus.png')});
   }
   if(screen==='iphone'){
    await page.goto(base+'/');
    let interactions=0;
    if(phase==='avant'){
     const next=await page.evaluate(()=>{
      const d=new Date();d.setDate(d.getDate()+14-d.getDay());
      return [d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
     });
     await page.locator('#plan-start').fill(next);interactions++;
     await page.getByRole('button',{name:'Afficher',exact:true}).click();interactions++;
     await page.locator('.supper-option').last().waitFor();
     const proposalCount=await page.locator('.supper-option').count();
     for(let i=0;i<7;i++){
      await page.locator('.supper-day').nth(i).getByRole('button',{name:'Choisir A',exact:true}).click();interactions++;
      await page.locator('.supper-picked').nth(i).waitFor();
     }
     await page.getByRole('button',{name:'Confirmer la semaine',exact:true}).click();interactions++;
     await page.getByText('Semaine confirmée.',{exact:true}).waitFor();
     console.log(phase+': '+interactions+' interactions; '+proposalCount+' cartes alternatives accessibles en même temps.');
    }else{
     for(let i=0;i<2;i++){await page.getByRole('button',{name:'Semaine suivante',exact:true}).click();interactions++}
     await page.locator('.supper-option').last().waitFor();
     const proposalCount=await page.locator('.supper-option').count();
     for(let i=1;i<=7;i++){
      await page.getByRole('button',{name:'Choisir A',exact:true}).click();interactions++;
      await page.locator('#supper-days button[data-state=chosen]').nth(i-1).waitFor();
     }
     await page.getByRole('button',{name:'Confirmer ma semaine',exact:true}).click();interactions++;
     await page.getByText('Semaine confirmée.',{exact:true}).waitFor();
     console.log(phase+': '+interactions+' interactions; '+proposalCount+' cartes alternatives accessibles en même temps.');
    }
   }
   await page.close();
  }
 }finally{if(browser)await browser.close();child.stdin.end();await exited}
})().catch(error=>{console.error(error);process.exitCode=1});
