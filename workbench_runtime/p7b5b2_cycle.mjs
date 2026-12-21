import { rememberCompleted } from './product_live.mjs';
// Existing DSH sessionController, no new agent or provider client. Candidate only.
import {spawn} from 'node:child_process';
import {createHash,randomUUID} from 'node:crypto';
import {readFileSync,lstatSync,realpathSync} from 'node:fs';
import {isAbsolute,dirname,relative,sep} from 'node:path';
import {fileURLToPath} from 'node:url';
import {localGate,validateTask} from './p7b5b_dispatch.mjs';
const WORKER=fileURLToPath(new URL('../scripts/rc29_patch7b_batch5b2_worker.py',import.meta.url));
const ROOT=fileURLToPath(new URL('..',import.meta.url));
const strictPublic=()=>process.env.ONTBREED_B5B3_PUBLIC_RESEARCH==='1';
const ENV=['ONTBREED_B5B_LOCAL_CONFIG','ONTBREED_B5B_LOCAL_CONFIG_SHA256','ONTBREED_B5B2_SESSION_CONFIG','ONTBREED_B5B2_SESSION_SHA256','ONTBREED_B5B2_RELEASE_CONFIG','ONTBREED_B5B2_RELEASE_SHA256'];
const allowedOS=new Set(['PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','TEMP','TMP','TMPDIR','USERPROFILE','HOME','LOCALAPPDATA','APPDATA','LANG','LC_ALL','LC_CTYPE','SYSTEMDRIVE','HOMEDRIVE','HOMEPATH']);
const exact=(o,ks)=>o&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).length===ks.length&&ks.every(k=>Object.hasOwn(o,k));
const hash=b=>createHash('sha256').update(b).digest('hex');
const canonical=v=>Array.isArray(v)?v.map(canonical):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonical(v[k])])):v;
export const schemaDigest=schemas=>hash(JSON.stringify(canonical([...schemas].sort((a,b)=>a.name.localeCompare(b.name)))));
const jobId=()=>randomUUID().replace(/-/g,'');
const fail=code=>{throw new Error(code);};
function configBytes(path,pin){
 if(typeof path!=='string'||!isAbsolute(path)||!/^[a-f0-9]{64}$/.test(pin||''))fail('REVIEWED_POLICY_REQUIRED');
 for(let p=path;;p=dirname(p)){if(lstatSync(p).isSymbolicLink())fail('LINKED_POLICY');if(dirname(p)===p)break;}
 const r=relative(realpathSync(ROOT),realpathSync(path));if(!r||(!r.startsWith('..'+sep)&&r!=='..'&&!isAbsolute(r)))fail('POLICY_INSIDE_PLUGIN');
 if(!lstatSync(path).isFile()||lstatSync(path).size>32768)fail('POLICY_INVALID');
 const raw=readFileSync(path);if(hash(raw)!==pin)fail('POLICY_PIN_MISMATCH');return raw;
}
export function sessionPolicy(env){
 const p=JSON.parse(configBytes(env.ONTBREED_B5B2_SESSION_CONFIG,env.ONTBREED_B5B2_SESSION_SHA256).toString('utf8').replace(/^\uFEFF/,''));
 const keys=['schema','enabled','strategy','approved_by','approval_ref','session_id','agent_id','provider_review_ref','isolation_review_ref','dedicated_idle_session_reviewed','public_tool_permissions_reviewed','tool_schema_sha256','allowed_tools','expires_at'];
 if(!exact(p,keys)||p.schema!=='ontbreed.b5b2.session/1'||p.enabled!==true||!['public-first','reviewed-feedback'].includes(p.strategy)||p.dedicated_idle_session_reviewed!==true||p.public_tool_permissions_reviewed!==true||!['approved_by','approval_ref','session_id','agent_id','provider_review_ref','isolation_review_ref'].every(k=>typeof p[k]==='string'&&p[k].trim()&&p[k].length<=4096)||!/^[a-f0-9]{64}$/.test(p.tool_schema_sha256)||!Array.isArray(p.allowed_tools)||p.allowed_tools.length>20||new Set(p.allowed_tools).size!==p.allowed_tools.length||p.allowed_tools.some(n=>typeof n!=='string'||!/^[A-Za-z0-9_.:-]{1,160}$/.test(n))||!Number.isFinite(Date.parse(p.expires_at))||Date.parse(p.expires_at)<=Date.now())fail('SESSION_REVIEW_INVALID');
 // This is a restrictive denylist in addition to reviewed exact schema pin, not an isolation proof.
 if(strictPublic()&&(p.strategy!=='public-first'||p.allowed_tools.length!==1||p.allowed_tools[0]!=='ont_public_literature_search'))fail('PUBLIC_PRESET_EXACT_ALLOWLIST_REQUIRED');
 if(p.allowed_tools.some(n=>/^(?:ont_)(?!hybrid_task_contract$|hybrid_validate_t01_plan$|public_literature_search$)/.test(n)||/(?:shell|terminal|exec|filesystem|file_read|read_file|write_file|local_file|workspace|computer|browser_control|memory)/i.test(n)))fail('UNSAFE_SESSION_TOOL');
 return p;
}
export function bindSession(ctx,p){
 // No fallback to current initiator or arbitrary first agent.
 const agents=ctx.get?.('agents'),tools=ctx.get?.('tools'),sc=ctx.get?.('sessionController')||ctx.sessionController;
 const agent=agents?.get?.(p.session_id);
 if(!agent||String(agent.id)!==p.agent_id||typeof tools?.schemas!=='function'||typeof sc?.prompt!=='function'||typeof sc?.follow!=='function'||typeof sc?.cancel!=='function')fail('REVIEWED_SESSION_INTERFACE_UNAVAILABLE');
 const schemas=tools.schemas(agent);
 if(!Array.isArray(schemas)||schemas.some(s=>!s||typeof s.name!=='string')||JSON.stringify(schemas.map(s=>s.name).sort())!==JSON.stringify([...p.allowed_tools].sort())||schemaDigest(schemas)!==p.tool_schema_sha256)fail('SESSION_TOOL_SCHEMA_CHANGED');
 return sc;
}
export function proposal(text,nonce){
 if(typeof text!=='string'||text.length>8000)fail('MODEL_PROPOSAL_INVALID');
 let s=text.trim();const m=/^```json\s*([\s\S]*?)```$/i.exec(s);if(m)s=m[1];
 const p=JSON.parse(s);
 if(!exact(p,['action','literature_ids','nonce'])||p.nonce!==nonce||!['CHECK_GENOTYPE','KEEP_SCREEN','RESEARCH_METHOD'].includes(p.action)||!Array.isArray(p.literature_ids)||p.literature_ids.length>8||new Set(p.literature_ids).size!==p.literature_ids.length||p.literature_ids.some(x=>typeof x!=='string'||! /^(?:10\.\d{4,9}\/[A-Za-z0-9._;()/:-]{1,180}|PMID:[0-9]{1,12}|PMC[0-9]{1,12})$/.test(x)))fail('MODEL_PROPOSAL_INVALID');
 return {action:p.action,literature_ids:p.literature_ids};
}
const TOPICS=Object.freeze({GENERAL:'fruit breeding material screening',PEACH_SSC:'peach soluble solids content measurement and breeding research',CHERRY_CRACKING:'sweet cherry fruit cracking measurement and breeding research',CHERRY_FIRMNESS:'sweet cherry fruit firmness measurement and breeding research',APPLE_ARCHITECTURE:'apple tree architecture measurement and breeding research'});
const TOPIC_SPECIES={PEACH_SSC:'Prunus persica',CHERRY_CRACKING:'Prunus avium',CHERRY_FIRMNESS:'Prunus avium',APPLE_ARCHITECTURE:'Malus domestica'};
export function makePrompt(observation,topic='GENERAL'){
 if(!Object.hasOwn(TOPICS,topic))fail('INVALID_PUBLIC_TOPIC');
 const base='Public scientific methodology only. Plan a source-scoped fruit breeding material screening and optional exact genotype source-label check. Do not request private data or paths. Never infer biological identity, association, causality, or parent suitability. If public literature tools are available, use them to investigate appropriate measurement comparability and sample provenance methods; citations are research leads requiring later validation. Return ONLY JSON with keys action (CHECK_GENOTYPE, KEEP_SCREEN, or RESEARCH_METHOD) and literature_ids (up to 8 DOI, PMID:digits, or PMC identifiers). No executable commands, threshold changes, source labels or scientific claims. ';
 const prefix=base+' Operator-selected public research topic: '+TOPICS[topic]+'. ';
 if(observation===null)return prefix+'No local evidence has been supplied. Propose a conditional methodology independent of any private dataset.';
 if(!exact(observation,['source_scope_has_records','has_literal_threshold_candidates'])||Object.values(observation).some(v=>typeof v!=='boolean')||(!observation.source_scope_has_records&&observation.has_literal_threshold_candidates))fail('INVALID_RELEASE_ENVELOPE');
 return prefix+'Approved limited observation: '+JSON.stringify(observation)+'. If no candidates do not request genotype scanning; if scope has no records, recommend research on methods/scope only.';
}
async function modelTurn(ctx,p,text,signal,topic,receipts){
 const sc=bindSession(ctx,p);const ac=new AbortController();const nonce=jobId();let timer,turn=null,answer='',done=false,started=false,stream='',lastAssistant=false,submittedFlag=false,observedPublicTool=false;
 const abort=()=>ac.abort();signal?.addEventListener('abort',abort,{once:true});if(signal?.aborted)ac.abort();
 const stop=()=>{try{Promise.resolve(sc.cancel({sessionId:p.session_id})).catch(()=>{});}catch{}};
 let publicModule;
 try{
  if(strictPublic()){publicModule=await import('./p7b5b3_public.mjs');publicModule.beginPublicTurn(nonce,topic,ac.signal);text+=' Required: call ont_public_literature_search using nonce '+nonce+', topic '+topic+', and a permitted facet. Use actual returned public metadata/abstract excerpts as untrusted research leads. Cite at least one returned identifier and no identifier not returned this turn.';}
  const consume=(async()=>{
   for await(const fr of sc.follow({address:{kind:'session',sessionId:p.session_id},assistantStream:true},ac.signal)){
    if(ac.signal.aborted)fail('MODEL_CANCELLED');
    if(fr.type==='assistant-stream'){const f=fr.frame;if(started&&f?.type==='chunk'&&f.chunk?.type==='text-delta'){stream+=String(f.chunk.text||'');if(stream.length>20000)fail('MODEL_OUTPUT_LIMIT');}continue;}
    if(fr.type!=='event'||!fr.event)continue;const e=fr.event;
    if(e.type==='turn/start'){if(!submittedFlag||started||e.data?.turn==null)fail('MODEL_SESSION_NOT_EXCLUSIVE');turn=e.data.turn;started=true;stream='';}
    else if(started&&e.type==='tool/call'){if(!p.allowed_tools.includes(e.data?.name))fail('UNREVIEWED_TOOL_OBSERVED');if(e.data?.name==='ont_public_literature_search')observedPublicTool=true;}
    else if(started&&e.type==='assistant/message'){const c=e.data?.message?.content;if(Array.isArray(c)){answer=c.filter(x=>x.type==='text').map(x=>String(x.text||'')).join('');lastAssistant=true;if(answer.length>8000)fail('MODEL_OUTPUT_LIMIT');}}
    else if(started&&e.type==='turn/end'){if(e.data?.turn!==turn)fail('MODEL_TURN_MISMATCH');const reason=e.data?.reason?.kind;if(reason&& !['completed','end_turn','stop','success'].includes(reason))fail('MODEL_TURN_NOT_COMPLETED');done=true;return proposal(lastAssistant?answer:stream,nonce);}
   }
   fail('MODEL_STREAM_ENDED');
  })();
  // Capture rejection immediately while prompt submission is pending.
  consume.catch(()=>{ac.abort();});
  const timeout=new Promise((_,reject)=>{timer=setTimeout(()=>{ac.abort();reject(new Error('MODEL_TIMEOUT'));},180000);ac.signal.addEventListener('abort',()=>reject(new Error('MODEL_CANCELLED')),{once:true});});
  const submitted=Promise.resolve().then(()=>{if(ac.signal.aborted)fail('MODEL_CANCELLED');submittedFlag=true;return Promise.resolve(sc.prompt({requestId:'obv2-b5b2-'+nonce,sessionId:p.session_id,mode:'queue',content:[{type:'text',text:text+' Include the additional JSON key nonce exactly: '+nonce}],clientTimeZone:'UTC'},ac.signal)).then(v=>{if(v?.accepted!==true)fail('MODEL_PROMPT_NOT_ACCEPTED');return v;});});
  // Both prompt submission and matching observed turn must complete.
  const [,result]=await Promise.race([Promise.all([submitted,consume]),timeout]);if(publicModule){if(!observedPublicTool)fail('PUBLIC_TOOL_CALL_NOT_OBSERVED');receipts.push(publicModule.publicReceipt(nonce,result.literature_ids));}return result;
 }finally{publicModule?.endPublicTurn(nonce);clearTimeout(timer);signal?.removeEventListener('abort',abort);ac.abort();if(!done&&submittedFlag)stop();}
}
function worker(python,m,env,signal){return new Promise((resolve,reject)=>{
 let child,timer,buf='',failed=false;const e={};for(const [k,v] of Object.entries(process.env))if(allowedOS.has(k.toUpperCase()))e[k]=v;for(const k of ENV)if(env[k]!==undefined)e[k]=env[k];if(process.env.ONTBREED_LIVE_DISPLAY_CONFIG&&process.env.ONTBREED_LIVE_DISPLAY_SHA256)e.ONTBREED_LIVE_RECEIPTS='1';
 const kill=()=>{failed=true;try{child?.kill();}catch{}};
 if(signal?.aborted){reject(new Error('CANCELLED'));return;}
 try{child=spawn(python,['-I',WORKER],{shell:false,windowsHide:true,stdio:['pipe','pipe','ignore'],env:e});
 child.stdout.on('data',b=>{buf+=b.toString('utf8');if(buf.length>1024)kill();});child.stdin.on('error',()=>{});child.on('error',()=>{failed=true;});
 child.on('close',code=>{clearTimeout(timer);signal?.removeEventListener('abort',kill);if(failed||code!==0){reject(new Error(code===3?'LOCAL_OR_RELEASE_RIGHTS_BLOCKED':'LOCAL_WORKER_BLOCKED'));return;}try{if(m.op==='screen'&&m.release){const v=JSON.parse(buf);makePrompt(v);resolve(v);}else{if(buf.trim())fail('UNEXPECTED_WORKER_OUTPUT');resolve(null);}}catch{reject(new Error('INVALID_RELEASE_ENVELOPE'));}});
 signal?.addEventListener('abort',kill,{once:true});timer=setTimeout(kill,1800000);timer.unref?.();child.stdin.end(JSON.stringify(m));
 }catch{clearTimeout(timer);reject(new Error('LOCAL_WORKER_UNAVAILABLE'));}
});}
let running=false;
const err=(res,status,error)=>{res.statusCode=status;res.setHeader('Content-Type','application/json');res.setHeader('Cache-Control','no-store');res.end(JSON.stringify({ok:false,error}));};
// Operator diagnostic only. Returns no session history, model key, or private resource data.
export function inspectCycleSession(ctx,req,res,body,trusted){
 if(!localGate(req,trusted))return err(res,403,'LOCAL_OPERATOR_AUTH_REQUIRED');
 if(!exact(body,['mode','session_id'])||body.mode!=='hybrid-session-inspect-v2'||typeof body.session_id!=='string'||!body.session_id.trim()||body.session_id.length>512)return err(res,400,'INVALID_SESSION_INSPECTION');
 try{
  const agent=ctx.get?.('agents')?.get?.(body.session_id),tools=ctx.get?.('tools');
  if(!agent||agent.id==null||typeof tools?.schemas!=='function')return err(res,409,'REVIEWED_SESSION_INTERFACE_UNAVAILABLE');
  const schemas=tools.schemas(agent);
  if(!Array.isArray(schemas)||schemas.some(x=>!x||typeof x.name!=='string'))return err(res,409,'SESSION_TOOL_SCHEMA_UNAVAILABLE');
  res.statusCode=200;res.setHeader('Content-Type','application/json');res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');
  res.end(JSON.stringify({ok:true,agent_id:String(agent.id),tool_names:schemas.map(x=>x.name).sort(),tool_schema_sha256:schemaDigest(schemas),scope_isolation_proven:false,provider_reviewed:false,private_read:false,model_called:false}));
 }catch{return err(res,409,'SESSION_INSPECTION_BLOCKED');}
}
export async function dispatchCycle(ctx,req,res,body,trusted,python){
 if(!localGate(req,trusted))return err(res,403,'LOCAL_OPERATOR_AUTH_REQUIRED');
 if(!exact(body,['mode','strategy','task','public_topic'])||body.mode!=='hybrid-cycle-v2'||!['public-first','reviewed-feedback'].includes(body.strategy)||!validateTask(body.task)||!Object.hasOwn(TOPICS,body.public_topic)||(TOPIC_SPECIES[body.public_topic]&&TOPIC_SPECIES[body.public_topic]!==body.task.scope[0]))return err(res,400,'INVALID_HYBRID_CYCLE_NO_FALLBACK');
 if(running)return err(res,409,'HYBRID_CYCLE_BUSY');running=true;
 const env=Object.fromEntries(ENV.map(k=>[k,process.env[k]])),ac=new AbortController(),initialJob=jobId(),finalJob=jobId();let pulse,initialCommitted=false;
 const close=()=>ac.abort();res.once('close',close);res.statusCode=200;res.setHeader('Content-Type','text/event-stream; charset=utf-8');res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');
 const emit=v=>{if(!ac.signal.aborted)try{res.write('data: '+JSON.stringify(v)+'\n\n');}catch{}};
 const sendStatus=msg=>emit({t:'status',msg});
 try{
  const p=sessionPolicy(env);if(p.strategy!==body.strategy)fail('SESSION_STRATEGY_MISMATCH');bindSession(ctx,p);
  await worker(python,{op:'preflight',task:body.task,job_id:initialJob},env,ac.signal);
  pulse=setInterval(()=>sendStatus('混合科研运行中；私有结果未显示于宿主。'),15000);pulse.unref?.();
  const recheck=()=>{const now=sessionPolicy(env);if(JSON.stringify(now)!==JSON.stringify(p))fail('SESSION_POLICY_CHANGED');bindSession(ctx,p);};
  let modelProposal;const proposals=[],receipts=[];let observation=null;
  if(body.strategy==='public-first'){
   sendStatus('原 Agent：公开方法研究（无本地证据）。');recheck();modelProposal=await modelTurn(ctx,p,makePrompt(null,body.public_topic),ac.signal,body.public_topic,receipts);

  }else{
   sendStatus('本地真实材料筛选；检查独立派生结果许可。');
   observation=await worker(python,{op:'screen',task:body.task,job_id:initialJob,release:true},env,ac.signal);initialCommitted=true;
   recheck();await worker(python,{op:'release-check',task:body.task,job_id:initialJob},env,ac.signal);recheck();
   sendStatus('原 Agent：仅使用已授权的两个派生布尔字段。');modelProposal=await modelTurn(ctx,p,makePrompt(observation,body.public_topic),ac.signal,body.public_topic,receipts);
  }
  proposals.push(modelProposal);
  if(modelProposal.action==='RESEARCH_METHOD'){
   recheck();await worker(python,{op:body.strategy==='reviewed-feedback'?'release-check':'preflight',task:body.task,job_id:initialJob},env,ac.signal);recheck();
   sendStatus('原 Agent：第二轮公开方法研究，最多两轮。');
   modelProposal=await modelTurn(ctx,p,makePrompt(observation,body.public_topic)+' Prior proposal asked for research on methods. Refine the proposed action using public literature; previous identifiers are unverified leads. No additional private evidence is available.',ac.signal,body.public_topic,receipts);proposals.push(modelProposal);
  }
  if(body.strategy==='public-first'){sendStatus('本地真实材料筛选。');await worker(python,{op:'screen',task:body.task,job_id:initialJob,release:false},env,ac.signal);initialCommitted=true;}
  sendStatus('本地复验原筛选及 Agent 提议；仅执行授权内操作。');
  await worker(python,{op:'followup',task:body.task,job_id:finalJob,initial_job:initialJob,proposals,...(strictPublic()?{public_research:receipts}:{})},env,ac.signal);
  rememberCompleted(finalJob);
  emit({t:'done',job_id:finalJob,answer:'混合科研循环执行结束。私有报告 '+finalJob+'.json（初始 '+initialJob+'.json）位于已批准本地目录。模型提议与公开文献标识仍需科学核验；不表示亲本、因果或遗传效应成立。',reason:'PRIVATE_HYBRID_CYCLE_WRITTEN'});
 }catch(e){
  // Do not publish exception content, private values, or the model proposal.
  const code=String(e?.message||'');const allowed=['REVIEWED_POLICY_REQUIRED','SESSION_REVIEW_INVALID','SESSION_TOOL_SCHEMA_CHANGED','REVIEWED_SESSION_INTERFACE_UNAVAILABLE','UNSAFE_SESSION_TOOL','POLICY_PIN_MISMATCH','LOCAL_OR_RELEASE_RIGHTS_BLOCKED','LOCAL_WORKER_BLOCKED','MODEL_TIMEOUT','MODEL_CANCELLED','MODEL_PROPOSAL_INVALID','UNREVIEWED_TOOL_OBSERVED','MODEL_SESSION_NOT_EXCLUSIVE','SESSION_POLICY_CHANGED','SESSION_STRATEGY_MISMATCH','PUBLIC_PRESET_EXACT_ALLOWLIST_REQUIRED','PUBLIC_CITATION_NOT_VERIFIED','PUBLIC_CITATION_AMBIGUOUS','PUBLIC_TURN_UNAVAILABLE','PUBLIC_TOOL_CALL_NOT_OBSERVED'];
  emit({t:'error',error:(allowed.includes(code)?code:'HYBRID_CYCLE_BLOCKED')+'；未回退到普通 Agent 研究。'+(initialCommitted?'初始私有报告已保存 '+initialJob+'.json。':'')});
 }finally{clearInterval(pulse);running=false;res.removeListener('close',close);try{res.end();}catch{}}
}
