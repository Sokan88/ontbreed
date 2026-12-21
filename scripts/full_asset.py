#!/usr/bin/env python3
"""Historical asset orchestration: exact source/rights, new local workspace, bounded probes.
No redistribution or general Agent DB mount is granted by this module.
"""
from __future__ import annotations
import argparse, contextlib, datetime, hashlib, json, os, re, shutil, sys, zipfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts import product_live_setup as pl
from resource_manager import manager, actions, p7_evidence
from scripts.rc29_patch6 import recipes, registry
from scripts.rc29_patch7b import resolve_db_pin, validate_db
from scripts.rc29_patch7 import pinned
SHA=re.compile(r'[0-9a-f]{64}\Z')
OPS=('qtl','marker','sequence','region','annotations','literature')
# Logical table -> registered source tables served by engine/resource_compat.py read-only views.
COMPAT_ALIASES={'gdr_qtl':('apple_qtl','gdr_qtl_catalog'),'gdr_marker':('gddh13_marker',)}
META={'rm_resource','rm_active','rm_table','rm_prev','rm_event','rm_license','sqlite_sequence','sqlite_stat1','sqlite_stat4'}

def need(x,msg):
    if not x:raise ValueError(msg)
def load(p):return pl.load(p)
def sha(p):return manager.sha256_file(p)
def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def dump(p,x):pl.write_new(p,x)
def local(p,exists=True):return pl.local(p,exists)
def catalog():return recipes(ROOT)
def safe_tree(p):
    p=local(p);need(p.is_file() or p.is_dir(),'NOT_FILE_OR_DIRECTORY')
    if p.is_dir():
        for q in p.rglob('*'):
            need(not q.is_symlink() and not getattr(q,'is_junction',lambda:False)() and (q.is_dir() or q.is_file()),'LINKED_OR_SPECIAL_INPUT')
    return p

def inventory(roots):
    """Search specified roots only; name/size prefilter, actual content hash; no automatic authorization."""
    cat=catalog(); index={};dirs={};roots=[local(p) for p in roots];need(all(p.is_dir() for p in roots),'DIRECTORY_ROOT_REQUIRED')
    wanted={r['source'].get('file_name') for _,r in cat.values()};wanted|={x[0] for x in pl.PINS.values()}
    for root in roots:
        for dp,ds,fs in os.walk(root,followlinks=False):
            base=Path(dp);ds[:]=[d for d in ds if not (base/d).is_symlink() and not getattr(base/d,'is_junction',lambda:False)()]
            if base.name in wanted:dirs.setdefault(base.name,[]).append(base)
            for f in fs:
                p=base/f
                if f in wanted and not p.is_symlink():index.setdefault(f,[]).append(p)
    result=[];hashes={}
    for rid,(rp,r) in sorted(cat.items()):
        s=r['source'];name=s.get('file_name');pin=s.get('expected_sha256');matches=[];mismatch=0
        if name and pin:
            for p in [*index.get(name,[]),*dirs.get(name,[])]:
                try:
                    if s.get('bytes') and (not p.is_file() or p.stat().st_size!=s['bytes']):mismatch+=1;continue
                    key=str(p);h=hashes.get(key)
                    if h is None:h=hashes[key]=manager.sha256_path(safe_tree(p))
                    if h!=pin:mismatch+=1;continue
                    verify_source(r,p);matches.append(str(p))
                except (OSError,ValueError):mismatch+=1
        result.append({'resource_id':rid,'recipe_file':rp.name,'recipe_sha256':sha(rp),'expected_sha256':pin,'file_name':name,'matches':sorted(set(matches)),'name_matches_rejected':mismatch,'status':'EXACT_SOURCE_FOUND_RIGHTS_NOT_REVIEWED' if matches else 'SOURCE_NOT_FOUND_IN_SELECTED_ROOTS','tables':r['tables'],'redistribute':'NOT_AUTHORIZED_BY_INVENTORY'})
    graphs={}
    for kind,(name,n,h) in pl.PINS.items():
        graphs[kind]=[str(p) for p in index.get(name,[]) if p.stat().st_size==n and sha(p)==h]
    return {'schema':'ontbreed.full-asset.inventory/1','resources':result,'historical_graph_files':graphs,'note':'Private paths; never publish. Named directory candidates only; use explicit source for renamed directories. ZIP graph archives can be inspected with graph-probe.'}

