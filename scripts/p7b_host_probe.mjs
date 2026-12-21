// Diagnostic only: no model, no raw values, no arbitrary arguments, no production profile.
import {readFileSync,existsSync,realpathSync,readdirSync} from 'node:fs';
import {resolve,relative,isAbsolute,sep} from 'node:path';
import {createHash,timingSafeEqual} from 'node:crypto';
const cases=JSON.parse(readFileSync(new URL('./p7b_host_cases.json',import.meta.url),'utf8')).tools;
const sha=x=>createHash('sha256').update(x).digest('hex');
export function authorized(st,req){
  try{
    const env=process.env, secret=env.ONTBREED_P7B_TEST_SECRET||'';
    if(env.ONTBREED_P7B_HOST_TEST!=='EMPTY_ONLY'||secret.length<32||!env.ONTBREED_P7B_TEST_ROOT)return false;
    if(!['127.0.0.1','::1','::ffff:127.0.0.1'].includes(req.socket?.remoteAddress))return false;
    if(req.headers?.origin || req.headers?.['x-forwarded-for'] || req.headers?.forwarded)return false;
    const given=req.headers?.['x-p7b-test-secret'];if(typeof given!=='string'||!timingSafeEqual(Buffer.from(sha(given)),Buffer.from(sha(secret))))return false;
    const root=realpathSync(env.ONTBREED_P7B_TEST_ROOT), cfg=st.cfg||{};
    // An absent DB inside an isolated directory is the only automatic mode.
    // No existing DB (even ostensibly open) can use this test endpoint.
    if(!cfg.dataDb||existsSync(cfg.dataDb)||['.rc29_local_only.json','-wal','-shm','-journal'].some(s=>existsSync(cfg.dataDb+s)))return false;
    const inside=p=>{const r=relative(root,p);return r!==''&&!r.startsWith('..'+sep)&&r!=='..'&&!isAbsolute(r)};
    if(!inside(resolve(realpathSync(resolve(cfg.dataDb,'..')),resolve(cfg.dataDb).split(sep).pop())))return false;
    for(const dir of [cfg.assetsDir,cfg.rawDir]){if(!dir||!inside(realpathSync(dir))||readdirSync(dir).length!==0)return false;}
    return true;
  }catch{return false;}
}
export async function probe(st,ctx,req,body,registered){
  if(!authorized(st,req))return {http:403,body:{status:'BLOCKED_TEST_PROFILE'}};
  if(!body||typeof body.name!=='string'||Object.keys(body).length!==1||!Object.hasOwn(cases,body.name)||!registered.includes(body.name))return {http:400,body:{status:'BLOCKED_UNKNOWN_TEST_CASE'}};
  const tools=ctx.tools||(ctx.get&&ctx.get('tools'));
  if(!tools||typeof tools.execute!=='function'||typeof tools.schemas!=='function')return {http:503,body:{status:'HOST_SERVICE_MISSING'}};
  try{
    const name=body.name, schemas=tools.schemas()||[];
    if(schemas.filter(s=>s.name===name).length!==1)return {http:409,body:{status:'HOST_SCHEMA_MISSING_OR_AMBIGUOUS'}};
    const id='p7b-'+process.pid+'-'+Date.now()+'-'+Math.random().toString(36).slice(2);
    const ac=new AbortController(), timer=setTimeout(()=>ac.abort(),15000), start=Date.now();
    try{
      const result=await tools.execute({callId:id,name,arguments:cases[name],signal:ac.signal});
      if(!result||typeof result!=='object')return {http:502,body:{status:'HOST_EMPTY_RESULT'}};
      const value=result?.value;const serialized=JSON.stringify(value??null);
      return {http:200,body:{status:'HOST_TOOL_RETURNED_REVIEW_REQUIRED',name,call_id:id,host_pid:process.pid,elapsed_ms:Date.now()-start,input_sha256:sha(JSON.stringify(cases[name])),output_sha256:sha(serialized),output_bytes:Buffer.byteLength(serialized),host_error:!!result?.isError,business_status:typeof value?.status==='string'&&['OK','UNKNOWN','DATA_GAP','BLOCKED','PARTIAL_OR_BLOCKED'].includes(value.status)?value.status:null,business_ok:typeof value?.ok==='boolean'?value.ok:null,model_called_by_probe:false,scope:'EMPTY_PROFILE_NOT_SCIENTIFIC_PARITY'}};
    }finally{clearTimeout(timer);}
  }catch(e){return {http:502,body:{status:'HOST_EXECUTE_FAILED',error_type:e?.name||'Error'}};}
}
