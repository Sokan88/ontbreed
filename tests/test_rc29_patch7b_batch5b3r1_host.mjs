import test from 'node:test';
import assert from 'node:assert/strict';
import {apply} from '../public_research_tools/index.js';
import {TOOL} from '../workbench_runtime/p7b5b3_public.mjs';
test('native scope setup before registration, deny any other tool, reverse disposal',()=>{
 const events=[];let guard,cleanup;
 apply({tools:{restrict(x){assert.deepEqual(x,{allow:[]});events.push('restrict');return()=>events.push('-restrict');},guard(g){guard=g;events.push('guard');return()=>events.push('-guard');},register(t){assert.equal(t.name,TOOL);events.push('register');return()=>events.push('-register');}},effect(f){cleanup=f();}});
 assert.deepEqual(events,['restrict','guard','register']);assert.equal(guard({name:TOOL}),undefined);
 for(const name of ['run_code','canary','shell','fs','ont_private',undefined])assert.equal(guard({name}),'PUBLIC_RESEARCH_PRESET_DENIES_TOOL');
 cleanup();cleanup();assert.deepEqual(events,['restrict','guard','register','-register','-guard','-restrict']);
});
test('missing native APIs or global scope rejection fails before any registration',()=>{
 let calls=0;assert.throws(()=>apply({tools:{register(){calls++;}},effect(){}}),/NATIVE_SCOPE/);
 assert.throws(()=>apply({tools:{restrict(){throw Error('global scope');},guard(){calls++;},register(){calls++;}},effect(){}}),/global scope/);assert.equal(calls,0);
});
test('partial native setup rollback',()=>{
 let undone=0;assert.throws(()=>apply({tools:{restrict(){return()=>undone++;},guard(){throw Error('guard failure');},register(){assert.fail();}},effect(){}}),/guard failure/);assert.equal(undone,1);
});
test('scope-owned restriction may have no explicit disposer; guard and tool still cleaned',()=>{
 let disposed=0,cleanup;
 apply({tools:{restrict(){},guard(){return()=>disposed++;},register(){return()=>disposed++;}},effect(f){cleanup=f();}});
 cleanup();assert.equal(disposed,2);
});