def graph_probe(path):
    p=local(path);out={}
    need(zipfile.is_zipfile(p),'GRAPH_ARCHIVE_REQUIRED')
    with zipfile.ZipFile(p) as z:
        for k,(n,size,pin) in pl.PINS.items():
            hits=[i.filename for i in z.infolist() if not i.is_dir() and i.filename.replace('\\','/').rsplit('/',1)[-1]==n and i.file_size==size and hashlib.sha256(z.read(i)).hexdigest()==pin]
            out[k]={'matches':hits,'sha256':pin,'status':'EXACT_BYTES_FOUND' if hits else 'MISSING'}
    return {'status':'EXACT_GRAPH_BYTES_ONLY' if all(x['matches'] for x in out.values()) else 'PARTIAL','assets':out,'display_authorized':False,'redistribution_authorized':False}

def verify_source(r,p):
    p=safe_tree(p);s=r['source'];need(manager.sha256_path(p)==s.get('expected_sha256'),'SOURCE_PIN_MISMATCH:'+r['resource_id'])
    for aux in s.get('auxiliary',[]):
        a=local(p.with_name(aux['file_name']));need(a.is_file() and sha(a)==aux['expected_sha256'],'AUXILIARY_PIN_MISMATCH')
    return p

def validate_license(r,p,pin):
    p=local(p);need(p.is_file() and SHA.fullmatch(pin or '') and sha(p)==pin,'LICENSE_PIN_MISMATCH')
    raw=load(p);need(not any(x in json.dumps(raw,ensure_ascii=False).upper() for x in ('TEST_ONLY','NOT_LEGAL_CLEARANCE','SYNTHETIC','FIXTURE')),'TEST_LICENSE_FORBIDDEN')
    lic=manager.license_check(r,p);need(lic['status']=='OK','LICENSE_REVIEW_REQUIRED:'+r['resource_id'])
    need(actions._permission(json.dumps(lic),'local_display')['status']=='OK','LOCAL_DISPLAY_DENIED')
    return p

def parse_plan(path):
    plan=load(local(path));need(set(plan)=={'schema','resources','graph'} and plan['schema']=='ontbreed.full-asset.plan/1','PLAN_SCHEMA')
    need(isinstance(plan['resources'],list) and 1<=len(plan['resources'])<=100,'RESOURCE_PLAN_EMPTY_OR_TOO_LARGE');cat=catalog();seen=set();owners={};inputs=[]
    for x in plan['resources']:
        need(set(x)=={'resource_id','source','license_record','license_sha256','recipe_sha256'},'RESOURCE_PLAN_FIELDS');rid=x['resource_id'];need(rid in cat and rid not in seen,'UNKNOWN_OR_DUPLICATE_RESOURCE');seen.add(rid)
        rp,r=cat[rid];need(sha(rp)==x['recipe_sha256'],'RECIPE_PIN_MISMATCH:'+rid)
        for t in r['tables']:
            need(t not in owners,'TABLE_OWNERSHIP_COLLISION:'+t);owners[t]=rid
        p=verify_source(r,x['source']);l=validate_license(r,x['license_record'],x['license_sha256']);inputs.append((rid,rp,r,p,l,x['license_sha256']))
    # Honour original declared recipe dependencies before any installation.
    ordered=[];active=set();pending=list(inputs)
    while pending:
        ready=[x for x in pending if set(x[2].get('requires',[]))<=active]
        need(ready,'MISSING_OR_CYCLIC_RECIPE_DEPENDENCY:'+','.join(x[0] for x in pending))
        for x in ready:ordered.append(x);active.add(x[0]);pending.remove(x)
    inputs=ordered
    g=plan['graph'];need(g is None or isinstance(g,dict) and set(g)=={'sources','authorization'} and isinstance(g['sources'],list) and bool(g['sources']),'GRAPH_PLAN_SCHEMA')
    if g:
        a=pl.graph_rights(load(local(g['authorization'])));need(set(a['assets'])==set(pl.PINS),'COMPLETE_GRAPH_REVIEW_REQUIRED')
        for p in g['sources']:local(p)
    return inputs,g

