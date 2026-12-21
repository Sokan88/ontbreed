// Browser-level checks of the existing UI; no replacement page, no screenshot/raw DOM export.
// Requires locally installed Playwright/Chromium. Only the existing empty-profile host is authorized.
import fs from 'node:fs';
import crypto from 'node:crypto';
import { chromium } from 'playwright';
const argv=process.argv.slice(2); const arg=(k)=>argv[argv.indexOf(k)+1];
if(!argv.includes('--confirm-isolated-empty-profile')||!argv.includes('--url')||!argv.includes('--out'))throw new Error('isolated empty profile, URL and output required');
const u=new URL(arg('--url'));if(u.protocol!=='http:'||!['127.0.0.1','[::1]'].includes(u.hostname)||!u.port||u.pathname!=='/'||u.search||u.hash||u.username||u.password)throw new Error('loopback origin required');
const secret=process.env.ONTBREED_P7B_TEST_SECRET||'';if(secret.length<32)throw new Error('isolated probe secret required');
const base=u.origin+'/plugin/ontbreed-v2';const sha=(x)=>crypto.createHash('sha256').update(x).digest('hex');
const pre=await fetch(base+'/p7b_host_probe',{method:'POST',headers:{'Content-Type':'application/json','X-P7B-Test-Secret':secret},body:JSON.stringify({name:'ont_find_gene'}),redirect:'error',signal:AbortSignal.timeout(45000)});
const obj=await pre.json();if(!pre.ok||obj.status!=='HOST_TOOL_RETURNED_REVIEW_REQUIRED'||obj.scope!=='EMPTY_PROFILE_NOT_SCIENTIFIC_PARITY')throw new Error('not verified empty profile');
const result={status:'PARTIAL_OR_BLOCKED',scope:'EMPTY_PROFILE_BROWSER_ONLY',scientific_parity:'NOT_TESTED',rows:[],external_requests_blocked:0,public_release:'BLOCKED'};
const browser=await chromium.launch({headless:true});
try{
 const context=await browser.newContext({serviceWorkers:'block',acceptDownloads:false});
 await context.route('**/*',async route=>{const v=new URL(route.request().url());if(v.origin!==u.origin){result.external_requests_blocked++;return route.abort();}return route.continue();});
 for(const path of ['/network_ui','/breeding_ui','/network_ui_decoupled','/breeding_ui_decoupled','/']){
   const page=await context.newPage();const row={path,execution:'NOT_TESTED',errors:0};result.rows.push(row);page.on('pageerror',()=>row.errors++);
   try{
     const res=await page.goto(base+path,{waitUntil:'domcontentloaded',timeout:40000});row.http_status=res?.status();row.content_type=res?.headers()['content-type']?.split(';')[0];
     if(!res?.ok()){row.execution='HTTP_FAILURE';continue;}
     if(path==='/'){row.execution='ROOT_API_RESPONSE_ONLY';try{const data=await res.json();row.root_ok=data.ok===true;}catch{row.root_ok=false;}continue;}
     row.execution='DOCUMENT_LOADED';
     // Selectors grounded in existing breeding_runtime/index_decoupled.html.
     if(path.startsWith('/breeding_ui')){
       await page.locator('#routes button').first().waitFor({state:'visible',timeout:15000});
       row.route_count=await page.locator('#routes button').count();
       const before=await page.locator('#detail').innerText();await page.locator('#routes button').first().click({timeout:15000});
       const after=await page.locator('#detail').innerText();row.route_selection=await page.locator('#routes button.active').count()===1&&after!==before;
       row.detail_sha256=sha(after);row.evidence_sidebar_present=after.includes('科学证据')&&after.includes('育种研究目标');
       row.graph_node_count=await page.locator('#svg .node').count();row.route_highlight_observed=(await page.locator('#svg .node:not(.dim)').count())>0&&row.route_selection;
       if(row.graph_node_count){await page.locator('#svg .node:not(.dim)').first().click({timeout:15000});row.node_selection=(await page.locator('#svg .node.selected').count())>0;row.node_detail_changed=(await page.locator('#detail').innerText())!==after;}
       row.execution='BROWSER_INTERACTIONS_CAPTURED_REVIEW_REQUIRED';
     }else{row.execution='NETWORK_ORIGINAL_DOCUMENT_LOADED_INTERACTION_SELECTORS_NOT_VERIFIED';}
   }catch(e){row.error_type=e.constructor.name;row.execution='BROWSER_CHECK_FAILED_OR_INCOMPLETE';}finally{await page.close();}
 }
 await context.close();
}finally{await browser.close();}
fs.writeFileSync(arg('--out'),JSON.stringify(result,null,2),{flag:'wx'});process.exitCode=2;
