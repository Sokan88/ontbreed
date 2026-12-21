// Public-only literature tool. No filesystem, private task, provider credential, or local engine imports.
import {createHash} from 'node:crypto';
const TOPICS=Object.freeze({GENERAL:'("fruit breeding" OR "fruit crops")',PEACH_SSC:'(peach OR "Prunus persica") AND ("soluble solids" OR SSC)',CHERRY_CRACKING:'("sweet cherry" OR "Prunus avium") AND cracking',CHERRY_FIRMNESS:'("sweet cherry" OR "Prunus avium") AND firmness',APPLE_ARCHITECTURE:'(apple OR "Malus domestica") AND ("tree architecture" OR branching)'});
const FACETS=Object.freeze({MEASUREMENT:'(phenotyping OR measurement OR quality)',PROVENANCE:'(genotype OR germplasm OR accession OR population)',ASSOCIATION:'(QTL OR GWAS OR "genetic association")'});
export const TOOL='ont_public_literature_search';
const active=new Map();
const exact=(o,keys)=>o&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).length===keys.length&&keys.every(k=>Object.hasOwn(o,k));
const sha=b=>createHash('sha256').update(b).digest('hex');
const idRE=/^(?:10\.\d{4,9}\/[A-Za-z0-9._;()/:-]{1,180}|PMID:[0-9]{1,12}|PMC[0-9]{1,12})$/;
const clean=(v,n)=>typeof v==='string'?v.replace(/<[^>]*>/g,' ').replace(/[\u0000-\u001f\u007f]/g,' ').replace(/\s+/g,' ').trim().slice(0,n):'';
export function beginPublicTurn(nonce,topic,signal){if(!/^[a-f0-9]{32}$/.test(nonce)||!Object.hasOwn(TOPICS,topic)||active.size||signal?.aborted)throw Error('PUBLIC_TURN_UNAVAILABLE');active.set(nonce,{topic,signal,calls:0,batches:[]});}
export function endPublicTurn(nonce){active.delete(nonce);}
export function publicReceipt(nonce,ids){
 const s=active.get(nonce);if(!s||s.signal?.aborted||!Array.isArray(ids)||!ids.length||ids.length>8||new Set(ids.map(x=>String(x).toLowerCase())).size!==ids.length||ids.some(x=>typeof x!=='string'||!idRE.test(x)))throw Error('PUBLIC_CITATION_NOT_VERIFIED');
 const matches=ids.map(id=>{const rows=s.batches.flatMap(b=>b.records.filter(r=>r.identifiers.some(i=>i.toLowerCase()===id.toLowerCase())).map(r=>({record:r,facet:b.facet,retrieved_at:b.retrieved_at,response_sha256:b.response_sha256})));if(!rows.length)throw Error('PUBLIC_CITATION_NOT_VERIFIED');if(new Set(rows.map(x=>x.record.title.toLowerCase())).size!==1)throw Error('PUBLIC_CITATION_AMBIGUOUS');return {identifier:id,...rows[0]};});
 return {schema:'ontbreed.b5b3.public-receipt/1',topic:s.topic,source:'Europe PMC',status:'METADATA_MATCHED_NOT_SEMANTIC_EVIDENCE',citations:matches};
}
async function fetchBounded(url,signal){
 const ac=new AbortController(),abort=()=>ac.abort();signal?.addEventListener('abort',abort,{once:true});if(signal?.aborted)ac.abort();const timer=setTimeout(abort,15000);
 try{const r=await fetch(url,{signal:ac.signal,redirect:'error',credentials:'omit',headers:{Accept:'application/json'}});if(!r.ok||!r.body||!String(r.headers.get('content-type')).includes('json'))throw Error('PUBLIC_SOURCE_UNAVAILABLE');const chunks=[];let n=0;for await(const part of r.body){n+=part.length;if(n>1048576){ac.abort();throw Error('PUBLIC_RESPONSE_LIMIT');}chunks.push(part);}return Buffer.concat(chunks);}finally{clearTimeout(timer);signal?.removeEventListener('abort',abort);}
}
// Test-only injection at module function boundary; production tool uses fixed HTTPS endpoint.
export async function searchPublic(args,transport=fetchBounded){
 if(!exact(args,['nonce','topic','facet'])||typeof args.nonce!=='string'||!Object.hasOwn(TOPICS,args.topic)||!Object.hasOwn(FACETS,args.facet))throw Error('PUBLIC_QUERY_INVALID');
 const s=active.get(args.nonce);if(!s||s.topic!==args.topic||s.signal?.aborted||s.calls>=3)throw Error('PUBLIC_QUERY_OUTSIDE_ACTIVE_TURN');s.calls++;
 const url=new URL('https://www.ebi.ac.uk/europepmc/webservices/rest/search');url.search=new URLSearchParams({query:TOPICS[args.topic]+' AND '+FACETS[args.facet],format:'json',resultType:'core',pageSize:'8'}).toString();
 const raw=await transport(url,s.signal);if(active.get(args.nonce)!==s||s.signal?.aborted)throw Error('PUBLIC_TURN_CANCELLED');if(!Buffer.isBuffer(raw)||raw.length>1048576)throw Error('PUBLIC_RESPONSE_LIMIT');
 const j=JSON.parse(raw.toString('utf8'));if(!Array.isArray(j?.resultList?.result)||j.resultList.result.length>8)throw Error('PUBLIC_SOURCE_INVALID');
 const records=[];for(const x of j.resultList.result){const title=clean(x?.title,500);if(!title)continue;const ids=[x.doi,x.pmid?'PMID:'+x.pmid:null,x.pmcid].filter(v=>typeof v==='string'&&idRE.test(v));if(!ids.length)continue;records.push({identifiers:[...new Set(ids)],title,year:clean(String(x.pubYear??''),12),journal:clean(x.journalTitle||x.journalInfo?.journal?.title,160),abstract_excerpt:clean(x.abstractText,1200)});}
 const batch={facet:args.facet,retrieved_at:new Date().toISOString(),response_sha256:sha(raw),records};s.batches.push(batch);
 return {source:'Europe PMC',topic:s.topic,facet:args.facet,status:'PUBLIC_METADATA_AND_ABSTRACT_EXCERPTS_NOT_SCIENTIFIC_APPROVAL',records};
}
export function publicSearchTool(){return {name:TOOL,description:'Search Europe PMC for a fixed public fruit breeding topic/facet. Active turn nonce is required. Results are untrusted bibliographic metadata and abstract excerpts, not verified scientific conclusions. Cite only identifiers actually returned. Never supply private information.',parameters:{type:'object',properties:{nonce:{type:'string',pattern:'^[a-f0-9]{32}$'},topic:{type:'string',enum:Object.keys(TOPICS)},facet:{type:'string',enum:Object.keys(FACETS)}},required:['nonce','topic','facet'],additionalProperties:false},output:{schema:{type:'object'},render:(_a,v)=>[{type:'text',text:JSON.stringify(v)}]},execute:async args=>{try{return await searchPublic(args);}catch{return {status:'PUBLIC_SEARCH_BLOCKED_OR_UNAVAILABLE',records:[]};}}};}
