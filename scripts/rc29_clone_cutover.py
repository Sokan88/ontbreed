"""Build / compare / select / roll back an isolated local native clone.
No automatic DSH configuration or production mutation. Reports contain no rows.
"""
import argparse,json,os,sys,time,hashlib,tempfile,sqlite3
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from resource_manager.native_cutover import build,ro,logical_hash,stats
from resource_manager.native_snapshot import signature,clear_cache
from resource_manager.manager import sha256_file,verify_active_tables
from engine.action_registry import execute_local_native
from engine.provider import Provider

def dump_new(p,x):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(x,f,indent=2,ensure_ascii=False)
def pin(p,h):
    signature(p)
    if sha256_file(p)!=h:raise ValueError('archive/clone hash mismatch')
def digest(obj):return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,default=str).encode()).hexdigest()
def strip_action(x):
    # Only path/storage verification metadata may differ. Keep science, row values,
    # permission, counts, versions and relation semantics in the comparison.
    x=json.loads(json.dumps(x));r=x.get('result',{})
    r.pop('integrity_sidecar',None);r.pop('integrity',None)
    return x

def compare(source,clone,h,marker_ids,qtl_ids,endpoint=None):
    pin(clone,h);os.environ['ONTBREED_NATIVE_PIN']=h;os.environ['ONTBREED_NATIVE_PATH']=str(Path(clone).resolve());os.environ['ONTBREED_NATIVE_LOCAL_TEST']='1';os.environ['ONTBREED_NATIVE_CACHE']='1';clear_cache()
    out={'checks':{},'status':'PASS_LOCAL_CLONE_PARITY','host_status':'NOT_TESTED','production_migration':False}
    def check(name,fn):
        vals=[];times=[];clear_cache()
        for path in (source,clone,clone):
            t=time.monotonic();v=fn(path);times.append(time.monotonic()-t);vals.append(v)
        # A blocked/data gap cannot be counted as successful execution.
        statuses=[v.get('status','OK' if v.get('ok') else 'UNKNOWN') for v in vals]
        eq=digest(vals[0])==digest(vals[1])==digest(vals[2]);executed=all(v=='OK' for v in statuses)
        out['checks'][name]={'equal':eq,'statuses':statuses,'elapsed_s':times,'output_sha256':[digest(v) for v in vals],
                             'status':'PASS' if eq and executed else ('BLOCKED_OR_DATA_GAP' if eq else 'DIFF')}
    for k,ids in [('marker',marker_ids),('qtl',qtl_ids)]:
        for i in ids:check(k+':'+i,lambda p,k=k,i=i:strip_action(execute_local_native(k+'_interval_genes',p,i)))
    # Candidate evidence compares original registered recovery query with native
    # projection using logical data hashes; metadata/representation may differ.
    with closing(ro(source)) as a,closing(ro(clone)) as b:
        active=b.execute('SELECT resource_id,version FROM rm_active').fetchall()
        out['registry_verification']={rid:verify_active_tables(b,rid,ver)['status'] for rid,ver in active}
        tables=[r[0] for r in b.execute('SELECT logical_table FROM rc29_native_cutover')]
        out['logical_tables']={t:logical_hash(a,t)==logical_hash(b,t) for t in tables}
        out['local_native_query']={}
        for k,sql in [('marker_evidence','SELECT marker_id FROM marker_bridge_evidence LIMIT 1'),('marker_candidate','SELECT marker_id FROM marker_bridge_record LIMIT 1'),('gdr_marker','SELECT marker_id FROM gdr_marker LIMIT 1')]:
            try:
                row=b.execute(sql).fetchone()
                if not row:continue
                ts=[];results=[];clear_cache()
                for j in range(3):
                    t=time.monotonic();r=Provider(clone).native_query(k,row[0]);ts.append(time.monotonic()-t);results.append(r)
                out['local_native_query'][k]={'statuses':[r['status'] for r in results],'elapsed_s':ts,'stable':len({digest(r) for r in results})==1,'approved':any(r.get('scientific_claim_approved') for r in results),'model_transfer':Provider(clone).native_query(k,row[0],purpose='model_transfer')['status']}
            except sqlite3.Error:continue
        if endpoint:
            er=b.execute('SELECT string_protein FROM native_ppi_endpoint ORDER BY string_protein LIMIT 1').fetchone()
            if er:
                clear_cache();times=[];results=[]
                for path in (endpoint,clone,clone):
                    t=time.monotonic();r=Provider(path).native_query('ppi_endpoint',er[0]);times.append(time.monotonic()-t);results.append(r)
                out['endpoint_query']={'statuses':[r['status'] for r in results],'elapsed_s':times,'equal':len({digest(r) for r in results})==1,'approved':any(r.get('scientific_claim_approved') for r in results),'model_transfer':Provider(clone).native_query('ppi_endpoint',er[0],purpose='model_transfer')['status']}
            else:out['endpoint_query']={'statuses':[],'equal':False}
        key=b.execute("SELECT unique_name FROM gdr_marker WHERE unique_name IS NOT NULL AND unique_name<>'' GROUP BY unique_name HAVING count(*)=1 ORDER BY unique_name LIMIT 1").fetchone()
        if key:check('legacy_marker_provider',lambda path:Provider(path).query('Marker',key[0]))
        # Preserve source-qualified literature versions in the same clone.
        if b.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='literature_edge_rebuilt'").fetchone():
            lr=b.execute('SELECT gene_symbol FROM literature_edge_rebuilt ORDER BY gene_symbol LIMIT 1').fetchone()
            if lr:check('literature_dual',lambda path:Provider(path).native_query('literature_dual',lr[0]))
    if endpoint and (out.get('endpoint_query',{}).get('statuses')!=['OK']*3 or not out['endpoint_query']['equal'] or out['endpoint_query'].get('approved') or out['endpoint_query'].get('model_transfer')!='BLOCKED'):out['status']='PARTIAL_OR_BLOCKED'
    if len(out['local_native_query'])!=3 or not (marker_ids or qtl_ids) or not out['checks'] or any(v['status']!='PASS' for v in out['checks'].values()) or not all(out['logical_tables'].values()) or not all(v=='OK' for v in out['registry_verification'].values()) or any(v['statuses']!=['OK']*3 or not v['stable'] or v['approved'] or v['model_transfer']!='BLOCKED' for v in out['local_native_query'].values()):out['status']='PARTIAL_OR_BLOCKED'
    return out

