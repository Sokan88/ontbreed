#!/usr/bin/env python3
"""P7 local-only compact clone builder and measured acceptance. Never host cutover."""
import argparse,hashlib,json,os,sqlite3,stat,sys,time
from contextlib import closing,contextmanager
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from resource_manager import manager
from resource_manager.native_snapshot import signature,check,clear_cache,MARK,is_clone
from resource_manager.native_cutover import ro,physical,dependencies,switch,logical_hash,table_storage
from resource_manager.professional_storage import TARGETS,SEQ,register,sequence,genotype,names,qtl_archive
from scripts.rc29_patch6 import registry,license_parity,coverage,genotype_bridge_audit
from scripts.rc29_clone_cutover import digest,strip_action
from engine.action_registry import execute_local_native
from engine.provider import Provider
ROOT=Path(__file__).resolve().parents[1]

@contextmanager
def pinned(path,h):
    env={'ONTBREED_NATIVE_PATH':str(Path(path).resolve()),'ONTBREED_NATIVE_PIN':h,'ONTBREED_NATIVE_LOCAL_TEST':'1','ONTBREED_NATIVE_CACHE':'1'}
    old={k:os.environ.get(k) for k in env};os.environ.update(env);clear_cache()
    try:yield
    finally:
        clear_cache()
        for k,v in old.items():
            if v is None:os.environ.pop(k,None)
            else:os.environ[k]=v

def json_read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,x):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(x,f,indent=2,ensure_ascii=False)

def accepted(report):
    r=json_read(report);x=r['clone']
    if x['status']!='PASS_CLONE_STORAGE' or r['parity']['status']!='PASS_LOCAL_CLONE_PARITY' or r['source_unchanged'] is not True or x['registered_logical_hashes_verified'] is not True:raise ValueError('accepted P6B clone report required')
    return x['native_sha256'],x['native_bytes'],r['recorded_permissions_after']

def build(source,h,dest,qtl=None,expected_registry=None):
    source=Path(source).resolve();dest=Path(dest).resolve();start=time.monotonic()
    sig=signature(source)
    if not source.is_file() or source==dest or dest.exists() or manager.sha256_file(source)!=h:raise ValueError('source pin mismatch or output exists')
    sentinel=Path(str(dest)+'.rc29_local_only.json');side=manager.integrity_path(dest)
    if sentinel.exists() or side.exists():raise ValueError('output sidecar exists')
    with pinned(source,h):
        with closing(ro(source)) as a:
            if not is_clone(a) or not check(a):raise ValueError('sealed source clone required')
        oldreg=registry(source)
        if expected_registry is not None and oldreg!=expected_registry:raise ValueError('source registry differs from accepted report')
        if not oldreg or any(not v['verified'] or not v['record_consistent'] or v['purpose_status']['local_display']!='OK' for v in oldreg.values()):raise ValueError('source registry/permission not verified')
        # No permission grant: preserve existing records exactly and require an accepted local-only input.
        dest.parent.mkdir(parents=True,exist_ok=True)
        with sentinel.open('x',encoding='utf-8') as f:json.dump({'schema':'rc29-local-only-v1','status':'BUILD_INCOMPLETE','host_cutover_approved':False},f)
        with dest.open('xb'):pass
        out={'status':'FAILED_INCOMPLETE','source_sha256':h,'source_bytes':sig[3],'tables':{},'public_release':'BLOCKED','host_status':'NOT_TESTED_LOCAL_ONLY','production_migration':False}
        try:
            with closing(ro(source)) as a,closing(register(sqlite3.connect(dest))) as c:
                a.backup(c);c.execute('BEGIN IMMEDIATE')
                c.execute('CREATE TABLE p7_storage_manifest (schema_version INTEGER NOT NULL)');c.execute('INSERT INTO p7_storage_manifest VALUES (1)')
                for t in TARGETS:
                    if not physical(c,t):out['tables'][t]={'status':'NOT_CONVERTED','reason':'absent or not physical'};continue
                    entry=c.execute('SELECT resource_id,version,rows,content_hash FROM rm_table WHERE table_name=?',(t,)).fetchone()
                    if not entry or entry[0] not in oldreg:raise ValueError('target table not registered: '+t)
                    if dependencies(c,t):out['tables'][t]={'status':'NOT_CONVERTED','reason':'dependent object'};continue
                    before={'rows':entry[2],'sha256':entry[3]};original=table_storage(c).get(t)
                    c.execute('SAVEPOINT p7_one')
                    try:
                        sql=sequence(c,t) if t in SEQ else genotype(c)
                        switch(c,t,sql,before)
                        sizes=table_storage(c);new=sum(sizes.get(n,0) for n in names(t))
                        if not original or not new or new>=original:
                            c.execute('ROLLBACK TO p7_one');c.execute('RELEASE p7_one');out['tables'][t]={'status':'PRESERVED_NOT_SMALLER_OR_UNMEASURED','source_bytes_with_indexes':original,'candidate_bytes_with_indexes':new};continue
                        c.execute('RELEASE p7_one');out['tables'][t]={'status':'CONVERTED','logical':before,'source_bytes_with_indexes':original,'clone_bytes_with_indexes':new}
                    except Exception:
                        c.execute('ROLLBACK TO p7_one');c.execute('RELEASE p7_one');raise
                out['qtl_source_preservation']={'status':'NOT_TESTED','reason':'exact source path not supplied'}
                if qtl:
                    if 'gdr_qtl_catalog' not in oldreg:raise ValueError('QTL catalogue not active')
                    out['qtl_source_preservation']=qtl_archive(c,qtl,oldreg['gdr_qtl_catalog']['source_sha256'])
                    qreport=out['qtl_source_preservation']
                    if qreport['source_sha256']=='2e347d05c885b3e23a5d84245c71376162fe5cbf4077a2c63c0cef8a0eaa2360' and (qreport['structured_rows'],qreport['retained_unassigned_events'])!=(32393,263):raise ValueError('accepted GDR export row/event count mismatch')
                c.commit();c.execute('VACUUM')
                # Every registered logical table (not only converted subset) is checked again.
                for rid,v in oldreg.items():
                    for t,x in v['tables'].items():
                        if logical_hash(c,t)!=x:raise ValueError('registry logical mismatch: '+t)
                if c.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('SQLite integrity failure')
            if signature(source)!=sig or manager.sha256_file(source)!=h:raise ValueError('source changed')
            manager.write_integrity(dest);dh=manager.sha256_file(dest)
            with sentinel.open('w',encoding='utf-8') as f:json.dump({'schema':'rc29-local-only-v1','sha256':dh,'status':'LOCAL_TEST_ONLY','host_cutover_approved':False},f)
            dest.chmod(stat.S_IREAD if os.name=='nt' else 0o444)
            with pinned(dest,dh):newreg=registry(dest)
            lp=license_parity(oldreg,newreg)
            if lp['status']!='PASS_RECORDED_LICENSE_INHERITANCE':raise ValueError('registry or permissions changed')
            out.update(active_resources=len(newreg),status='PASS_P7_LOCAL_STORAGE',native_sha256=dh,native_bytes=dest.stat().st_size,source_unchanged=True,registered_logical_hashes_verified=True,license_audit=lp,elapsed_s=time.monotonic()-start)
            out['fraction_saved']=1-out['native_bytes']/out['source_bytes'];return out,oldreg,newreg
        except Exception:
            # Quarantine incomplete runs; the host rejects this sidecar regardless of content.
            with sentinel.open('w',encoding='utf-8') as f:json.dump({'schema':'rc29-local-only-v1','status':'BUILD_FAILED','host_cutover_approved':False},f)
            raise

