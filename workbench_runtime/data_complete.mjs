// Local operator only; never a registered model tool. Fixed worker and no caller paths.
import {spawn} from 'node:child_process';
import {existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const worker=fileURLToPath(new URL('../scripts/data_complete.py',import.meta.url));
const venv=fileURLToPath(new URL(process.platform==='win32'?'../.venv/Scripts/python.exe':'../.venv/bin/python',import.meta.url));
const envNames=new Set(['PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','TEMP','TMP','TMPDIR','USERPROFILE','HOME','LOCALAPPDATA','APPDATA','LANG','LC_ALL','LC_CTYPE','SYSTEMDRIVE','HOMEDRIVE','HOMEPATH','SQLITE_TMPDIR']);
const exact=(x,keys)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).length===keys.length&&keys.every(k=>Object.hasOwn(x,k));
const validMarker=x=>typeof x==='string'&&/^AX-[0-9]{1,30}$/.test(x);
const validScreen=b=>Number.isInteger(b.year)&&b.year>=2018&&b.year<=2022&&['BEL','CHE','ESP','FRA','ITA','POL'].includes(b.country)&&['M1','1','2'].includes(b.management)&&['at_least','at_most'].includes(b.direction)&&typeof b.threshold==='number'&&Number.isFinite(b.threshold)&&b.threshold>=0&&b.threshold<=100&&Number.isInteger(b.min_trees)&&b.min_trees>=1&&b.min_trees<=20&&Number.isInteger(b.offset)&&b.offset>=0&&b.offset<=10000&&Number.isInteger(b.limit)&&b.limit>=1&&b.limit<=100;
const screenFields=['op','year','country','management','direction','threshold','min_trees','offset','limit'];
export function valid(body){return !!(exact(body,['op'])&&body.op==='status'||exact(body,screenFields)&&body.op==='screen'&&validScreen(body)||exact(body,[...screenFields,'marker_id'])&&body.op==='marker'&&validScreen(body)&&validMarker(body.marker_id)||exact(body,['op','source_label','marker_id'])&&body.op==='material'&&typeof body.source_label==='string'&&body.source_label.length>=1&&body.source_label.length<=128&&!/[\x00-\x1f]/.test(body.source_label)&&(body.marker_id===null||validMarker(body.marker_id)));}
// Static planning only. The operator must adopt a plan, check actual scope and execute locally.
export function refpopContractTool(){return {name:'ont_refpop_research_contract',description:'Static REFPOP study-scoped task plan, no local data read, no execution, no model access to results. Return one JSON plan for operator review in the original Research page. Do not guess that a scope exists or that a marker has breeding utility.',parameters:{type:'object',properties:{},additionalProperties:false},output:{schema:{type:'object'},render:(_a,v)=>[{type:'text',text:JSON.stringify(v)}]},execute:async()=>({schema:'ontbreed.refpop.plan/1',plan_fields:{task:'REFPOP_LOCAL_RESEARCH',country:'exact source country code',year:'integer 2018–2022',management:'1 or 2',direction:'at_least or at_most',threshold:'user specified SSC Brix threshold',min_trees:'1–20',marker_id:'null or exact AX-number chosen by operator'},execution:'operator reviews and dispatches in local REFPOP research view',source:'10.5281/zenodo.14191209',limits:['no source scope existence check by this tool','exact source labels not biological sameAs','imputed calls not raw genotype assays','marker coordinate assembly bridge UNKNOWN','no causal effect, parent suitability or external data transfer'],example_is_not_scientific_cutoff:true})};}
function send(res,code,d){res.statusCode=code;res.setHeader('Content-Type','application/json; charset=utf-8');res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');res.setHeader('Cross-Origin-Resource-Policy','same-origin');res.end(JSON.stringify(d));}
// Run the fixed local worker once. Returns {code,data}; used by the HTTP route and by the
// agent-facing tool so both paths share one validation and one reproducibility receipt.
export function runDataCompleteWorker(body){
 return new Promise(resolve=>{let child,t,done=false,n=0,buf=[];const finish=v=>{if(done)return;done=true;clearTimeout(t);resolve(v);};
  try{const env={};for(const [k,v] of Object.entries(process.env))if(envNames.has(k.toUpperCase()))env[k]=v;child=spawn(existsSync(venv)?venv:process.env.ONTBREED_PYTHON||'python',['-I','-B',worker,'worker'],{shell:false,windowsHide:true,env,stdio:['pipe','pipe','ignore']});child.stdout.on('data',x=>{n+=x.length;if(n>4*1024*1024){child.kill();finish({code:413,data:{ok:false,error:'RESULT_TOO_LARGE'}});}else buf.push(x);});child.once('error',()=>finish({code:503,data:{ok:false,error:'WORKER_UNAVAILABLE'}}));child.once('close',rc=>{try{const data=JSON.parse(Buffer.concat(buf).toString('utf8'));if(rc===0&&data.ok===true)finish({code:200,data});else finish({code:422,data:{ok:false,error:String(data.error||'DEFAULT_TASK_BLOCKED').slice(0,350)}});}catch{finish({code:503,data:{ok:false,error:'WORKER_INVALID_RESPONSE'}});}});child.stdin.on('error',()=>{});child.stdin.end(JSON.stringify(body));t=setTimeout(()=>{child?.kill();finish({code:504,data:{ok:false,error:'TASK_CANCELLED_OR_TIMEOUT'}});},300000);t.unref?.();}catch{finish({code:503,data:{ok:false,error:'WORKER_UNAVAILABLE'}});}
 });
}
let chain=Promise.resolve();
export async function serveDataComplete(req,res,body,trusted,python,gate){
 if(!gate(req,trusted)||req.headers['x-ontbreeding-data-complete']!=='v1')return send(res,403,{ok:false,error:'LOCAL_OPERATOR_AUTH_REQUIRED'});
 if(!valid(body))return send(res,400,{ok:false,error:'INVALID_DEFAULT_TASK'});
 const run=()=>runDataCompleteWorker(body);
 // Serialise requests: a second click waits for the first instead of failing with DEFAULT_TASK_BUSY.
 const p=chain.then(run,run);chain=p.then(()=>{},()=>{});
 const result=await p;if(!res.destroyed)send(res,result.code,result.data);
}
