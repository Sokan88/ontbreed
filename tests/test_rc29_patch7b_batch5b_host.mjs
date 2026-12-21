// Node test runner; fake auth ONLY in tests, actual plugin handler and actual HTTP sockets.
import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {mkdtempSync,mkdirSync,writeFileSync,copyFileSync,readFileSync,readdirSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {createHash} from 'node:crypto';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {apply} from '../index.js';
import {validateTask,localGate,contractTool,planValidationTool} from '../workbench_runtime/p7b5b_dispatch.mjs';
const root=fileURLToPath(new URL('..',import.meta.url));
const task={task:'T01_SOURCE_SCOPED_MATERIAL_SCREEN',scope:['Prunus persica','P','SSC','Brix',2020,'site',null,'observed'],direction:'at_most',threshold:3,lookup_genotype:false};
const payload={mode:'local-task-v1',task};
const headers={'Content-Type':'application/json','X-OntBreeding-Local-Task':'v1','Cookie':'fixture=authenticated'};
function req(h={}){return {method:'POST',socket:{remoteAddress:'127.0.0.1'},headers:{host:'127.0.0.1:1234','content-type':'application/json','x-ontbreeding-local-task':'v1',...h}};}
async function listen(handler,fn){const server=http.createServer(handler);await new Promise(r=>server.listen(0,'127.0.0.1',r));try{return await fn('http://127.0.0.1:'+server.address().port);}finally{server.closeAllConnections?.();await new Promise(r=>server.close(r));}}
function envConfig(path,pin){const keys=['ONTBREED_B5B_LOCAL_CONFIG','ONTBREED_B5B_LOCAL_CONFIG_SHA256'];const old=keys.map(k=>process.env[k]);if(path){process.env[keys[0]]=path;process.env[keys[1]]=pin;}else for(const k of keys)delete process.env[k];return()=>keys.forEach((k,i)=>{if(old[i]===undefined)delete process.env[k];else process.env[k]=old[i];});}
function post(url,p,head=headers){return fetch(url+'/plugin/ontbreed-v2/research',{method:'POST',headers:head,body:JSON.stringify(p)});}
test('strict task structure and no arbitrary paths or mixed species',()=>{assert.equal(validateTask(task),true);for(const t of [{...task,db:'secret'},{...task,scope:['apple']},{...task,threshold:null},{...task,lookup_genotype:'yes'}])assert.equal(validateTask(t),false);});
test('authenticated desktop may omit Referer; spoofed and remote/cross-site denied',()=>{assert.equal(localGate(req(),true),true);assert.equal(localGate(req(),false),false);for(const h of [{origin:'https://evil.test'},{'sec-fetch-site':'cross-site'},{'x-forwarded-proto':'https'},{referer:'dsh-app://evil/'},{host:'evil.test'}])assert.equal(localGate(req(h),true),false);assert.equal(localGate({...req(),method:'GET'},true),false);assert.equal(localGate({...req(),socket:{remoteAddress:'1.2.3.4'}},true),false);});
test('Agent tools disclose only static plan schema and structural validation',async()=>{const c=await contractTool().execute({});assert.equal(c.model_access,'static contract only; no private results');const v=await planValidationTool().execute(task);assert.deepEqual(v,{structurally_valid:true,scope_exists:'NOT_CHECKED',scientific_validity:'NOT_CHECKED',local_execution:'NOT_RUN',requires_operator_dispatch:true,private_data_read:false});assert.equal(await planValidationTool().execute({...task,scope:[]}).then(x=>x.structurally_valid),false);});
test('actual index.js handler: local route and tools registered, no fallback to session Agent',async()=>{
 let handler,agentCalls=0;const registered=[];const sc={prompt(){agentCalls++;throw Error('unexpected');}};const tools={register(d){registered.push(d);return()=>{};}};
 const ctx={webServer:{register(x){handler=x.handler;return()=>{};}},tools,sessionController:sc,get(k){if(k==='connection')return{requestRejection:({headers:h})=>h.cookie==='fixture=authenticated'?undefined:401};if(k==='tools')return tools;if(k==='sessionController')return sc;},effect(){}};
 const restore=envConfig();try{
 apply(ctx,{dataDb:join(tmpdir(),'nonexistent-b5b-db'),pythonExe:process.env.ONTBREED_TEST_PYTHON||'python3'});
 assert.ok(registered.some(x=>x.name==='ont_hybrid_task_contract'));assert.ok(registered.some(x=>x.name==='ont_hybrid_validate_t01_plan'));
 await listen((q,r)=>handler(q,r),async url=>{
   let r=await post(url,payload,{'Content-Type':'application/json','X-OntBreeding-Local-Task':'v1'});assert.equal(r.status,403);await r.text();
   r=await post(url,{mode:'local-task-v1',task:{...task,source:'secret'}});assert.equal(r.status,400);await r.text();
   r=await post(url,{question:JSON.stringify(task)});assert.equal(r.status,400);await r.text();
   r=await post(url,{mode:'unknown',task});assert.equal(r.status,400);await r.text();
   r=await post(url,payload);assert.equal(r.status,200);assert.match(await r.text(),/LOCAL_INVOCATION_RIGHTS_BLOCKED/);assert.equal(agentCalls,0);
 });}finally{restore();}
});
test('real HTTP dispatch -> actual one-shot worker -> actual T01 screen (synthetic provider only)',async()=>{
 const tmp=mkdtempSync(join(tmpdir(),'b5b-fixture-'));let restore;
 try{
   const plugin=join(tmp,'plugin');for(const d of ['workbench_runtime','engine','scripts'])mkdirSync(join(plugin,d),{recursive:true});
   for(const f of ['workbench_runtime/p7b5b_dispatch.mjs','workbench_runtime/product_live.mjs','engine/p7b5b_orchestrator.py','scripts/rc29_patch7b_batch5b_worker.py'])copyFileSync(join(root,f),join(plugin,f));
   copyFileSync(join(root,'engine/p7b5_tasks.py'),join(plugin,'engine','fixture_screen.py'));
   // Test-only provider: actual pinned 5A screen algorithm, synthetic rows; no real source gate exercised here.
   writeFileSync(join(plugin,'engine','p7b5_tasks.py'),`from engine.fixture_screen import FIELDS,screen\ndef run_local(*a,scope,direction,threshold,db=None):\n rows=[('PRIVATE_A','Prunus persica','SSC',2,'Brix',2020,'site',None,'observed','P'),('PRIVATE_B','Prunus persica','SSC',4,'Brix',2020,'site',None,'observed','P')]\n return screen(rows,scope,direction,threshold,{'vanderzande':'V','crump':'C','peach':'P'})\n`);
   const input=join(tmp,'input'),output=join(tmp,'output'),license=join(tmp,'license.json');mkdirSync(input);mkdirSync(output);writeFileSync(license,'{}');
   const grant={schema:'ontbreed.b5b.local-dispatch/1',enabled:true,approved_by:'SYNTHETIC FIXTURE',approval_ref:'TEST ONLY',basis:'Synthetic fixture, no real permission',local_invocation_rights_reviewed:true,resource:'phenotype_apple_bundle',operation:task.task,execution_context:'USER_OPERATED_LOCAL_SUBPROCESS',host_database_mount:false,service_provision:'DENY',redistribute:'DENY',external_model_transfer:'DENY',result_destination:'OPERATOR_PRIVATE_FILE_ONLY',genotype_lookup_allowed:false,genotype_approval_ref:null,phenotype_source:input,phenotype_license:license,phenotype_pin:'a'.repeat(64),db:null,output_dir:output};
   const config=join(tmp,'grant.json'),bytes=JSON.stringify(grant);writeFileSync(config,bytes);restore=envConfig(config,createHash('sha256').update(bytes).digest('hex'));
   const mod=await import(pathToFileURL(join(plugin,'workbench_runtime','p7b5b_dispatch.mjs')).href);
   await listen(async(q,r)=>{let b='';for await(const c of q)b+=c;await mod.dispatchLocal(q,r,JSON.parse(b),q.headers.cookie==='fixture=authenticated',process.env.ONTBREED_TEST_PYTHON||(process.platform==='win32'?'python':'python3'));},async url=>{
      let r=await post(url,payload);let t=await r.text();assert.match(t,/PRIVATE_RESULT_WRITTEN/);assert.doesNotMatch(t,/PRIVATE_A|PRIVATE_B|source_value|candidate_count|Brix/);let f=readdirSync(output);assert.equal(f.length,1);let privateResult=JSON.parse(readFileSync(join(output,f[0]),'utf8'));assert.equal(privateResult.result.candidates[0].accession,'PRIVATE_A');assert.equal(privateResult.decision.next_action,'REQUEST_GENOTYPE_ROSTER_CHECK');
      // Tighter threshold changes the actual private computation and decision.
      r=await post(url,{...payload,task:{...task,threshold:1}});t=await r.text();assert.match(t,/PRIVATE_RESULT_WRITTEN/);assert.doesNotMatch(t,/NO_SOURCE_THRESHOLD_CANDIDATES|PRIVATE_A|candidate_count/);f=readdirSync(output);assert.equal(f.length,2);assert.ok(f.map(x=>JSON.parse(readFileSync(join(output,x),'utf8'))).some(x=>x.decision.state==='NO_SOURCE_THRESHOLD_CANDIDATES'&&x.result.candidates.length===0));
      writeFileSync(config,JSON.stringify({...grant,enabled:false}));r=await post(url,payload);t=await r.text();assert.match(t,/LOCAL_INVOCATION_RIGHTS_BLOCKED/);assert.equal(readdirSync(output).length,2);
   });
 }finally{restore?.();rmSync(tmp,{recursive:true,force:true});}
});
test('existing ResearchLive adopts only a single proposed plan, without auto execution',async()=>{
 const {runInNewContext}=await import('node:vm');const src=readFileSync(join(root,'client.js'),'utf8');const a=src.indexOf('// B5B_PLAN_EXTRACT_BEGIN'),b=src.indexOf('// B5B_PLAN_EXTRACT_END');assert.ok(a>=0&&b>a);
 const f=runInNewContext(src.slice(a,b)+'\nextractT01Plan');assert.equal(f(JSON.stringify(task)).task,task.task);assert.equal(f('plan\n```json\n'+JSON.stringify(task)+'\n```').task,task.task);assert.equal(f('```json\n'+JSON.stringify(task)+'\n```\n```json\n'+JSON.stringify(task)+'\n```'),null);assert.equal(f(JSON.stringify({...task,threshold:null})),null);assert.equal(f(JSON.stringify({...task,db:'private'})),null);
 const section=src.slice(src.indexOf('function ResearchLive(props)'),src.indexOf('// P0-B: scientific data workspace',src.indexOf('function ResearchLive(props)')));assert.match(section,/payload = \{ mode: 'local-task-v1', task: JSON.parse\(text\) \}/);assert.match(section,/function adoptPlan\(\).*setLocalMode\(true\).*setQ\(JSON.stringify\(proposedPlan/);
});
