import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {mkdtempSync,mkdirSync,writeFileSync,copyFileSync,readFileSync,readdirSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,dirname} from 'node:path';
import {createHash} from 'node:crypto';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {makePrompt,proposal,schemaDigest,bindSession} from '../workbench_runtime/p7b5b2_cycle.mjs';
const root=fileURLToPath(new URL('..',import.meta.url));
const task={task:'T01_SOURCE_SCOPED_MATERIAL_SCREEN',scope:['Prunus persica','PRIVATE_SOURCE','SSC','Brix',2020,'site',null,'observed'],direction:'at_most',threshold:3,lookup_genotype:true};
const headers={'Content-Type':'application/json','X-OntBreeding-Local-Task':'v1','Cookie':'fixture=authenticated'};
const payload={mode:'hybrid-cycle-v2',strategy:'public-first',task,public_topic:'PEACH_SSC'};
const hash=b=>createHash('sha256').update(b).digest('hex');
const toolsList=[{name:'ont_hybrid_task_contract',description:'public contract fixture',parameters:{type:'object'}}];
function writePin(path,obj){writeFileSync(path,JSON.stringify(obj));return hash(readFileSync(path));}
function fakeHost(actions,schemas=toolsList){
 let listener,turn=0,handler,cancelled=0;const prompts=[];
 const sc={follow:async function*(_req,signal){const data=await new Promise((resolve,reject)=>{listener=resolve;signal.addEventListener('abort',()=>reject(Error('aborted')),{once:true});});for(const e of data)yield e;},prompt:async p=>{prompts.push(p.content[0].text);const nonce=p.requestId.replace('obv2-b5b2-','');const action=actions.shift()||'CHECK_GENOTYPE';const t=++turn;const result=JSON.stringify({action,literature_ids:['PMID:12345'],nonce});listener([{type:'event',event:{type:'turn/start',data:{turn:t}}},{type:'event',event:{type:'assistant/message',data:{message:{content:[{type:'text',text:result}]}}}},{type:'event',event:{type:'turn/end',data:{turn:t,reason:{kind:'completed'}}}}]);return {accepted:true};},cancel(){cancelled++;return {accepted:true};}};
 const tools={schemas:()=>schemas,register:()=>()=>{}};const agent={id:'fixture-agent'};
 const ctx={webServer:{register(x){handler=x.handler;return()=>{};}},tools,sessionController:sc,get(k){if(k==='connection')return {requestRejection:({headers:h})=>h.cookie==='fixture=authenticated'?undefined:401};if(k==='agents')return {get:id=>id==='fixture-session'?agent:id==='fixture-feedback-session'?{id:'fixture-feedback-agent'}:undefined};if(k==='tools')return tools;if(k==='sessionController')return sc;},effect(){}};
 return {ctx,prompts,get handler(){return handler},get cancelled(){return cancelled}};
}
async function listen(handler,fn){const server=http.createServer(handler);await new Promise(r=>server.listen(0,'127.0.0.1',r));try{return await fn('http://127.0.0.1:'+server.address().port);}finally{server.closeAllConnections?.();await new Promise(r=>server.close(r));}}
function post(url,p,head=headers){return fetch(url+'/plugin/ontbreed-v2/research',{method:'POST',headers:head,body:JSON.stringify(p)});}
test('public prompt discloses no private task fields; projection exact two booleans only',()=>{const p=makePrompt(null,'PEACH_SSC');assert.match(p,/peach soluble solids/);assert.doesNotMatch(p,/PRIVATE_SOURCE|Brix|2020|Approved limited observation/);assert.throws(()=>makePrompt({has_literal_threshold_candidates:true,source_scope_has_records:false}));assert.throws(()=>makePrompt({has_literal_threshold_candidates:true,source_scope_has_records:true,raw:'secret'}));assert.throws(()=>makePrompt(null,'PRIVATE_TOPIC'));});
test('proposal is strict, fresh nonce required, no new task or path',()=>{const p={nonce:'a',action:'CHECK_GENOTYPE',literature_ids:['PMID:12']};assert.equal(proposal(JSON.stringify(p),'a').action,'CHECK_GENOTYPE');for(const q of [{...p,nonce:'b'},{...p,threshold:0},{...p,action:'RUN_SQL'},{...p,literature_ids:['file:///secret']}])assert.throws(()=>proposal(JSON.stringify(q),'a'));});
test('session pin exact and no fallback to other agent or tools',()=>{const f=fakeHost([]),p={session_id:'fixture-session',agent_id:'fixture-agent',allowed_tools:toolsList.map(x=>x.name),tool_schema_sha256:schemaDigest(toolsList)};assert.ok(bindSession(f.ctx,p));assert.throws(()=>bindSession(f.ctx,{...p,session_id:'other'}));assert.throws(()=>bindSession(f.ctx,{...p,tool_schema_sha256:'a'.repeat(64)}));assert.throws(()=>bindSession(f.ctx,{...p,allowed_tools:[]}));});