def select(pointer,source,clone,report,mode):
    """Atomic pointer for the *local test profile only*, not actual host config."""
    p=Path(pointer).resolve();source=Path(source).resolve();clone=Path(clone).resolve()
    if p in (source,clone):raise ValueError('pointer must not be a database')
    if mode=='activate':
        if report.get('status')!='PASS_CLONE_STORAGE' or report.get('parity',{}).get('status')!='PASS_LOCAL_CLONE_PARITY':raise ValueError('clone has not passed requested local parity')
        if p.exists():raise ValueError('new local pointer required')
    else:
        old=json.loads(p.read_text(encoding='utf-8'))
        if old.get('schema')!='rc29-local-test-pointer-v1' or old['legacy_path']!=str(source) or old['native_path']!=str(clone) or old['legacy_sha256']!=report['source_sha256'] or old['native_sha256']!=report['native_sha256']:raise ValueError('pointer lineage mismatch')
    pin(source,report['source_sha256'])
    if mode=='activate':pin(clone,report['native_sha256'])
    record={'schema':'rc29-local-test-pointer-v1','active_path':str(clone if mode=='activate' else source),'active_sha256':report['native_sha256' if mode=='activate' else 'source_sha256'],'legacy_path':str(source),'legacy_sha256':report['source_sha256'],'native_path':str(clone),'native_sha256':report['native_sha256'],'host_config_changed':False,'mode':mode}
    p.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(dir=p.parent,prefix=p.name+'.');
    with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(record,f,indent=2);f.flush();os.fsync(f.fileno())
    os.replace(tmp,p);return record

