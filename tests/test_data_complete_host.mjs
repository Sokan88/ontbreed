import test from 'node:test';
import assert from 'node:assert/strict';
import {valid,serveDataComplete} from '../workbench_runtime/data_complete.mjs';
import {localGate} from '../workbench_runtime/p7b5b_dispatch.mjs';
const body={op:'screen',year:2018,country:'FRA',management:'M1',direction:'at_least',threshold:13,min_trees:2,offset:0,limit:25};
const request={method:'POST',socket:{remoteAddress:'127.0.0.1'},headers:{host:'localhost:1234','content-type':'application/json','x-ontbreeding-local-task':'v1','x-ontbreeding-data-complete':'v1'}};
const res=()=>({headers:{},setHeader(k,v){this.headers[k]=v},end(v){this.body=JSON.parse(v)}});
test('typed task rejects paths arbitrary query and invalid numeric inputs',()=>{assert.ok(valid(body));assert.ok(valid({op:'status'}));for(const x of [{...body,db:'private'}, {...body,threshold:NaN},{...body,min_trees:0},{...body,country:'evil'}, {op:'sql'}])assert.ok(!valid(x));});
test('reject unauthenticated and cross-site before spawn',async()=>{for(const [req,trusted] of [[request,false],[{...request,headers:{...request.headers,origin:'https://evil.example'}},true],[{...request,headers:{...request.headers,'x-ontbreeding-data-complete':'wrong'}},true]]){const r=res();await serveDataComplete(req,r,body,trusted,'DO_NOT_SPAWN',localGate);assert.equal(r.statusCode,403);}});
test('invalid task rejected before worker',async()=>{const r=res();await serveDataComplete(request,r,{...body,source:'x'},true,'DO_NOT_SPAWN',localGate);assert.equal(r.statusCode,400);});
test('missing real data fails closed through actual worker',async()=>{
 const {mkdtempSync,rmSync}=await import('node:fs'),{tmpdir}=await import('node:os'),{join}=await import('node:path'),{EventEmitter}=await import('node:events');
 const dir=mkdtempSync(join(tmpdir(),'dc-no-data-'));const previous=process.env.LOCALAPPDATA;process.env.LOCALAPPDATA=dir;
 try{const r=new EventEmitter();Object.assign(r,res());await serveDataComplete(request,r,{op:'status'},true,process.env.ONTBREED_TEST_PYTHON||(process.platform==='win32'?'python':'python3'),localGate);assert.equal(r.statusCode,422);assert.ok(!r.body.ok);}finally{if(previous===undefined)delete process.env.LOCALAPPDATA;else process.env.LOCALAPPDATA=previous;rmSync(dir,{recursive:true,force:true});}
});