def make_plan(inv,license_root,selected,graph_sources=None,graph_authorization=None):
    """Prepare only explicit selected resources with exact existing reviewed records. No approval minted."""
    inv=load(local(inv));need(inv.get('schema')=='ontbreed.full-asset.inventory/1','INVENTORY_SCHEMA');entries={x['resource_id']:x for x in inv['resources']};cat=catalog()
    root=local(license_root);need(root.is_dir(),'LICENSE_DIRECTORY_REQUIRED');need(selected and len(set(selected))==len(selected),'EXPLICIT_UNIQUE_SELECTION_REQUIRED')
    approvals={}
    for p in sorted(root.glob('*.json')):
        try:
            p=local(p);x=load(p);rid=x.get('resource_id')
            if rid in selected:approvals.setdefault(rid,[]).append(p)
        except (ValueError,OSError,AttributeError):continue
    out=[]
    for rid in selected:
        need(rid in cat and rid in entries,'UNKNOWN_RESOURCE:'+rid);rp,r=cat[rid];e=entries[rid]
        need(e['recipe_sha256']==sha(rp) and e['matches'],'EXACT_SOURCE_REQUIRED:'+rid)
        # Duplicate exact source bytes are interchangeable; validate every chosen source incl. auxiliary.
        source=verify_source(r,e['matches'][0]);ls=approvals.get(rid,[]);need(len(ls)==1,'EXACTLY_ONE_REVIEW_RECORD_REQUIRED:'+rid);lp=ls[0];pin=sha(lp);validate_license(r,lp,pin)
        out.append({'resource_id':rid,'source':str(source),'license_record':str(lp),'license_sha256':pin,'recipe_sha256':sha(rp)})
    need(bool(graph_sources)==bool(graph_authorization),'GRAPH_SOURCES_AND_AUTHORIZATION_REQUIRED_TOGETHER')
    g={'sources':[str(local(p)) for p in graph_sources],'authorization':str(local(graph_authorization))} if graph_sources else None
    return {'schema':'ontbreed.full-asset.plan/1','resources':out,'graph':g}

def copy_input(src,dst):
    if src.is_dir():shutil.copytree(src,dst)
    else:dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(src,dst)

def make_local_kit(plan,out):
    """Same operator storage kit, not a transferable/redistributable release."""
    inputs,g=parse_plan(plan);out=local(out,False);need(not out.exists(),'NEW_KIT_REQUIRED')
    for _,_,_,src,_,_ in inputs:need(not (src.is_dir() and src in out.parents),'OUTPUT_INSIDE_SOURCE')
    out.mkdir(parents=True);rows=[]
    for rid,rp,r,src,lic,lpin in inputs:
        base=out/'sources'/rid;base.mkdir(parents=True);dst=base/src.name;copy_input(src,dst)
        for aux in r['source'].get('auxiliary',[]):copy_input(src.with_name(aux['file_name']),base/aux['file_name'])
        lp=base/'review.json';need(lp!=dst,'SOURCE_NAME_COLLISION');shutil.copyfile(lic,lp);verify_source(r,dst);validate_license(r,lp,lpin)
        rows.append({'resource_id':rid,'source':dst.relative_to(out).as_posix(),'license_record':lp.relative_to(out).as_posix(),'license_sha256':lpin,'recipe_sha256':sha(rp)})
    gr=None
    if g:
        r=pl.import_graphs(g['sources'],g['authorization'],out/'graphs');need(r['complete_historical_view'],'INCOMPLETE_GRAPH')
        gr={'sources':['graphs'],'authorization':'graphs/display_authorization.local.json'}
    kit={'schema':'ontbreed.full-asset.local-kit/1','scope':'SAME_AUTHORIZED_OPERATOR_LOCAL_ONLY','redistribution':'DENY','resources':rows,'graph':gr}
    dump(out/'kit.json',kit);return {'status':'LOCAL_KIT_CREATED_NOT_DISTRIBUTABLE','resources':len(rows),'graphs':bool(gr),'kit_manifest_sha256':sha(out/'kit.json'),'public_release':'BLOCKED'}