def exercise(pointer,source,clone,report,marker_ids,qtl_ids):
    if not (marker_ids or qtl_ids):raise ValueError('actual interval action required')
    aid,ident=('marker_interval_genes',marker_ids[0]) if marker_ids else ('qtl_interval_genes',qtl_ids[0])
    expected=report['parity']['checks'][('marker:' if marker_ids else 'qtl:')+ident]['output_sha256'][0]
    out={'status':'BLOCKED','host_config_changed':False,'action_id':aid,'rollback':False}
    selected=False
    try:
        p=select(pointer,source,clone,report,'activate');selected=True
        # Consume the actual local test pointer, not the original path variables.
        record=json.loads(Path(pointer).read_text(encoding='utf-8'))
        pin(record['active_path'],record['active_sha256'])
        action=strip_action(execute_local_native(aid,record['active_path'],ident))
        out['native_action']={'status':action['status'],'sha256':digest(action),'equal_to_legacy':digest(action)==expected}
    except Exception as e:out['activation_error']=str(e)
    finally:
        if selected:
            try:
                select(pointer,source,clone,report,'rollback');record=json.loads(Path(pointer).read_text(encoding='utf-8'))
                pin(record['active_path'],record['active_sha256'])
                action=strip_action(execute_local_native(aid,record['active_path'],ident))
                out['rollback_action']={'status':action['status'],'sha256':digest(action),'equal_to_legacy':digest(action)==expected}
                out['rollback']=record['active_path']==str(Path(source).resolve())
            except Exception as e:out['rollback_error']=str(e)
    if out['rollback'] and all(out.get(k,{}).get('status')=='OK' and out[k].get('equal_to_legacy') for k in ('native_action','rollback_action')):out['status']='PASS_LOCAL_POINTER_ROLLBACK'
    return out

def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('mode',choices=['build','activate','rollback']);ap.add_argument('--source',required=True);ap.add_argument('--clone',required=True);ap.add_argument('--report',required=True);ap.add_argument('--pointer');ap.add_argument('--endpoint-db');ap.add_argument('--marker-id',action='append',default=[]);ap.add_argument('--qtl-id',action='append',default=[]);ap.add_argument('--marker-only',action='store_true');a=ap.parse_args()
    src,dst,report=map(lambda x:Path(x).resolve(),(a.source,a.clone,a.report))
    if len({src,dst,report})!=3:raise ValueError('distinct paths required')
    if a.mode=='build':
        if report.exists():raise ValueError('report must be new')
        if a.pointer and (Path(a.pointer).resolve() in (src,dst,report) or Path(a.pointer).exists()):raise ValueError('pointer must be new and separate')
        r={}
        try:
            r=build(src,dst,not a.marker_only,a.endpoint_db)
            r['parity']=compare(src,dst,r['native_sha256'],a.marker_id,a.qtl_id,a.endpoint_db)
            if a.pointer and r['parity']['status']=='PASS_LOCAL_CLONE_PARITY':r['pointer_test']=exercise(a.pointer,src,dst,r,a.marker_id,a.qtl_id)
            else:r['pointer_test']={'status':'NOT_TESTED','reason':'no pointer requested or local parity failed'}
            r['source_unchanged']=sha256_file(src)==r['source_sha256']
            if not r['source_unchanged']:r['status']='BLOCKED'
        except Exception as e:
            r.update(status='BLOCKED',error=str(e),production_migration=False,failed_clone_do_not_use=True)
        dump_new(report,r);print(r['status'],r.get('parity',{}).get('status','NOT_TESTED'),r.get('pointer_test',{}).get('status','NOT_TESTED'))
        return 0 if r['status']=='PASS_CLONE_STORAGE' and r.get('parity',{}).get('status')=='PASS_LOCAL_CLONE_PARITY' and (not a.pointer or r.get('pointer_test',{}).get('status')=='PASS_LOCAL_POINTER_ROLLBACK') else 2
    if not a.pointer:raise ValueError('--pointer required')
    if Path(a.pointer).resolve() in (src,dst,report):raise ValueError('pointer path collision')
    r=json.loads(report.read_text(encoding='utf-8'));print(json.dumps(select(a.pointer,src,dst,r,a.mode),ensure_ascii=False,indent=2));return 0
if __name__=='__main__':raise SystemExit(main())
