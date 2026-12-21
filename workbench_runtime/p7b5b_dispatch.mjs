import { rememberCompleted } from './product_live.mjs';
// Existing DSH research entry, explicit operator-local one-shot dispatch.
// No model invocation, result-data HTTP API, database mount, or extra service.
import {spawn} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {isAbsolute} from 'node:path';
import {fileURLToPath} from 'node:url';
const WORKER=fileURLToPath(new URL('../scripts/rc29_patch7b_batch5b_worker.py',import.meta.url));
const TASK='T01_SOURCE_SCOPED_MATERIAL_SCREEN';
const FIELDS=['species','source','trait','unit','year','treatment','replicate','method'];
const SPECIES=['Malus domestica','Prunus avium','Prunus persica'];
let active=false;
const exact=(obj,keys)=>obj && typeof obj==='object' && !Array.isArray(obj) && Object.keys(obj).length===keys.length && keys.every(k=>Object.hasOwn(obj,k));
const finite=v=>typeof v==='number'&&Number.isFinite(v)&&Math.abs(v)<=1e15;
const text=v=>typeof v==='string'&&v.length>0&&v.length<=512&&!/[\x00-\x1f]/.test(v);
export function validateTask(t){
  return !!(exact(t,['task','scope','direction','threshold','lookup_genotype'])&&t.task===TASK&&Array.isArray(t.scope)&&t.scope.length===8&&SPECIES.includes(t.scope[0])&&text(t.scope[1])&&t.scope[1].trim()&&text(t.scope[2])&&t.scope[2].trim()&&t.scope.every(v=>v===null||text(v)||finite(v))&&['at_most','at_least'].includes(t.direction)&&finite(t.threshold)&&typeof t.lookup_genotype==='boolean');
}
export function contractTool(){
  return {name:'ont_hybrid_task_contract',description:'公开、静态科研操作契约；帮助规划 T01 真实来源材料筛选。不会读私有数据、运行任务或返回实际科研结果。请用真实已知的八字段范围，不猜字段、单位或群体；如已获得精确公开范围，输出单一 JSON 对象或一个 json 代码块；用户可在科学研究页采用计划并审核后启动本地任务。',parameters:{type:'object',properties:{},additionalProperties:false},output:{schema:{type:'object'},render:(_a,v)=>[{type:'text',text:JSON.stringify(v)}]},execute:async()=>({schema:'ontbreed.public-hybrid-contract/1',task:TASK,scope_fields:FIELDS,supported_taxa:SPECIES,direction:['at_most','at_least'],threshold:'finite number in exact source unit',lookup_genotype:'boolean; exact source-label candidates only',execution:'explicit operator local task in existing Research view, independently authorized',model_access:'static contract only; no private results',forbidden_inference:['source_label_is_biological_identity','threshold_is_parent_recommendation','BLUP_or_OOF_is_individual_observation','association_is_causality'],missing_scope:'ask for exact source metadata, never invent',example_structure:{task:TASK,scope:['Prunus persica','<exact public source label>','<exact source trait>',null,null,null,null,null],direction:'at_least',threshold:0,lookup_genotype:false},example_is_not_scientific_cutoff:true})};
}
export function planValidationTool(){
  return {name:'ont_hybrid_validate_t01_plan',description:'核验拟议 T01 任务的公开结构及必填字段；不读取资源、不执行计算、不核实该范围在真实数据中存在。不得将私有材料、数值或来源记录交给模型。',parameters:{type:'object',properties:{task:{type:'string',enum:[TASK]},scope:{type:'array',minItems:8,maxItems:8,items:{anyOf:[{type:'string'},{type:'number'},{type:'null'}]}},direction:{type:'string',enum:['at_most','at_least']},threshold:{type:'number'},lookup_genotype:{type:'boolean'}},required:['task','scope','direction','threshold','lookup_genotype'],additionalProperties:false},output:{schema:{type:'object'},render:(_a,v)=>[{type:'text',text:JSON.stringify(v)}]},execute:async args=>({structurally_valid:validateTask(args),scope_exists:'NOT_CHECKED',scientific_validity:'NOT_CHECKED',local_execution:'NOT_RUN',requires_operator_dispatch:true,private_data_read:false})};
}
export function localGate(req,trusted){
  const h=req.headers||{},host=h.host||'';
  if(!trusted || req.method!=='POST' || !['127.0.0.1','::1','::ffff:127.0.0.1'].includes(req.socket?.remoteAddress) || !/^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d+)?$/i.test(host))return false;
  if(Object.keys(h).some(k=>k.toLowerCase()==='forwarded'||k.toLowerCase().startsWith('x-forwarded-')))return false;
  if(h.origin&&!['http://'+host,'https://'+host].includes(h.origin))return false;
  if(h['sec-fetch-site']&&!['same-origin','none'].includes(h['sec-fetch-site']))return false;
  if(h['x-ontbreeding-local-task']!=='v1'||!/^application\/json(?:\s*;|$)/i.test(h['content-type']||''))return false;
  // DSH authenticated forwarder may omit Referer; if present, require own origin.
  if(h.referer){try{const u=new URL(h.referer);if(!((u.protocol==='dsh-app:'&&u.host==='app')||(['http:','https:'].includes(u.protocol)&&u.host===host)))return false;}catch{return false;}}
  return true;
}
function reply(res,code,obj){res.statusCode=code;res.setHeader('Content-Type','application/json; charset=utf-8');res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');res.end(JSON.stringify(obj));}
function childEnv(config,pin){
  const env={ONTBREED_B5B_LOCAL_CONFIG:config,ONTBREED_B5B_LOCAL_CONFIG_SHA256:pin};
  if(process.env.ONTBREED_LIVE_DISPLAY_CONFIG&&process.env.ONTBREED_LIVE_DISPLAY_SHA256)env.ONTBREED_LIVE_RECEIPTS='1';
  const allowed=new Set(['PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','TEMP','TMP','TMPDIR','USERPROFILE','HOME','LOCALAPPDATA','APPDATA','LANG','LC_ALL','LC_CTYPE','SYSTEMDRIVE','HOMEDRIVE','HOMEPATH']);
  for(const [k,v] of Object.entries(process.env))if(allowed.has(k.toUpperCase())&&typeof v==='string')env[k]=v;
  return env;
}
export function launchWorker(python,task,job,config,pin,signal){
  return new Promise(resolve=>{
    let c,finished=false,timer,stopReason=null;
    const finish=state=>{if(finished)return;finished=true;clearTimeout(timer);signal?.removeEventListener('abort',abort);resolve(state);};
    const abort=()=>{stopReason='CANCELLED_OR_DISCONNECTED';try{c?.kill();}catch{}if(!c)finish(stopReason);};
    if(signal?.aborted){finish('CANCELLED_OR_DISCONNECTED');return;}
    try{
      c=spawn(python,['-I',WORKER],{shell:false,windowsHide:true,stdio:['pipe','ignore','ignore'],env:childEnv(config,pin)});
      c.once('error',()=>{if(!stopReason)stopReason='WORKER_UNAVAILABLE';});
      c.once('close',(code)=>finish(stopReason || (code===0?'PRIVATE_RESULT_WRITTEN':code===3?'LOCAL_INVOCATION_RIGHTS_BLOCKED':'LOCAL_TASK_BLOCKED')));
      c.stdin.on('error',()=>{});c.stdin.end(JSON.stringify({job_id:job,task}));
      signal?.addEventListener('abort',abort,{once:true});
      timer=setTimeout(()=>{stopReason='TASK_TIMEOUT';try{c.kill();}catch{}},1800000);timer.unref?.();
    }catch{finish('WORKER_UNAVAILABLE');}
  });
}
export async function dispatchLocal(req,res,body,trusted,python){
  if(!localGate(req,trusted))return reply(res,403,{ok:false,error:'LOCAL_OPERATOR_AUTH_REQUIRED'});
  if(!exact(body,['mode','task'])||body.mode!=='local-task-v1'||!validateTask(body.task))return reply(res,400,{ok:false,error:'INVALID_LOCAL_TASK_NO_AGENT_FALLBACK'});
  if(active)return reply(res,409,{ok:false,error:'LOCAL_TASK_ALREADY_RUNNING'});
  const config=process.env.ONTBREED_B5B_LOCAL_CONFIG,pin=process.env.ONTBREED_B5B_LOCAL_CONFIG_SHA256;
  // A request cannot supply or modify a grant, path, license, database or executable.
  res.statusCode=200;res.setHeader('Content-Type','text/event-stream; charset=utf-8');res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');
  const emit=o=>{try{res.write('data: '+JSON.stringify(o)+'\n\n');}catch{}};
  if(!config||!isAbsolute(config)||!pin||!/^[0-9a-f]{64}$/.test(pin)){
    emit({t:'error',error:'LOCAL_INVOCATION_RIGHTS_BLOCKED：缺少已审查且固定哈希的本地调度声明；未读取数据、未调用模型。'});res.end();return;
  }
  active=true;const ac=new AbortController();const job=randomUUID().replace(/-/g,'');
  const close=()=>ac.abort();res.once('close',close);
  let pulse;
  try{
    emit({t:'status',msg:'本地任务已提交；正在核验独立许可与数据，未提交宿主 Agent。'});
    pulse=setInterval(()=>emit({t:'status',msg:'本地任务执行中；未读取私有结果到宿主。'}),15000);pulse.unref?.();
    const state=await launchWorker(python,body.task,job,config,pin,ac.signal);
    if(!ac.signal.aborted){
      if(state==='PRIVATE_RESULT_WRITTEN'){rememberCompleted(job);emit({t:'done',job_id:job,answer:'本次真实本地任务完成。私有结果与后续科学步骤已写入经批准的本地结果目录，文件 '+job+'.json。此处仅显示执行状态；没有将科研数据、派生结果或任务条件交给模型。材料身份、亲本推荐与遗传效应仍需核验。',reason:state});}
      else emit({t:'error',error:state+'：未发布本次科研结果；未调用外部模型。'});
    }
  }finally{clearInterval(pulse);active=false;res.removeListener('close',close);try{res.end();}catch{}}
}
