import test from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import {mkdtempSync,rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {spawnSync} from 'node:child_process';
import {apply} from '../index.js';
import {valid} from '../workbench_runtime/psas.mjs';
const python=process.env.ONTBREED_TEST_PYTHON||(process.platform==='win32'?'python':'python3');
test('status accepts no mutation or caller path',()=>{assert.equal(valid({op:'status'}),true);for(const b of [{op:'status',root:'private'},{op:'activate'},{op:'status',command:'anything'},null,[]])assert.equal(valid(b),false);});
test('actual plugin HTTP route: authenticated read-only status, test auth only',async()=>{
 const t=mkdtempSync(join(tmpdir(),'psas-http-')),root=join(t,'store'),old=process.env.ONTBREED_PSAS_ROOT;process.env.ONTBREED_PSAS_ROOT=root;
 const init=spawnSync(python,['-B','scripts/psas.py','--store',root,'init'],{encoding:'utf8'});assert.equal(init.status,0,init.stderr+init.stdout);
 let handler;const tools={register(){return()=>{};}};const ctx={webServer:{register(x){handler=x.handler;return()=>{};}},tools,get(k){if(k==='connection')return{requestRejection:({headers:h})=>h.cookie==='test-auth=yes'?undefined:401};if(k==='tools')return tools;},effect(){}};
 const server=http.createServer((q,r)=>handler(q,r));try{apply(ctx,{dataDb:join(t,'absent'),pythonExe:python});await new Promise(r=>server.listen(0,'127.0.0.1',r));const url='http://127.0.0.1:'+server.address().port+'/plugin/ontbreed-v2/psas_status';const headers={'Content-Type':'application/json','X-OntBreeding-Local-Task':'v1','X-OntBreeding-PSAS':'v1',Cookie:'test-auth=yes'};const post=(body,h=headers)=>fetch(url,{method:'POST',headers:h,body:JSON.stringify(body)});
 let r=await post({op:'status'},{...headers,Cookie:''});assert.equal(r.status,403);await r.text();r=await post({op:'status'},{...headers,Origin:'https://invalid.test'});assert.equal(r.status,403);await r.text();r=await post({op:'status',path:'private'});assert.equal(r.status,400);await r.text();r=await post({op:'status'});assert.equal(r.status,200);const d=await r.json();assert.equal(d.result.status,'STORE_PRESENT');assert.equal(d.result.history.status,'NOT_SELECTED');assert.ok(!JSON.stringify(d).includes(root));
 }finally{server.closeAllConnections?.();await new Promise(r=>server.close(r));if(old===undefined)delete process.env.ONTBREED_PSAS_ROOT;else process.env.ONTBREED_PSAS_ROOT=old;rmSync(t,{recursive:true,force:true});}
});