test('actual candidate handler + subprocess + synthetic source + simulated DSH session, public and approved boolean feedback',async()=>{
 const tmp=mkdtempSync(join(tmpdir(),'b5b2-fixture-'));const keys=['ONTBREED_B5B_LOCAL_CONFIG','ONTBREED_B5B_LOCAL_CONFIG_SHA256','ONTBREED_B5B2_SESSION_CONFIG','ONTBREED_B5B2_SESSION_SHA256','ONTBREED_B5B2_RELEASE_CONFIG','ONTBREED_B5B2_RELEASE_SHA256'];const old=Object.fromEntries(keys.map(k=>[k,process.env[k]]));
 try{
  const plugin=join(tmp,'plugin');for(const n of ['index.js','package.json','network_runtime/p7r_recovery.mjs','workbench_runtime/p7b5b_dispatch.mjs','workbench_runtime/product_live.mjs','workbench_runtime/p7b5b2_cycle.mjs','engine/p7b5b_orchestrator.py','engine/p7b5b2_cycle.py','scripts/rc29_patch7b_batch5b_worker.py','scripts/rc29_patch7b_batch5b2_worker.py']){mkdirSync(dirname(join(plugin,n)),{recursive:true});copyFileSync(join(root,n),join(plugin,n));}
  copyFileSync(join(root,'engine/p7b5_tasks.py'),join(plugin,'engine','fixture_screen.py'));
  writeFileSync(join(plugin,'engine','p7b5_tasks.py'),`from engine.fixture_screen import FIELDS,screen\ndef run_local(*a,scope,direction,threshold,db=None):\n rows=[('PRIVATE_A','Prunus persica','SSC',2,'Brix',2020,'site',None,'observed','PRIVATE_SOURCE'),('PRIVATE_B','Prunus persica','SSC',4,'Brix',2020,'site',None,'observed','PRIVATE_SOURCE')]\n r=screen(rows,scope,direction,threshold,{'vanderzande':'V','crump':'C','peach':'PRIVATE_SOURCE'})\n if db:r['genotype_candidate_matching']=[{'dataset':'PRIVATE_DATASET','candidate_matches':{'PRIVATE_A':'EXACT_SOURCE_LABEL_CANDIDATE'}}]\n return r\n`);
  const input=join(tmp,'input'),output=join(tmp,'output'),license=join(tmp,'license.json'),db=join(tmp,'fake-db');mkdirSync(input);mkdirSync(output);writeFileSync(license,'{}');writeFileSync(db,'synthetic');
  const grant={schema:'ontbreed.b5b.local-dispatch/1',enabled:true,approved_by:'SYNTHETIC FIXTURE',approval_ref:'TEST ONLY',basis:'synthetic fixture',local_invocation_rights_reviewed:true,resource:'phenotype_apple_bundle',operation:task.task,execution_context:'USER_OPERATED_LOCAL_SUBPROCESS',host_database_mount:false,service_provision:'DENY',redistribute:'DENY',external_model_transfer:'DENY',result_destination:'OPERATOR_PRIVATE_FILE_ONLY',genotype_lookup_allowed:true,genotype_approval_ref:'TEST ONLY',phenotype_source:input,phenotype_license:license,phenotype_pin:hash(readFileSync(license)),db,output_dir:output};
  const grantPath=join(tmp,'grant.json');process.env.ONTBREED_B5B_LOCAL_CONFIG=grantPath;process.env.ONTBREED_B5B_LOCAL_CONFIG_SHA256=writePin(grantPath,grant);
  const policy={schema:'ontbreed.b5b2.session/1',enabled:true,strategy:'public-first',approved_by:'SYNTHETIC FIXTURE',approval_ref:'TEST ONLY',session_id:'fixture-session',agent_id:'fixture-agent',provider_review_ref:'TEST ONLY',isolation_review_ref:'TEST ONLY',dedicated_idle_session_reviewed:true,public_tool_permissions_reviewed:true,tool_schema_sha256:schemaDigest(toolsList),allowed_tools:toolsList.map(x=>x.name),expires_at:'2099-01-01T00:00:00Z'};
  const sessionPath=join(tmp,'session.json');process.env.ONTBREED_B5B2_SESSION_CONFIG=sessionPath;process.env.ONTBREED_B5B2_SESSION_SHA256=writePin(sessionPath,policy);delete process.env.ONTBREED_B5B2_RELEASE_CONFIG;delete process.env.ONTBREED_B5B2_RELEASE_SHA256;
  const actions=['RESEARCH_METHOD','CHECK_GENOTYPE','CHECK_GENOTYPE','CHECK_GENOTYPE'];const f=fakeHost(actions);const mod=await import(pathToFileURL(join(plugin,'index.js')).href);mod.apply(f.ctx,{dataDb:join(tmp,'unmounted'),pythonExe:process.env.ONTBREED_TEST_PYTHON||(process.platform==='win32'?'python':'python3')});
  await listen(f.handler,async url=>{
   let r=await post(url,payload,{'Content-Type':'application/json','X-OntBreeding-Local-Task':'v1'});assert.equal(r.status,403);await r.text();
   r=await post(url,{...payload,public_topic:'CHERRY_FIRMNESS'});assert.equal(r.status,400);await r.text();
   r=await post(url,{mode:'hybrid-session-inspect-v2',session_id:'fixture-session'});const inspection=await r.json();assert.equal(inspection.tool_schema_sha256,schemaDigest(toolsList));assert.equal(inspection.scope_isolation_proven,false);assert.equal(inspection.model_called,false);assert.equal(f.prompts.length,0);
   r=await post(url,{...payload,strategy:'reviewed-feedback'});assert.match(await r.text(),/SESSION_STRATEGY_MISMATCH/);assert.equal(f.prompts.length,0);assert.equal(readdirSync(output).length,0);
   const feedbackPolicy={...policy,strategy:'reviewed-feedback',session_id:'fixture-feedback-session',agent_id:'fixture-feedback-agent'};process.env.ONTBREED_B5B2_SESSION_SHA256=writePin(sessionPath,feedbackPolicy);
   r=await post(url,{...payload,strategy:'reviewed-feedback'});assert.match(await r.text(),/LOCAL_OR_RELEASE_RIGHTS_BLOCKED/);assert.equal(f.prompts.length,0);assert.equal(readdirSync(output).length,0);process.env.ONTBREED_B5B2_SESSION_SHA256=writePin(sessionPath,policy);
   r=await post(url,payload);let t=await r.text();assert.match(t,/PRIVATE_HYBRID_CYCLE_WRITTEN/);assert.equal(f.prompts.length,2);assert.doesNotMatch(f.prompts.join('\n'),/PRIVATE_SOURCE|PRIVATE_A|Brix|Approved limited observation/);assert.doesNotMatch(t,/PRIVATE_A|PRIVATE_SOURCE|PMID:12345/);
   let files=()=>readdirSync(output).map(n=>JSON.parse(readFileSync(join(output,n),'utf8')));let reports=files().filter(x=>x.schema==='ontbreed.b5b2.private-cycle/1');assert.equal(reports.length,1);assert.equal(reports[0].followup,'GENOTYPE_LOOKUP_EXECUTED');assert.equal(reports[0].model_proposals.length,2);
   r=await post(url,{...payload,task:{...task,threshold:1}});assert.match(await r.text(),/PRIVATE_HYBRID_CYCLE_WRITTEN/);assert.ok(files().some(x=>x.followup==='NO_CANDIDATES'));
   process.env.ONTBREED_B5B2_SESSION_SHA256=writePin(sessionPath,feedbackPolicy);
   const release={schema:'ontbreed.b5b2.derivative-release/1',enabled:true,approved_by:'SYNTHETIC FIXTURE',approval_ref:'TEST ONLY',source_terms_ref:'TEST ONLY',derivative_scope_outside_original_deny_reviewed:true,resource:'phenotype_apple_bundle',local_grant_sha256:process.env.ONTBREED_B5B_LOCAL_CONFIG_SHA256,license_sha256:grant.phenotype_pin,exact_task:task,fields:['source_scope_has_records','has_literal_threshold_candidates'],destination_session_policy_sha256:process.env.ONTBREED_B5B2_SESSION_SHA256,purpose:'T01_BOUNDED_METHOD_PLANNING'};
   const rel=join(tmp,'release.json');process.env.ONTBREED_B5B2_RELEASE_CONFIG=rel;process.env.ONTBREED_B5B2_RELEASE_SHA256=writePin(rel,release);
   r=await post(url,{...payload,strategy:'reviewed-feedback'});t=await r.text();assert.match(t,/PRIVATE_HYBRID_CYCLE_WRITTEN/);assert.match(f.prompts.at(-1),/Approved limited observation: \{"source_scope_has_records":true,"has_literal_threshold_candidates":true\}/);assert.doesNotMatch(f.prompts.at(-1),/PRIVATE_SOURCE|PRIVATE_A|Brix|PRIVATE_DATASET/);assert.doesNotMatch(t,/PRIVATE_A|has_literal_threshold_candidates|PMID:12345/);
   const n=f.prompts.length;r=await post(url,{...payload,strategy:'reviewed-feedback',task:{...task,threshold:1}});assert.match(await r.text(),/LOCAL_OR_RELEASE_RIGHTS_BLOCKED/);assert.equal(f.prompts.length,n);
   writeFileSync(sessionPath,'{}');r=await post(url,payload);assert.match(await r.text(),/POLICY_PIN_MISMATCH/);assert.equal(f.prompts.length,n);
  });
 }finally{for(const k of keys){if(old[k]===undefined)delete process.env[k];else process.env[k]=old[k];}rmSync(tmp,{recursive:true,force:true});}
});
