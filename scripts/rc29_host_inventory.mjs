// Mock registration only. No network, no real user data, no tool execution.
import {apply} from '../index.js';
import {readFileSync,writeFileSync,mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join,resolve} from 'node:path';
import {fileURLToPath} from 'node:url';
const root=fileURLToPath(new URL('../',import.meta.url));
const baseline=JSON.parse(readFileSync(join(root,'baseline','feature_baseline.json'),'utf8'));
const out=process.argv[2];if(!out)throw Error('usage: node scripts/rc29_host_inventory.mjs <new-report.json>');
const dir=mkdtempSync(join(tmpdir(),'ontbreed-p6-'));
try{
 const tools=[],routes=[];const ctx={webServer:{register:r=>{routes.push(r);return()=>{}}},tools:{register:d=>{tools.push(d.name);return()=>{}},schemas:()=>[],execute:()=>{throw Error('mock tool execution forbidden')}},sessionController:null,effect:()=>{},get:()=>undefined};
 apply(ctx,{repoDir:dir,assetsDir:dir,rawDir:dir,dataDb:join(dir,'absent.sqlite'),graphFile:join(dir,'absent.js')});
 const expected=baseline.feature_ids.filter(x=>x.startsWith('tool:')).map(x=>x.slice(5));
 const rows=baseline.feature_ids.map(id=>({id,registration:id.startsWith('tool:')?(tools.includes(id.slice(5))?'REGISTERED_MOCK':'MISSING'): 'NOT_INDIVIDUALLY_VERIFIED',execution:'NOT_TESTED',host:'NOT_TESTED'}));
 const r={status:expected.every(x=>tools.includes(x))&&routes.length===1?'PASS_MOCK_TOOL_REGISTRATION':'FAIL_MOCK_REGISTRATION',expected_tools:expected.length,actual_tools:tools.length,missing:expected.filter(x=>!tools.includes(x)),prefix_routes:routes.map(x=>x.path),features:rows,host_status:'NOT_TESTED',model_calls:0,scientific_data_used:false};
 writeFileSync(resolve(out),JSON.stringify(r,null,2),{flag:'wx'});console.log(r.status);if(r.status.startsWith('FAIL'))process.exitCode=2;
}finally{rmSync(dir,{recursive:true,force:true});}