def probe(source,h,dest,dh,oldreg,newreg,marker,qtl):
    from scripts.rc29_local_probes import connection,build_cases,owners
    import importlib.util
    from unittest.mock import patch
    spec=importlib.util.spec_from_file_location('p7_existing_dispatch',ROOT/'data-query.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
    cases=build_cases(source,oldreg);out={};runs={}
    eligible=[(name,req) for name,req,deps in cases if req is not None and set(deps)<=owners(newreg)]
    for p,pin,reg in ((source,h,oldreg),(dest,dh,newreg)):
        with pinned(p,pin),patch.object(mod,'connect',lambda:connection(p,reg)):
            for name,req in eligible:
                t=time.monotonic();v=mod._dispatch_read_or_review(dict(req));elapsed=time.monotonic()-t
                runs.setdefault(name,[]).append((v,elapsed))
    for name,req,deps in cases:
        if name not in runs:out[name]={'status':'DATA_GAP_OR_PERMISSION_BLOCKED'};continue
        vals=[v for v,_ in runs[name]];times=[t for _,t in runs[name]]
        st=[v.get('status') for v in vals]; hashes=[digest(v) for v in vals];nonempty=[bool(v.get('rows') or v.get('n_calls') or v.get('n_found')) for v in vals]
        out[name]={'status':'PASS_EXECUTED_LOCAL_OPERATION' if st==['OK','OK'] and all(nonempty) and hashes[0]==hashes[1] else 'OUTPUT_DIFF_REVIEW_REQUIRED' if hashes[0]!=hashes[1] else 'BLOCKED_OR_EMPTY_NOT_PASS','statuses':st,'output_sha256':hashes,'elapsed_s':times,'nonempty':nonempty}
    actions={}
    for kind,ident in [('marker',marker),('qtl',qtl)]:
        if not ident:continue
        vals=[]
        for p,pin in ((source,h),(dest,dh),(source,h)):
            with pinned(p,pin):vals.append(strip_action(execute_local_native(kind+'_interval_genes',p,ident)))
        hashes=[digest(v) for v in vals];actions[kind]={'status':'PASS_LOCAL_SELECTION_AND_RETURN' if all(v.get('status')=='OK' for v in vals) and len(set(hashes))==1 else 'DIFF_OR_BLOCKED','statuses':[v.get('status') for v in vals],'output_sha256':hashes,'host_config_changed':False}
    seqs={}
    for table,key in SEQ.items():
        if not any(table in v['tables'] for v in oldreg.values()):continue
        with pinned(source,h),closing(ro(source)) as c:
            row=c.execute('SELECT '+key+',length FROM '+table+' WHERE length>0 ORDER BY '+key+' LIMIT 1').fetchone()
        if not row:continue
        ident,n=row;start=min(max(0,n-1),65530);stop=min(n,start+64);vals=[]
        for p,pin in ((source,h),(dest,dh)):
            with pinned(p,pin):vals.append(Provider(p).sequence_slice(table,ident,start,stop))
        hashes=[digest(v) for v in vals];seqs[table]={'status':'PASS' if all(v.get('status')=='OK' for v in vals) and len(set(hashes))==1 else 'DIFF_OR_BLOCKED','output_sha256':hashes,'statuses':[v.get('status') for v in vals]}
    with pinned(dest,dh):
        from engine.action_registry import execute_local_evidence
        provider=Provider(dest);routes={r:execute_local_evidence('inspect_route_sources',dest,{'route_id':r}).get('result',{'status':'BLOCKED'}) for r in json_read(ROOT/'baseline/research_routes_baseline.json')['ids']}
        # Actual literal search: one supplied term, no inferred claim or route completion.
        action=execute_local_evidence('search_registered_fulltext',dest,{'query':'apple','limit':3})
        lit=action.get('result',{'status':'BLOCKED'});model=execute_local_evidence('search_registered_fulltext',dest,{'query':'apple'},purpose='model_transfer')
        bridge=genotype_bridge_audit(dest)
        qevents=provider.qtl_source_events(limit=1)
        from network_runtime.dynamic_network import graph,local_route_evidence_overlay
        with closing(ro(dest)) as c:
            check(c)
            resources=[{'resource_id':rid,'version':v['version'],'assembly_id':v['assembly'],'taxon':v['taxon'],'coordinate_system':v['coordinate_system'],'tables':[{'table':t,**x} for t,x in sorted(v['tables'].items())]} for rid,v in sorted(newreg.items()) if v['verified'] and v['record_consistent'] and v['purpose_status']['local_display']=='OK']
            g=local_route_evidence_overlay(graph(c,resources),routes,action)
        graph_result={'status':'LOCAL_GRAPH_EVIDENCE_OVERLAY_EXECUTED_NOT_UI','nodes':len(g['nodes']),'links':len(g['links']),'routes':len(g['routes']),'graph_sha256':digest(g),'scientific_route_execution':'NOT_TESTED'}
    feature_matrix=coverage(newreg)
    from scripts.rc29_p7_acceptance import annotate_features
    annotate_features(feature_matrix,out,routes,ROOT)
    return {'operation_probes':out,'action_selection':actions,'sequence_slice_parity':seqs,'route_source_coverage':routes,'local_graph_probe':graph_result,'qtl_source_events_probe':{'status':qevents['status'],'count_total':qevents.get('count_total'),'output_sha256':digest(qevents)},'fulltext_local_probe':{'retrieval_relations':len(action.get('relations',[])),'status':lit['status'],'count_total':lit.get('count_total'),'scanned_documents':lit.get('scanned_documents'),'blocked_documents':lit.get('blocked_documents'),'output_sha256':digest(lit),'model_transfer_status':model['status']},'genotype_bridge_audit':bridge,'feature_coverage':feature_matrix,'frozen_96':'NOT_TESTED','host_status':'NOT_TESTED_LOCAL_ONLY','full_route_execution':'NOT_TESTED','public_release':'BLOCKED'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--accepted-report',required=True);p.add_argument('--work',required=True);p.add_argument('--qtl-source',required=True);p.add_argument('--marker-id',default='GDRM:1');p.add_argument('--qtl-id',default='GDR:10003');a=p.parse_args()
    h,n,reg=accepted(a.accepted_report);source=Path(a.source).resolve()
    if source.stat().st_size!=n:raise ValueError('source size differs from accepted report')
    work=Path(a.work).resolve();work.mkdir(parents=True,exist_ok=False);d=work/'native_p7.sqlite'
    try:
        report,old,new=build(source,h,d,a.qtl_source,reg);write(work/'storage_report.json',report)
        probes=probe(source,h,d,report['native_sha256'],old,new,a.marker_id,a.qtl_id);write(work/'acceptance_report.json',probes)
        write(work/'summary.json',{'status':'PARTIAL_OR_BLOCKED','storage':report['status'],'full_host_parity':'NOT_TESTED','full_scientific_parity':'NOT_TESTED','source_unchanged':manager.sha256_file(source)==h,'no_production_migration':True})
    except Exception as e:
        write(work/'failure.json',{'status':'BLOCKED','reason':str(e),'production_migration':False});raise
    return 2
if __name__=='__main__':raise SystemExit(main())
