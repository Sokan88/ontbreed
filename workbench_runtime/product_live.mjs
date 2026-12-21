// Authenticated operator-only view; never registered as a tool or passed to sessionController.
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const worker=fileURLToPath(new URL('../scripts/product_live_result.py',import.meta.url));
const jobs=new Map();const id=/^[a-f0-9]{32}$/;
const envKeys=['ONTBREED_B5B_LOCAL_CONFIG','ONTBREED_B5B_LOCAL_CONFIG_SHA256','ONTBREED_LIVE_DISPLAY_CONFIG','ONTBREED_LIVE_DISPLAY_SHA256'];
const osKeys=new Set(['PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','TEMP','TMP','TMPDIR','USERPROFILE','HOME','LOCALAPPDATA','APPDATA','LANG','LC_ALL','LC_CTYPE','SYSTEMDRIVE','HOMEDRIVE','HOMEPATH']);
export function rememberCompleted(job){if(!id.test(job))return;jobs.set(job,process.env.ONTBREED_B5B_LOCAL_CONFIG_SHA256);while(jobs.size>64)jobs.delete(jobs.keys().next().value);}
const exact=(v,keys)=>v&&typeof v==='object'&&!Array.isArray(v)&&Object.keys(v).length===keys.length&&keys.every(k=>Object.hasOwn(v,k));
export function permitted(body){return exact(body,['op'])&&body.op==='scopes'||exact(body,['op','job_id','offset','limit'])&&body.op==='report'&&id.test(body.job_id)&&jobs.has(body.job_id)&&jobs.get(body.job_id)===process.env.ONTBREED_B5B_LOCAL_CONFIG_SHA256&&Number.isInteger(body.offset)&&body.offset>=0&&body.offset<=1000000&&Number.isInteger(body.limit)&&body.limit>=1&&body.limit<=100;}
function reply(res,code,data){res.statusCode=code;res.setHeader('Content-Type','application/json; charset=utf-8');res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');res.setHeader('Cross-Origin-Resource-Policy','same-origin');res.end(JSON.stringify(data));}
let busy=false;
export async function serveProductLive(req,res,body,trusted,python,gate){
 if(!gate(req,trusted)||req.headers['x-ontbreeding-local-display']!=='v1')return reply(res,403,{ok:false,error:'LOCAL_DISPLAY_AUTH_REQUIRED'});
 if(!permitted(body))return reply(res,400,{ok:false,error:'INVALID_REQUEST_OR_NOT_CURRENT_HOST_JOB'});
 if(envKeys.some(k=>!process.env[k]))return reply(res,403,{ok:false,error:'SEPARATE_LOCAL_DISPLAY_REVIEW_REQUIRED'});
 if(busy)return reply(res,409,{ok:false,error:'LOCAL_DISPLAY_BUSY'});busy=true;
 const env={};for(const [k,v] of Object.entries(process.env))if(osKeys.has(k.toUpperCase())||envKeys.includes(k))env[k]=v;
 try{
  const result=await new Promise(resolve=>{let c,t,done=false,buf=[],n=0;const end=v=>{if(done)return;done=true;clearTimeout(t);res.removeListener('close',cancel);resolve(v);};const cancel=()=>{try{c?.kill();}catch{}end({code:499});};
   try{c=spawn(python,['-I',worker],{shell:false,windowsHide:true,stdio:['pipe','pipe','ignore'],env});res.once('close',cancel);c.stdout.on('data',b=>{n+=b.length;if(n>4*1024*1024){try{c.kill();}catch{}end({code:413});}else buf.push(b);});c.once('error',()=>end({code:503}));c.once('close',rc=>{if(rc!==0)return end({code:rc===3?403:422});try{const data=JSON.parse(Buffer.concat(buf).toString('utf8'));if(data.ok!==true)throw Error();end({code:200,data});}catch{end({code:422});}});c.stdin.on('error',()=>{});c.stdin.end(JSON.stringify(body));t=setTimeout(cancel,300000);t.unref?.();}catch{end({code:503});}
  });if(!res.destroyed)reply(res,result.code===499?504:result.code,result.data||{ok:false,error:'LOCAL_DISPLAY_BLOCKED_OR_UNAVAILABLE'});
 }finally{busy=false;}
}
