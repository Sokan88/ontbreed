"""Read-only virtual graph adapter. No production DB writes; no model; no name-based joins.
CLI: python production_adapter.py DB CONFIG OP [JSON_PARAMS]
Use a consistent SQLite snapshot and an owner-reviewed binding config. No biological truth certification.
"""
import argparse,sqlite3,json,hashlib,sys,re
from pathlib import Path
from urllib.parse import quote

def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def sha(p):
 h=hashlib.sha256()
 with open(p,'rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def qi(s):
 if not isinstance(s,str) or not s or '\x00' in s:raise ValueError('invalid identifier')
 return '"'+s.replace('"','""')+'"'
def okval(v):return v is not None and str(v).strip()!=''
class Adapter:
 def __init__(self,db,config):
  self.db=Path(db).resolve(strict=True);self.cfg=config;self.snapshot=config.get('snapshot_sha256');self.c=sqlite3.connect(self.db.as_uri()+'?mode=ro',uri=True);self.c.row_factory=sqlite3.Row;self.c.execute('PRAGMA query_only=ON');self.c.execute('BEGIN');self.schema={r['name']:[dict(x) for x in self.c.execute('PRAGMA table_info('+qi(r['name'])+')')] for r in self.c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall()};self.maps=config.get('bindings',{});self.joins=config.get('joins',[])
 def sidecar(self):
  import os
  p=os.environ.get('ONTBREED_SNAPSHOT_SIDECAR')
  return Path(p) if p else self.db.with_name(self.db.name+'.verified.json')
 def ensure_verified(self,force=False):
  if not self.snapshot:raise ValueError('snapshot hash missing or mismatched')
  st=self.db.stat();sc=self.sidecar()
  if not force:
   try:
    d=json.loads(sc.read_text(encoding='utf-8'))
    if d.get('sha256')==self.snapshot and d.get('size')==st.st_size and d.get('mtime_ns')==st.st_mtime_ns and d.get('ctime_ns')==st.st_ctime_ns:return d
   except Exception:pass
  h=sha(self.db)
  if h!=self.snapshot:raise ValueError('snapshot hash missing or mismatched')
  d={'sha256':h,'size':st.st_size,'mtime_ns':st.st_mtime_ns,'ctime_ns':st.st_ctime_ns,'verified_at':__import__('time').strftime('%Y-%m-%dT%H:%M:%S%z')}
  try:
   import os
   sc.parent.mkdir(parents=True,exist_ok=True)
   tmp=sc.with_name(sc.name+'.tmp')
   tmp.write_text(json.dumps(d,ensure_ascii=False),encoding='utf-8');os.replace(tmp,sc)
  except Exception:pass
  return d
 def check_contract(self):
  if not self.cfg.get('approved_by') or not self.cfg.get('mapping_version'):raise ValueError('owner-reviewed binding config required')
  for k,b in self.maps.items():
   if not b.get('enabled'):continue
   t=b['table'];cols={x['name'] for x in self.schema.get(t,[])}
   if not cols:raise ValueError('missing table '+t)
   if not b.get('key') or not b.get('source') or not b.get('source_version') or not b.get('source_manifest_ref'):raise ValueError('missing key/source/version/manifest: '+k)
   fields=set(b['key']+b['display']+b.get('filter_fields',[])+b.get('attributes',[]))
   if not fields<=cols:raise ValueError('missing columns '+k+': '+str(sorted(fields-cols)))
   if len(b['key'])!=len(set(b['key'])):raise ValueError('duplicate key field')
  return True
 def inspect(self):
  d=self.ensure_verified();return {'status':'OK','snapshot_sha256':d['sha256'],'schema':self.schema,'notice':'verified sidecar bound to size/mtime/ctime; standalone frozen snapshot required; not scientific validation'}
 def validate(self):
  self.ensure_verified(force=True)
  if Path(str(self.db)+'-wal').exists() and Path(str(self.db)+'-wal').stat().st_size:raise ValueError('active WAL: use SQLite backup API to create frozen snapshot')
  self.check_contract()
  return {'status':'OK','enabled_bindings':[k for k,v in self.maps.items() if v.get('enabled')],'binding_specs':{k:{'entity_type':v['entity_type'],'key':v['key'],'filter_fields':v.get('filter_fields',[]),'topic':v.get('topic')} for k,v in self.maps.items() if v.get('enabled')},'notice':'schema and snapshot validated, not biology'}
 def binding(self,k):
  b=self.maps.get(k)
  if not b or not b.get('enabled'):raise ValueError('binding not enabled '+str(k))
  return b
 def rows(self,k,filters,limit=30,offset=0):
  b=self.binding(k);allowed=set(b['key']+b.get('filter_fields',[]));
  if not isinstance(filters,dict) or not set(filters)<=allowed:raise ValueError('unapproved filters')
  if any(not okval(v) or isinstance(v,(dict,list,bool)) for v in filters.values()):raise ValueError('empty/invalid filter')
  limit=max(1,min(100,int(limit)));offset=max(0,min(1000000,int(offset)))
  sql='SELECT '+','.join(qi(x) for x in dict.fromkeys(b['key']+b['display']+b.get('filter_fields',[])+b.get('attributes',[])))+' FROM '+qi(b['table']);where=' AND '.join(qi(c)+'=?' for c in filters)
  if where:sql+=' WHERE '+where
  order=','.join(qi(x) for x in b['key']);sql+=' ORDER BY '+order+' LIMIT ? OFFSET ?'
  return [dict(r) for r in self.c.execute(sql,(*filters.values(),limit+1,offset))],limit
 def key_filter(self,b,row):return {x:row[x] for x in b['key']}
 def unique(self,k,key):
  b=self.binding(k)
  if set(key)!=set(b['key']) or any(not okval(v) for v in key.values()):return None,'UNRESOLVED'
  rs,_=self.rows(k,key,2)
  if len(rs)!=1:return None,'AMBIGUOUS' if len(rs)>1 else 'DATA_GAP'
  return rs[0],'OK'
 def object(self,k,row):
  b=self.binding(k);key=self.key_filter(b,row);ident=hashlib.sha256(canonical([b['source'],b['source_version'],b['table'],key]).encode()).hexdigest();src='local:'+hashlib.sha256(canonical([b['source'],b['source_version'],b['source_manifest_ref']]).encode()).hexdigest()[:20]
  return {'id':'db:'+k+':'+ident,'label':' · '.join(str(row[x]) for x in b['display'] if okval(row[x])) or canonical(key),'type':b['entity_type'],'entity_kind':b['entity_type'],'topic':b.get('topic','科研应用'),'description':'生产数据库原始记录；具体字段见 attributes。','research_use':'按来源键查阅、导出或执行经审核的关系查询。','limitations':'未批准为功能或因果事实；同名不等于同一实体。','search_terms':[str(row[x]) for x in b['display'] if okval(row[x])],'actions':['inspect','copy_context','export_context'],'binding':k,'key':key,'source_id':src,'source_record_id':canonical(key),'attributes':row,'source_version':b['source_version'],'snapshot_sha256':self.snapshot,'authority':'SOURCE_RECORD_ONLY'}
 def source(self,k,o):
  b=self.binding(k);return {'id':o['source_id'],'title':b['source'],'kind':'local_database','url':b.get('source_url',''),'source_version':b['source_version'],'manifest_ref':b['source_manifest_ref'],'snapshot_sha256':self.snapshot}
 def query(self,k,filters,limit=30,offset=0):
  offset=max(0,min(1000000,int(offset)));rs,limit=self.rows(k,filters,limit,offset);objs=[];rejected=[]
  for row in rs[:limit]:
   key=self.key_filter(self.binding(k),row);one,status=self.unique(k,key)
   if status!='OK':rejected.append({'key':key,'status':status});continue
   objs.append(self.object(k,one))
  return {'status':'PARTIAL' if rejected else ('OK' if objs else 'DATA_GAP'),'nodes':objs,'links':[],'sources':list({o['source_id']:self.source(k,o) for o in objs}.values()),'rejected':rejected,'next_offset':offset+limit if len(rs)>limit else None,'automatic_inference':False}
 def neighbors(self,k,key,limit=30):
  row,status=self.unique(k,key)
  if status!='OK':return {'status':status,'nodes':[],'links':[],'sources':[],'automatic_inference':False}
  root=self.object(k,row);nodes={root['id']:root};sources={root['source_id']:self.source(k,root)};edges=[];blocked=[];limit=max(1,min(100,int(limit)))
  # Only deterministic structural/record relations, not arbitrary scientific claims.
  allowed={('Gene','has_transcript','Transcript'),('Accession','has_inventory','Inventory'),('Inventory','has_observation','Observation'),('Observation','uses_variable','ObservationVariable'),('Observation','recorded_in','Study'),('QTLRecord','reported_in','Publication'),('AssociationRecord','reported_in','Publication'),('Marker','located_on','GenomicLocation'),('Gene','has_annotation_record','AnnotationRecord'),('Gene','has_orthology_record','OrthologyRecord'),('Accession','has_pedigree_record','PedigreeRecord'),('Gene','has_expression_record','ExpressionRecord')}
  for j in self.joins:
   if not j.get('enabled') or k not in (j.get('subject'),j.get('object')):continue
   try:
    sb=self.binding(j['subject']);ob=self.binding(j['object']);sig=(sb['entity_type'],j['predicate'],ob['entity_type'])
    if sig not in allowed or j.get('status')!='APPROVED' or not j.get('approval_ref') or not j.get('provenance_ref'):raise ValueError('join signature or approval missing')
    pairs=j.get('pairs',[])
    if not pairs or any(len(p)!=2 for p in pairs):raise ValueError('explicit key pairs required')
    if len({p[0] for p in pairs})!=len(pairs) or len({p[1] for p in pairs})!=len(pairs):raise ValueError('duplicated key column')
    # Require foreign-key identity evidence and compatible scope; never accept name equality.
    forbidden={'name','label','cultivar','accename','symbol','description','trait','trait name','organism'}
    if any(str(c).lower() in forbidden for p in pairs for c in p):raise ValueError('name/trait-based join forbidden')
    if j.get('identity_basis') not in ('SOURCE_FOREIGN_KEY','APPROVED_CROSSWALK'):raise ValueError('identity basis missing')
    if sig==('Gene','has_transcript','Transcript') and not (sb.get('assembly') and sb.get('assembly')==ob.get('assembly') and sb.get('taxon') and sb.get('taxon')==ob.get('taxon')):raise ValueError('taxon/assembly mismatch')
    if (sb['source'],sb['source_version'])!=(ob['source'],ob['source_version']) and j.get('identity_basis')!='APPROVED_CROSSWALK':raise ValueError('cross-source relation requires approved crosswalk')
    card=j.get('cardinality'); sk={p[0] for p in pairs}; ok={p[1] for p in pairs}
    if card not in ('1:N','N:1','1:1') or (card in ('1:N','1:1') and sk!=set(sb['key'])) or (card in ('N:1','1:1') and ok!=set(ob['key'])):raise ValueError('complete unique endpoint key and explicit cardinality required')
    if sig[1] in ('has_annotation_record','has_orthology_record','has_expression_record') and not j.get('genomic_identity_ref'):raise ValueError('genomic identity evidence missing')
    if sig[1] in ('has_observation','has_expression_record','has_pedigree_record') and not j.get('sample_identity_ref'):raise ValueError('sample identity not verified')
    direct=k==j['subject'];other=j['object'] if direct else j['subject'];left=[p[0 if direct else 1] for p in pairs];right=[p[1 if direct else 0] for p in pairs]
    if any(x not in row or not okval(row[x]) for x in left):raise ValueError('missing join key')
    filters=dict(zip(right,[row[x] for x in left]));rr,cap=self.rows(other,filters,limit)
    for candidate in rr[:cap]:
     ck=self.key_filter(self.binding(other),candidate);r,st=self.unique(other,ck)
     if st!='OK':blocked.append({'join':j['id'],'status':st,'key':ck});continue
     o=self.object(other,r);s,t=(root,o) if direct else (o,root)
     # Cardinality/identity preserved by distinct canonical record keys, no guessed sameAs.
     eid='dbedge:'+hashlib.sha256(canonical([j['id'],s['id'],t['id'],self.snapshot]).encode()).hexdigest();nodes[o['id']]=o;sources[o['source_id']]=self.source(other,o)
     edges.append({'id':eid,'source':s['id'],'target':t['id'],'kind':'database','predicate':j['predicate'],'source_id':s['source_id'],'additional_source_ids':[t['source_id']],'locator':canonical({'subject_key':s['key'],'object_key':t['key'],'join':j['id']}),'statement':'依据已登记的来源键关系返回实际记录。','limitations':'结构或来源记录关系，不是因果或功能验证。','semantic_status':'SOURCE_RELATION_ONLY','source_version':self.cfg['mapping_version'],'snapshot_sha256':self.snapshot,'approval_ref':j['approval_ref'],'provenance_ref':j['provenance_ref'],'automatic_inference':False,'authoritative_release':False,'actions':['inspect','copy_context','export_context']})
    if len(rr)>cap:blocked.append({'join':j['id'],'status':'TRUNCATED'})
   except (ValueError,KeyError,sqlite3.Error) as e:blocked.append({'join':j.get('id'),'status':'BLOCKED','reason':str(e)})
  return {'status':'PARTIAL' if blocked else ('OK' if edges else 'DATA_GAP'),'nodes':list(nodes.values()),'links':edges,'sources':list(sources.values()),'blocked':blocked,'automatic_inference':False}
def main():
 ap=argparse.ArgumentParser();ap.add_argument('db');ap.add_argument('config');ap.add_argument('op',choices=['inspect','validate','query','neighbors']);ap.add_argument('params',nargs='?',default='{}');args=ap.parse_args()
 try:
  a=Adapter(args.db,json.loads(Path(args.config).read_text(encoding='utf-8')));p=json.loads(args.params)
  if args.op=='inspect':out=a.inspect()
  elif args.op=='validate':out=a.validate()
  else:
   a.ensure_verified();a.check_contract();out={'query':lambda:a.query(p['binding'],p.get('filters',{}),p.get('limit',30),p.get('offset',0)),'neighbors':lambda:a.neighbors(p['binding'],p['key'],p.get('limit',30))}[args.op]()
  print(json.dumps(out,ensure_ascii=False,allow_nan=False))
 except Exception as e:print(json.dumps({'status':'BLOCKED','reason':str(e),'automatic_inference':False},ensure_ascii=False));sys.exit(2)
if __name__=='__main__':main()