def install_kit(kit,out,pin):
    import tempfile
    kit=local(kit);need(SHA.fullmatch(pin or '') and sha(local(kit/'kit.json'))==pin,'KIT_PIN_MISMATCH');k=load(kit/'kit.json')
    need(set(k)=={'schema','scope','redistribution','resources','graph'} and k['schema']=='ontbreed.full-asset.local-kit/1' and k['scope']=='SAME_AUTHORIZED_OPERATOR_LOCAL_ONLY' and k['redistribution']=='DENY','KIT_SCOPE_INVALID')
    def inside(x):
        need(isinstance(x,str) and not Path(x).is_absolute() and '..' not in Path(x).parts,'KIT_RELATIVE_PATH_REQUIRED');p=local(kit/x);need(kit in p.parents,'KIT_PATH_ESCAPE');return str(p)
    rows=[{**x,'source':inside(x['source']),'license_record':inside(x['license_record'])} for x in k['resources']]
    g=k['graph'];gr={'sources':[inside(x) for x in g['sources']],'authorization':inside(g['authorization'])} if g else None
    out=local(out,False);need(out!=kit and kit not in out.parents and out not in kit.parents,'WORKSPACE_MUST_BE_SEPARATE_FROM_KIT')
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)/'plan.json';dump(p,{'schema':'ontbreed.full-asset.plan/1','resources':rows,'graph':gr});return build(p,out)

def build(plan,out):
    """Build in final new directory, never relocate JATS paths, no activation until receipt exists."""
    inputs,g=parse_plan(plan);out=local(out,False);need(not out.exists(),'NEW_WORKSPACE_REQUIRED')
    for _,_,_,s,l,_ in inputs:need(not (s.is_dir() and s in out.parents),'OUTPUT_INSIDE_SOURCE')
    out.mkdir(parents=True);db=out/'historical.sqlite';rows=[]
    try:
        for rid,rp,r,src,lic,lpin in inputs:
            base=out/'sources'/rid;base.mkdir(parents=True);dest=base/src.name;copy_input(src,dest)
            for aux in r['source'].get('auxiliary',[]):copy_input(src.with_name(aux['file_name']),base/aux['file_name'])
            lp=base/'review.json';need(lp!=dest,'SOURCE_NAME_COLLISION');shutil.copyfile(lic,lp)
            verify_source(r,dest);validate_license(r,lp,lpin)
            x=manager.install(rp,dest,db,lp,log=lambda *_:None);need(x.get('status')=='OK','INSTALL_BLOCKED:'+rid+':'+str(x.get('reason',''))[:250])
            rows.append({'resource_id':rid,'recipe_sha256':sha(rp),'source':dest.relative_to(out).as_posix(),'source_sha256':r['source']['expected_sha256'],'license':lp.relative_to(out).as_posix(),'license_sha256':lpin})
        h=sha(db);dump(Path(str(db)+'.rc29_local_only.json'),{'status':'LOCAL_BUILD_LOCAL_ONLY','sha256':h,'size':db.stat().st_size,'built_by':'ontbreed-build_data','host_cutover_approved':False,'loader_failures':0,'scope':'REGISTERED_HISTORICAL_RESOURCES_ONLY'})
        reg=validate_db(db);need(set(reg)=={x['resource_id'] for x in rows},'REGISTRY_SET_MISMATCH')
        check_tables(db,reg)
        graph=False
        if g:
            x=pl.import_graphs(g['sources'],g['authorization'],out/'graphs');need(x['complete_historical_view'],'INCOMPLETE_GRAPH');graph=True
        receipt={'schema':'ontbreed.full-asset.workspace/1','database_sha256':h,'resources':rows,'registry_sha256':digest(reg),'graphs':graph,'scope':'SAME_AUTHORIZED_OPERATOR_LOCAL_ONLY','public_release':'BLOCKED','scientific_acceptance':0}
        dump(out/'receipt.json',receipt);verify(out);return summary(out,reg,receipt)
    except Exception:
        (out/'receipt.json').unlink(missing_ok=True);Path(str(db)+'.rc29_local_only.json').unlink(missing_ok=True);raise

