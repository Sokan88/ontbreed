// Read-only, approved contextual route projection. Never merges entity identities or emits causal edges.
import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
import {chainQuery} from './chain_service.mjs';
import {networkData} from './legacy/host_integration.mjs';
const canon=x=>JSON.stringify(x,(_,v)=>v&&typeof v==='object'&&!Array.isArray(v)?Object.fromEntries(Object.keys(v).sort().map(k=>[k,v[k]])):v);
const hash=x=>createHash('sha256').update(canon(x)).digest('hex');
const blocked=reason=>({status:'BLOCKED',reason,nodes:[],links:[],sources:[],automatic_inference:false,authoritative_release:false});
const stage=t=>({Accession:1,Inventory:1,Cultivar:1,PedigreeRecord:1,BreedingEvent:1,Study:1,Observation:2,ObservationVariable:2,Phenotype:2,PhysiologicalProcess:3,Metabolite:4,Gene:5,Transcript:5,Protein:5,AnnotationRecord:5,OrthologyRecord:5,ExpressionRecord:5,QTLRecord:6,AssociationRecord:6,Marker:6,GenomicLocation:6,Publication:7}[t]??2);
export async function projectRoute(routeId,{registry,query=networkData}={}){
 let base=chainQuery('route',{id:routeId});if(base.status!=='OK')return blocked('unknown research route');
 if(!registry||!registry.mapping_version||!registry.snapshot_sha256||!/^[a-f0-9]{64}$/i.test(registry.snapshot_sha256)||!registry.approved_by||!Array.isArray(registry.mappings))return blocked('trusted reviewed mapping registry and snapshot hash required');
 let maps=registry.mappings.filter(m=>m.route_id===routeId);if(maps.length>12)return blocked('route mapping limit 12; split approved queries');
 if(!maps.length)return {status:'DATA_GAP',reason:'no reviewed route mapping; records remain separate',nodes:[],links:[],sources:[],automatic_inference:false,authoritative_release:false};
 let nodes=new Map(),links=new Map(),sources=new Map(),issues=[],metadata=[],mappingIds=new Set(),keys=new Set(),baseN=new Set(base.nodes.map(n=>n.id));
 function insert(map,x){if(map.has(x.id)&&canon(map.get(x.id))!==canon(x))throw Error('conflicting stable ID: '+x.id);map.set(x.id,x)}
 for(const m of maps){
  const sig=canon([m.anchor_id,m.binding,m.key]);
  if(m.status!=='APPROVED'||m.relation!=='REVIEWED_RESEARCH_CONTEXT'||!m.mapping_id||!m.approval_ref||!m.approved_by||!m.provenance_ref||!m.scope||!m.source_version||!baseN.has(m.anchor_id)||!m.binding||!m.key||typeof m.key!=='object'||Array.isArray(m.key)||!Object.keys(m.key).length||Object.values(m.key).some(v=>v===null||typeof v==='object'||typeof v==='boolean'||String(v).trim()==='')||mappingIds.has(m.mapping_id)||keys.has(sig)){issues.push({mapping_id:m.mapping_id,status:'BLOCKED',reason:'unapproved/incomplete/duplicate mapping or invalid anchor/key'});continue}
  mappingIds.add(m.mapping_id);keys.add(sig);
  let result=await query({op:'neighbors',params:{binding:m.binding,key:m.key,limit:30}});
  if(!['OK','PARTIAL','DATA_GAP'].includes(result.status)){issues.push({mapping_id:m.mapping_id,status:result.status,reason:result.reason||'record unresolved'});continue}
  let roots=(result.nodes||[]).filter(n=>n.binding===m.binding&&canon(n.key)===canon(m.key));
  if(roots.length!==1||roots[0].source_version!==m.source_version||roots[0].snapshot_sha256!==registry.snapshot_sha256||result.nodes.some(n=>n.snapshot_sha256!==registry.snapshot_sha256)||result.sources?.some(s=>s.snapshot_sha256!==registry.snapshot_sha256)){issues.push({mapping_id:m.mapping_id,status:'BLOCKED',reason:'record key/source version/snapshot mismatch'});continue}
  let root=roots[0],deltaIds=new Set(result.nodes.map(n=>n.id)),deltaSrc=new Set((result.sources||[]).map(s=>s.id));
  if(result.nodes.some(n=>!n.id.startsWith('db:')||!deltaSrc.has(n.source_id))||(result.links||[]).some(e=>!deltaIds.has(e.source)||!deltaIds.has(e.target)||!deltaSrc.has(e.source_id)||e.kind!=='database'||e.authoritative_release!==false||e.automatic_inference!==false||e.snapshot_sha256!==registry.snapshot_sha256))return blocked('invalid projection contract; no partial merge');
  try{for(let s of result.sources||[])insert(sources,s);for(let n of result.nodes)insert(nodes,{...n,stage:stage(n.type)});for(let e of result.links||[])insert(links,e);
   insert(links,{id:'route-context:'+hash([registry.mapping_version,m.mapping_id,m.anchor_id,root.id,registry.snapshot_sha256]),source:m.anchor_id,target:root.id,predicate:'经审核的研究资料入口',kind:'workflow',statement:'已登记的科研语境关联；不是同一实体或因果关系。',scope:m.scope,locator:m.provenance_ref,source_id:root.source_id,limitations:'生产来源记录与论文对象保持不同ID；映射审核不等于科学事实签批。',mapping_id:m.mapping_id,approval_ref:m.approval_ref,automatic_inference:false,authoritative_release:false});
  }catch(e){return blocked(e.message)}
  metadata.push({mapping_id:m.mapping_id,anchor_id:m.anchor_id,record_id:root.id,source_version:m.source_version,approval_ref:m.approval_ref,provenance_ref:m.provenance_ref,scope:m.scope});
  if(result.status!=='OK')issues.push({mapping_id:m.mapping_id,status:'PARTIAL',reason:'record found; neighbor data missing/blocked',details:result.blocked||[]});
 }
 return {status:nodes.size?(issues.length?'PARTIAL':'OK'):(issues.length?'BLOCKED':'DATA_GAP'),route_id:routeId,snapshot_sha256:registry.snapshot_sha256,mapping_version:registry.mapping_version,nodes:[...nodes.values()],links:[...links.values()],sources:[...sources.values()],mappings:metadata,issues,automatic_inference:false,authoritative_release:false};
}
export async function trustedRouteProjection(params){
 if(!params||Object.keys(params).some(k=>k!=='id')||typeof params.id!=='string')return blocked('only route id allowed');
 const path=process.env.ONTBREED_GRAPH_ROUTE_MAPPINGS;if(!path)return blocked('ONTBREED_GRAPH_ROUTE_MAPPINGS not configured');
 try{let registry=JSON.parse(await readFile(path,'utf8'));return await projectRoute(params.id,{registry})}catch(e){return blocked('trusted registry or adapter error: '+e.message)}
}
