// Authenticated local status only. No paths, commands, or write operations from HTTP.
import {spawn} from 'node:child_process';
import {existsSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
const script=fileURLToPath(new URL('../scripts/psas.py',import.meta.url));
const venv=fileURLToPath(new URL(process.platform==='win32'?'../.venv/Scripts/python.exe':'../.venv/bin/python',import.meta.url));
const envKeys=new Set(['PATH','SYSTEMROOT','WINDIR','COMSPEC','PATHEXT','TEMP','TMP','TMPDIR','USERPROFILE','HOME','LOCALAPPDATA','APPDATA','LANG','LC_ALL','LC_CTYPE','SYSTEMDRIVE','HOMEDRIVE','HOMEPATH','SQLITE_TMPDIR','ONTBREED_PSAS_ROOT']);
export const valid=b=>!!b&&typeof b==='object'&&!Array.isArray(b)&&Object.keys(b).length===1&&b.op==='status';
function send(res,code,data){if(res.destroyed)return;res.statusCode=code;res.setHeader('Content-Type','application/json; charset=utf-8');res.setHeader('Cache-Control','no-store');res.setHeader('X-Content-Type-Options','nosniff');res.setHeader('Cross-Origin-Resource-Policy','same-origin');res.end(JSON.stringify(data));}
let chain=Promise.resolve();
export async function servePSAS(req,res,b,trusted,python,gate){
 if(!gate(req,trusted)||req.headers['x-ontbreeding-psas']!=='v1')return send(res,403,{ok:false,error:'LOCAL_OPERATOR_AUTH_REQUIRED'});
 if(!valid(b))return send(res,400,{ok:false,error:'INVALID_ASSET_STATUS_REQUEST'});
 const run=()=>new Promise(resolve=>{let c,t,done=false,n=0;const chunks=[];const finish=x=>{if(done)return;done=true;clearTimeout(t);res.removeListener('close',cancel);resolve(x);};const cancel=()=>{c?.kill();finish([504,{ok:false,error:'ASSET_CHECK_TIMEOUT_OR_CANCELLED'}]);};
  try{const env={};for(const [k,v] of Object.entries(process.env))if(envKeys.has(k.toUpperCase()))env[k]=v;c=spawn(existsSync(venv)?venv:python,['-I','-B',script,'worker'],{shell:false,windowsHide:true,env,stdio:['ignore','pipe','ignore']});res.once('close',cancel);c.stdout.on('data',x=>{n+=x.length;if(n>65536){c.kill();finish([413,{ok:false,error:'ASSET_STATUS_TOO_LARGE'}]);}else chunks.push(x);});c.once('error',()=>finish([503,{ok:false,error:'WORKER_UNAVAILABLE'}]));c.once('close',rc=>{try{const d=JSON.parse(Buffer.concat(chunks).toString('utf8'));if(rc!==0||!['STORE_PRESENT','STORE_NOT_INITIALIZED'].includes(d.status))return finish([422,{ok:false,error:'ASSET_STATUS_BLOCKED'}]);finish([200,{ok:true,result:d}]);}catch{finish([503,{ok:false,error:'INVALID_WORKER_RESPONSE'}]);}});t=setTimeout(cancel,300000);t.unref?.();}catch{finish([503,{ok:false,error:'WORKER_UNAVAILABLE'}]);}
 });
 // Serialise: repeated clicks wait for the running verification instead of ASSET_CHECK_BUSY.
 const p=chain.then(run,run);chain=p.then(()=>{},()=>{});
 const [code,data]=await p;send(res,code,data);
}
