import {readFileSync} from 'node:fs';
const data=JSON.parse(readFileSync(new URL('./breeding_graph.json',import.meta.url),'utf8'));
const N=new Map(data.nodes.map(x=>[x.id,x])),E=new Map(data.links.map(x=>[x.id,x]));
export function chainQuery(op,p={}){
 if(!p||typeof p!=='object')return {status:'BLOCKED'};
 if(op==='routes')return {status:'OK',routes:data.routes.map(({id,title,group,gaps,source_ids})=>({id,title,group,gaps,source_ids}))};
 if(op==='resolve'){let q=String(p.q||'').trim().toLowerCase();return {status:q?'OK':'DATA_GAP',nodes:q?data.nodes.filter(n=>[n.label,n.id,n.description].join(' ').toLowerCase().includes(q)).slice(0,30):[]};}
 if(op==='object'){let node=N.get(p.id);if(!node)return {status:'DATA_GAP'};return {status:'OK',node,routes:data.routes.filter(r=>r.nodes.includes(node.id)).map(r=>({id:r.id,title:r.title})),links:data.links.filter(e=>e.source===node.id||e.target===node.id)};}
 if(op==='edge'){let e=E.get(p.id);return e?{status:'OK',edge:e,sources:data.sources.filter(s=>s.id===e.source_id)}:{status:'DATA_GAP'};}
 if(!['route','evaluate'].includes(op))return {status:'BLOCKED',reason:'unknown operation'};
 let r=data.routes.find(r=>r.id===p.id);if(!r)return {status:'DATA_GAP'};
 let nodes=r.nodes.map(id=>N.get(id)),links=r.links.map(id=>E.get(id)),sources=data.sources.filter(s=>r.source_ids.includes(s.id));
 return {status:'OK',route:r,nodes,links,sources,dossier:data.dossiers?.[r.id],research_tables:(data.research_tables||[]).filter(t=>data.dossiers?.[r.id]?.table_ids.includes(t.id)),scientific_evidence:links.filter(e=>e.kind==='study'),data_records:links.filter(e=>e.kind==='database'),gaps:r.gaps,automatic_inference:false,authoritative_release:false,notice:'Route is a research workflow, not a proof. Evaluate returns evidence and explicit gaps, not a breeding recommendation.'};
}
