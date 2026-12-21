"""Local-only onboarding: inspect actual snapshot, report key integrity, create pending route mapping from returned record. Never approve or modify DB."""
import argparse, json, sys, hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent/'legacy'))
from production_adapter import Adapter, qi, sha
ROOT=Path(__file__).parent

def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,obj):
 p=Path(p)
 with p.open('x',encoding='utf-8') as f:json.dump(obj,f,ensure_ascii=False,indent=2)
def inspect(db,cfg):
 a=Adapter(db,cfg); out=a.inspect(); rows=[]
 for name,b in a.maps.items():
  t=b['table']; cols={x['name'] for x in a.schema.get(t,[])}; keys=b.get('key',[])
  fields=set(keys+b.get('display',[])+b.get('filter_fields',[])+b.get('attributes',[]))
  r={'binding':name,'table':t,'enabled':bool(b.get('enabled')),'candidate_key':keys,'missing_columns':sorted(fields-cols),'status':'PENDING_REVIEW'}
  if not cols:r['status']='MISSING_TABLE'
  else:
   r['row_count']=a.c.execute('SELECT count(*) FROM '+qi(t)).fetchone()[0]
   if not keys or not set(keys)<=cols:r['status']='KEY_NOT_CONFIGURED'
   else:
    ks=','.join(map(qi,keys)); bad=' OR '.join(qi(k)+' IS NULL OR trim(CAST('+qi(k)+' AS TEXT))=\'\'' for k in keys)
    r['empty_key_rows']=a.c.execute('SELECT count(*) FROM '+qi(t)+' WHERE '+bad).fetchone()[0]
    r['duplicate_key_groups']=a.c.execute('SELECT count(*) FROM (SELECT '+ks+' FROM '+qi(t)+' GROUP BY '+ks+' HAVING count(*)>1)').fetchone()[0]
    if r['empty_key_rows'] or r['duplicate_key_groups']:r['status']='KEY_CONFLICT'
    elif r['missing_columns']:r['status']='MISSING_COLUMNS'
    else:r['status']='STRUCTURAL_CANDIDATE_ONLY'
  rows.append(r)
 out['binding_inventory']=rows; out['unbound_tables']=sorted(set(a.schema)-{v['table'] for v in a.maps.values()});out['approval']='NONE';return out

def pending(query_result,route,anchor):
 d=load(ROOT/'breeding_graph.json');r=next((r for r in d['routes'] if r['id']==route),None)
 if not r or anchor not in r['nodes']:raise ValueError('unknown route or anchor not in route')
 result=load(query_result); nodes=result.get('nodes',[])
 if result.get('status') not in ['OK','PARTIAL','DATA_GAP'] or len(nodes)!=1:raise ValueError('provide a real query result containing exactly one record')
 n=nodes[0];key=n.get('key'); snapshot=n.get('snapshot_sha256');src=n.get('source_version');binding=n.get('binding');
 if not isinstance(key,dict) or not key or not snapshot or not src or not binding or not n.get('id','').startswith('db:'):raise ValueError('incomplete source record')
 mid='pending:'+hashlib.sha256(json.dumps([route,anchor,binding,key,snapshot],sort_keys=True,ensure_ascii=False).encode()).hexdigest()[:24]
 return {'snapshot_sha256':snapshot,'mapping_version':None,'approved_by':None,'mappings':[{'mapping_id':mid,'route_id':route,'anchor_id':anchor,'binding':binding,'key':key,'source_version':src,'relation':'REVIEWED_RESEARCH_CONTEXT','status':'PENDING','approval_ref':None,'approved_by':None,'provenance_ref':None,'scope':None}],'review_note':'Candidate from query response. Verify actual source row, relevance, scope and approval before merging into trusted local registry. Not a sameAs or causal edge.'}

def main():
 ap=argparse.ArgumentParser();sub=ap.add_subparsers(dest='cmd',required=True)
 s=sub.add_parser('inspect');s.add_argument('db');s.add_argument('config');s.add_argument('output')
 s=sub.add_parser('query');s.add_argument('db');s.add_argument('config');s.add_argument('params_file');s.add_argument('output')
 s=sub.add_parser('neighbors');s.add_argument('db');s.add_argument('config');s.add_argument('params_file');s.add_argument('output')
 s=sub.add_parser('pending');s.add_argument('query_result');s.add_argument('route');s.add_argument('anchor');s.add_argument('output')
 a=ap.parse_args()
 if a.cmd=='inspect':out=inspect(a.db,load(a.config))
 elif a.cmd=='pending':out=pending(a.query_result,a.route,a.anchor)
 else:
  db=Adapter(a.db,load(a.config));db.validate();p=load(a.params_file)
  out=db.query(p['binding'],p.get('filters',{}),p.get('limit',30),p.get('offset',0)) if a.cmd=='query' else db.neighbors(p['binding'],p['key'],p.get('limit',30))
 write(a.output,out);print(json.dumps({'output':str(a.output),'status':out.get('status','PENDING'),'note':'no approval granted'},ensure_ascii=False))
if __name__=='__main__':main()
