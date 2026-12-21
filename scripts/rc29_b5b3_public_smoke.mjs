import {randomUUID} from 'node:crypto';
import {beginPublicTurn,endPublicTurn,publicSearchTool,publicReceipt} from '../workbench_runtime/p7b5b3_public.mjs';
const nonce=randomUUID().replaceAll('-','');const topic='PEACH_SSC';
try{
 beginPublicTurn(nonce,topic);
 const r=await publicSearchTool().execute({nonce,topic,facet:'ASSOCIATION'});
 const id=r.records?.[0]?.identifiers?.[0];if(!id)throw Error('NO_PUBLIC_RECORD');
 const receipt=publicReceipt(nonce,[id]);
 console.log(JSON.stringify({status:'PUBLIC_NETWORK_METADATA_MATCHED',source:receipt.source,identifier:id,records:r.records.length,real_model:false,live_guard_verified:false,scientific_acceptance:0}));
}catch{console.error(JSON.stringify({status:'PUBLIC_NETWORK_BLOCKED_OR_UNAVAILABLE',real_model:false}));process.exitCode=1;}finally{endPublicTurn(nonce);}