def check_tables(db,reg):
    import sqlite3
    owned={t for v in reg.values() for t in v['tables']}
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        actual={x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
        need(owned<=actual and actual<=owned|META,'UNREGISTERED_OR_ARCHIVED_TABLES')

def verify(out,full=True):
    out=local(out);rec=load(local(out/'receipt.json'));need(rec.get('schema')=='ontbreed.full-asset.workspace/1' and rec.get('scope')=='SAME_AUTHORIZED_OPERATOR_LOCAL_ONLY','WORKSPACE_RECEIPT_INVALID')
    db=local(out/'historical.sqlite');need(sha(db)==rec['database_sha256'],'WORKSPACE_DB_CHANGED')
    cat=catalog();seen=set()
    for x in rec['resources']:
        rid=x['resource_id'];need(rid in cat and rid not in seen,'RECEIPT_RESOURCE_INVALID');seen.add(rid);rp,r=cat[rid]
        need(sha(rp)==x['recipe_sha256'] and r['source']['expected_sha256']==x['source_sha256'],'RECEIPT_RECIPE_MISMATCH')
        for k in ('source','license'):
            p=local(out/x[k]);need(out in p.parents,'RECEIPT_PATH_ESCAPE')
        validate_license(r,out/x['license'],x['license_sha256'])
        if full:verify_source(r,out/x['source'])
    reg=validate_db(db) if full else registry(db,verify=False)
    if full:check_tables(db,reg)
    need(set(reg)==seen and digest(reg)==rec['registry_sha256'],'WORKSPACE_REGISTRY_CHANGED')
    if rec['graphs']:need(all(v=='EXACT_LOCAL_DISPLAY_READY' for v in pl.graph_status(out/'graphs').values()),'GRAPH_PERMISSION_OR_BYTES_CHANGED')
    return rec,reg

def _dep_owner(d,owners):
    """Resolve a logical dependency to its registered owner, honouring the read-only
    compatibility views created by engine/resource_compat.py (e.g. gdr_qtl over apple_qtl)."""
    if d in owners:return d
    for alias in COMPAT_ALIASES.get(d,()):
        if alias in owners:return alias
    return None

def summary(out,reg,rec):
    owners={t:rid for rid,v in reg.items() for t in v['tables']};cat=catalog();features=load(ROOT/'baseline/feature_baseline.json')['features'];ledger=[]
    for x in features:
        deps=x.get('data_dependencies',[]);resolved={d:_dep_owner(d,owners) for d in deps};missing=[d for d in deps if resolved[d] is None and not (d=='runtime_data_loader' and rec['graphs']) and d!='pack_publish']
        via={d:resolved[d] for d in deps if resolved[d] and resolved[d]!=d}
        ledger.append({'id':x['id'],'registered_dependencies':{d:owners[resolved[d]] for d in deps if resolved[d]},'resolved_via_compat':via,'missing_or_unmapped_dependencies':missing,'status':'DEPENDENCY_GAP' if missing else 'DECLARED_DEPS_PRESENT_EXECUTION_NOT_TESTED','model_transfer':'NOT_GRANTED'})
    return {'status':'HISTORICAL_WORKSPACE_REGISTERED_LOCAL_ONLY','resources':{r:{'version':v['version'],'tables':v['tables'],'source_sha256':v['source_sha256'],'purpose_status':v['purpose_status']} for r,v in reg.items()},'missing_recipe_resources':sorted(set(cat)-set(reg)),'graphs':rec['graphs'],'feature_ledger':ledger,'feature_count':len(ledger),'full_replica':False,'scientific_acceptance':0,'public_release':'BLOCKED','real_host_gui':False,'real_provider':False}

def valid_request(b):
    if not isinstance(b,dict):return False
    op=b.get('op');fields={'status':set(),'qtl':{'id'},'marker':{'id'},'sequence':{'id','kind'},'region':{'chr','start','end'},'annotations':{'id'},'literature':{'query','pmcid'}}
    if op not in fields or set(b)!=fields[op]|{'op'}:return False
    text=lambda v,n: isinstance(v,str) and 0<len(v)<=n and not any(ord(x)<32 for x in v)
    if op in ('qtl','marker','sequence','annotations') and not text(b['id'],200):return False
    if op=='sequence' and b['kind'] not in ('cds','protein'):return False
    if op=='region' and not(text(b['chr'],40) and type(b['start']) is int and type(b['end']) is int and 1<=b['start']<=b['end']<=1000000000 and b['end']-b['start']<=10000):return False
    if op=='literature' and not(text(b['query'],256) and isinstance(b['pmcid'],str) and re.fullmatch(r'PMC[0-9]+',b['pmcid'])):return False
    return True

def dispatch(db,b):
    need(valid_request(b) and b['op']!='status','INVALID_PROBE')
    op=b['op'];db=str(db)
    if op=='qtl':return actions.qtl_interval_genes(db,b['id'],limit=25)
    if op=='marker':return actions.marker_interval_genes(db,b['id'],limit=25)
    if op=='sequence':return actions.sequence_record(db,b['id'],b['kind'])
    if op=='region':return actions.genome_region(db,b['chr'],b['start'],b['end'])
    if op=='annotations':return actions.gene_annotations(db,b['id'])
    return p7_evidence.search(db,b['query'],b['pmcid'],limit=20)

def grant(path,pin,full=True):
    p=local(path);need(SHA.fullmatch(pin or '') and sha(p)==pin,'DISPLAY_GRANT_PIN_MISMATCH');g=load(p)
    need(set(g)=={'schema','workspace','receipt_sha256','approved_by','approval_ref','source_terms_ref','expires_at','allowed_operations','destination','external_model_transfer','redistribute','service_provision'} and g['schema']=='ontbreed.full-asset.display/1','DISPLAY_GRANT_SCHEMA')
    need(all(isinstance(g[k],str) and g[k].strip() for k in ('approved_by','approval_ref','source_terms_ref')) and not any('REPLACE_WITH_' in g[k] for k in ('approved_by','approval_ref','source_terms_ref')) and g['destination']=='AUTHENTICATED_LOCAL_OPERATOR_UI_ONLY' and all(g[k]=='DENY' for k in ('external_model_transfer','redistribute','service_provision')),'DISPLAY_GRANT_SCOPE')
    need(not any(x in json.dumps(g).upper() for x in ('TEST_ONLY','NOT_LEGAL_CLEARANCE','SYNTHETIC','FIXTURE')),'TEST_GRANT_FORBIDDEN')
    dt=datetime.datetime.fromisoformat(g['expires_at'].replace('Z','+00:00'));need(dt.tzinfo and dt>datetime.datetime.now(datetime.timezone.utc),'DISPLAY_GRANT_EXPIRED')
    need(isinstance(g['allowed_operations'],list) and set(g['allowed_operations'])<=set(OPS) and len(set(g['allowed_operations']))==len(g['allowed_operations']),'DISPLAY_OPS_INVALID')
    out=local(g['workspace']);need(sha(local(out/'receipt.json'))==g['receipt_sha256'],'RECEIPT_PIN_MISMATCH');rec,reg=verify(out,full=full)
    return g,out,rec,reg

def worker(b):
    need(valid_request(b),'INVALID_REQUEST');p=os.environ.get('ONTBREED_FA_DISPLAY_CONFIG');pin=os.environ.get('ONTBREED_FA_DISPLAY_SHA256');need(p and pin,'HISTORICAL_DISPLAY_NOT_CONFIGURED')
    g,out,rec,reg=grant(p,pin,full=False);db=out/'historical.sqlite'
    if b['op']=='status':r=summary(out,reg,rec);r['allowed_operations']=g['allowed_operations']
    else:
        need(b['op'] in g['allowed_operations'],'OPERATION_NOT_AUTHORIZED');r=dispatch(db,b)
    need(sha(db)==rec['database_sha256'] and sha(local(p))==pin and sha(out/'receipt.json')==g['receipt_sha256'],'INPUT_CHANGED_DURING_READ')
    return {'ok':True,'result':r,'local_only':True,'scientific_acceptance':0}

def compare(old,new,probe_file,*,routes=False):
    """Actual same-input calls on both DBs; never turn matching blocked results into PASS."""
    old=local(old);new=local(new);need(old!=new,'DISTINCT_DATABASES_REQUIRED');probes=load(local(probe_file));need(isinstance(probes,list) and 1<=len(probes)<=100 and all(valid_request(b) and b['op']!='status' and not any(isinstance(v,str) and ('REPLACE_WITH_' in v or v=='PMC0') for v in b.values()) for b in probes),'INVALID_PROBE_LIST')
    outputs=[];regs=[];pins=[]
    for db in (old,new):
        h,mode=resolve_db_pin(db);pins.append(h)
        with pinned(db,h):
            reg=validate_db(db,h);regs.append(reg);rr=[]
            for b in probes:
                try:r=dispatch(db,b)
                except Exception as e:r={'status':'FAILED','error_type':type(e).__name__}
                # Exclude only declared physical storage sidecar information. Keep all scientific values/statuses.
                r={k:v for k,v in r.items() if k not in ('integrity','integrity_sidecar','db')}
                rr.append({'status':r.get('status','UNKNOWN'),'sha256':digest(r)})
            if routes:
                from engine.p7b_research import route,action,SEEDS,ACTIONS
                for rid in SEEDS:
                    try:r=route(str(db),rid);rr.append({'id':'research_path:'+rid,'status':r['bounded_result'],'sha256':digest(r)})
                    except Exception as e:rr.append({'id':'research_path:'+rid,'status':'FAILED','sha256':digest({'error_type':type(e).__name__})})
                for aid in ACTIONS:
                    try:r=action(str(db),aid);rr.append({'id':'action:'+aid,'status':'GATE_ONLY_'+r['gate']['rule_decision'],'sha256':digest(r)})
                    except Exception as e:rr.append({'id':'action:'+aid,'status':'FAILED','sha256':digest({'error_type':type(e).__name__})})
            need(sha(db)==h,'DB_CHANGED_DURING_PARITY');outputs.append(rr)
    a,b=regs;resources=[]
    for rid in sorted(set(a)|set(b)):
        x,y=a.get(rid),b.get(rid);keys=('version','source_sha256','recipe_sha256','tables','assembly','taxon','coordinate_system');equal=x is not None and y is not None and all(x[k]==y[k] for k in keys)
        resources.append({'resource_id':rid,'logical_content_equal':equal,'permission_equal':bool(x and y and x['effective']==y['effective'] and x['purpose_status']==y['purpose_status']),'status':'MATCH' if equal else 'MISSING_OR_DIFFERENT'})
    checks=[]
    for i,(x,y) in enumerate(zip(*outputs)):
        eq=x['sha256']==y['sha256'];checks.append({'id':x.get('id','probe:'+str(i)),'old':x,'new':y,'status':'PASS_BOUNDED_OPERATION' if eq and x['status']==y['status']=='OK' else 'MATCH_NOT_FULL_EXECUTION' if eq else 'DIFF'})
    return {'status':'BOUNDED_PARITY_ONLY_FULL_REPLICA_NOT_ESTABLISHED','resources':resources,'operations':checks,'input_db_sha256':pins,'full_replica':False,'gui':'NOT_TESTED','provider':'NOT_TESTED','scientific_acceptance':0}

def main():
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True)
    q=s.add_parser('inventory');q.add_argument('--root',action='append',required=True);q.add_argument('--out',required=True)
    q=s.add_parser('make-plan');q.add_argument('--inventory',required=True);q.add_argument('--licenses',required=True);q.add_argument('--resource',action='append',required=True);q.add_argument('--graph-source',action='append');q.add_argument('--graph-authorization');q.add_argument('--out',required=True)
    q=s.add_parser('graph-probe');q.add_argument('--archive',required=True)
    q=s.add_parser('pack-local');q.add_argument('--plan',required=True);q.add_argument('--out',required=True);q.add_argument('--confirm-same-operator',action='store_true',required=True)
    q=s.add_parser('install-kit');q.add_argument('--kit',required=True);q.add_argument('--kit-sha256',required=True);q.add_argument('--out',required=True);q.add_argument('--confirm-same-operator',action='store_true',required=True)
    q=s.add_parser('build');q.add_argument('--plan',required=True);q.add_argument('--out',required=True)
    q=s.add_parser('status');q.add_argument('--workspace',required=True)
    q=s.add_parser('compare');q.add_argument('--old',required=True);q.add_argument('--new',required=True);q.add_argument('--probes',required=True);q.add_argument('--routes',action='store_true');q.add_argument('--out',required=True)
    s.add_parser('worker');a=p.parse_args()
    try:
        if a.cmd=='inventory':r=inventory(a.root);dump(local(a.out,False),r);r={'status':'PRIVATE_INVENTORY_WRITTEN','resources':len(r['resources']),'exact_sources':sum(bool(x['matches']) for x in r['resources'])}
        elif a.cmd=='make-plan':r=make_plan(a.inventory,a.licenses,a.resource,a.graph_source,a.graph_authorization);dump(local(a.out,False),r);r={'status':'PRIVATE_PLAN_WRITTEN_NOT_INSTALLED','resources':len(r['resources'])}
        elif a.cmd=='graph-probe':r=graph_probe(a.archive)
        elif a.cmd=='pack-local':r=make_local_kit(a.plan,a.out)
        elif a.cmd=='install-kit':r=install_kit(a.kit,a.out,a.kit_sha256)
        elif a.cmd=='build':r=build(a.plan,a.out)
        elif a.cmd=='status':rec,reg=verify(a.workspace);r=summary(a.workspace,reg,rec)
        elif a.cmd=='compare':r=compare(a.old,a.new,a.probes,routes=a.routes);dump(local(a.out,False),r)
        else:r=worker(json.loads(sys.stdin.read(16384)))
        print(json.dumps(r,ensure_ascii=False,allow_nan=False));return 0
    except Exception as e:
        print(json.dumps({'ok':False,'status':'BLOCKED','error':str(e)[:350]},ensure_ascii=False));return 2
if __name__=='__main__':raise SystemExit(main())
