#!/usr/bin/env python3
"""RC29 P6: explicit local resource completion, coverage/permission audit and clone acceptance.
Never changes host configuration, existing DBs, source data or licence records.
Reports intentionally omit scientific rows and credentials. No network calls.
"""
import argparse, hashlib, json, os, sqlite3, sys, time
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from resource_manager import manager
from resource_manager.native_cutover import build, ro, logical_hash, stats
from resource_manager.native_snapshot import signature, is_clone, clear_cache
from resource_manager.actions import _permission
from resource_manager.parsers import PARSERS, VALIDATORS
from engine.action_registry import ACTIONS, execute_local_native
from scripts.rc29_clone_cutover import compare, exercise, digest, strip_action
ROOT=Path(__file__).resolve().parents[1]
PURPOSES=('local_display','export','model_transfer','service','redistribute')

def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,x):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(x,f,ensure_ascii=False,indent=2)
def pin(p):
    p=Path(p).resolve();before=signature(p);h=manager.sha256_file(p)
    if signature(p)!=before:raise ValueError('file changed while hashing')
    return h

def recipes(root=ROOT):
    result={}
    for p in sorted((root/'data_recipes').glob('*.json')):
        r=read(p);rid=r.get('resource_id')
        if not rid or r.get('parser') not in PARSERS or r.get('parser') not in VALIDATORS:continue
        if rid in result:raise ValueError('duplicate recipe resource id: '+rid)
        result[rid]=(p,r)
    return result

def registry(path,verify=True):
    """Compare registry and license record without reproducing private licence text."""
    result={}
    with closing(ro(path)) as c:
        c.execute('BEGIN')
        for rid,ver,state,src,recipe,lic,assembly,taxon,cs in c.execute('SELECT r.resource_id,r.version,r.status,r.source_sha256,r.recipe_sha256,r.license_json,r.assembly_id,r.taxon,r.coordinate_system FROM rm_resource r JOIN rm_active a USING(resource_id,version) ORDER BY r.resource_id'):
            obj=json.loads(lic);record=obj.get('record') or {};eff=obj.get('effective') or {}
            row=c.execute('SELECT record_json,record_sha256,status FROM rm_license WHERE resource_id=? AND version=?',(rid,ver)).fetchone()
            consistent=bool(row and manager.sha256_json(json.loads(row[0]))==row[1] and json.loads(row[0])==record and row[2]==obj.get('mode'))
            tables={t:{'rows':n,'sha256':h} for t,n,h in c.execute('SELECT table_name,rows,content_hash FROM rm_table WHERE resource_id=? AND version=?',(rid,ver))}
            verified=state=='ACTIVE' and bool(tables) and (not verify or manager.verify_active_tables(c,rid,ver)['status']=='OK')
            # Test markers may be written in basis, status, or other record fields.
            test_only=any(s in json.dumps(record,ensure_ascii=False).upper() for s in ('TEST_ONLY','NOT_LEGAL_CLEARANCE','SYNTHETIC','FIXTURE'))
            result[rid]={'version':ver,'source_sha256':src,'recipe_sha256':recipe,'license_sha256':manager.sha256_json(obj),'record_consistent':consistent,'test_only_detected':test_only,'license_mode':obj.get('mode'),'effective':{k:str(v) for k,v in eff.items()},'purpose_status':{p:_permission(lic,p)['status'] for p in PURPOSES},'assembly':assembly,'taxon':taxon,'coordinate_system':cs,'tables':tables,'verified':verified}
        if len(result)!=c.execute('SELECT count(*) FROM rm_active').fetchone()[0]:raise ValueError('orphan active resource')
    return result

def license_parity(source,clone,endpoint=None):
    expected=dict(source)
    if endpoint:
        if set(expected)&set(endpoint):raise ValueError('resource ID collision')
        expected.update(endpoint)
    diffs=[rid for rid in sorted(set(expected)|set(clone)) if expected.get(rid)!=clone.get(rid)]
    invalid=[rid for rid,v in clone.items() if not v['verified'] or not v['record_consistent']]
    return {'status':'PASS_RECORDED_LICENSE_INHERITANCE' if not diffs and not invalid else 'BLOCKED','changed_resources':diffs,'invalid_records':invalid,'test_only_resources':[rid for rid,v in clone.items() if v['test_only_detected']], 'legal_clearance':'NOT_ESTABLISHED','host_model_transfer':'BLOCKED_LOCAL_ONLY','public_release':'BLOCKED_PENDING_SOURCE_RIGHTS_AND_IP'}

def coverage(reg,root=ROOT):
    fb=read(root/'baseline/feature_baseline.json');rb=read(root/'baseline/research_routes_baseline.json');ab=read(root/'baseline/action_baseline.json')
    deps=read(root/'release_audit/feature_dependencies.json')['features'];matrix=read(root/'release_audit/resource_implementation_matrix.json')['tables']
    entries={x['feature']:x for x in deps};owners={t:rid for rid,v in reg.items() for t in v['tables'] if v['verified'] and v['record_consistent']}
    recs=recipes(root);available={t:rid for rid,(_,r) in recs.items() for t in r['tables']};table_map={x['table']:x for x in matrix}
    fs=[]
    for fid in fb['feature_ids']:
        e=entries.get(fid);ds=e.get('data_dependencies',[]) if e else []
        missing=[t for t in ds if t not in owners];denied=[t for t in ds if t in owners and reg[owners[t]]['purpose_status']['local_display']!='OK']
        partial=[t for t in ds if 'PARTIAL' in table_map.get(t,{}).get('implementation_state','')]
        fs.append({'id':fid,'declared_dependency_status':'MISSING_INVENTORY' if not e else 'DATA_GAP' if missing else 'PERMISSION_BLOCKED' if denied else 'PARTIAL_SCOPE' if partial else 'DECLARED_DEPENDENCIES_PRESENT' if ds else 'NO_DECLARED_DATA_DEPENDENCIES','missing':missing,'denied':denied,'partial_scope':partial,'execution':'NOT_TESTED','host':'NOT_TESTED'})
    ts=[]
    for t in matrix:
        name=t['table'];rid=owners.get(name);ts.append({'table':name,'legacy_reported_rows':t.get('rows'),'active_owner':rid,'registered_rows':reg[rid]['tables'][name]['rows'] if rid else None,'recipe_resource':available.get(name),'declared_implementation_state':t.get('implementation_state'),'status':'REGISTERED_CONTENT_VERIFIED' if rid else 'DATA_GAP','legacy_parity':'NOT_TESTED'})
    return {'feature_count':len(fs),'route_count':len(rb['ids']),'action_count':len(ACTIONS),'baseline_ids_consistent':len(fs)==151 and len(set(fb['feature_ids']))==151 and set(entries)==set(fb['feature_ids']) and len(set(rb['ids']))==19 and set(ACTIONS)=={x['id'] for x in ab['actions']},'features':fs,'research_routes':[{'id':x,'execution':'NOT_TESTED','host':'NOT_TESTED'} for x in rb['ids']],'actions':[{'id':x,'execution':'NOT_TESTED'} for x in ACTIONS],'legacy_tables':ts,'registered_legacy_table_count':sum(x['active_owner'] is not None for x in ts),'legacy_table_count':len(ts),'warning':'Inventory and installed dependencies are not executed feature parity. No host or frozen 96-question test is implied.'}

def genotype_bridge_audit(path):
    with closing(ro(path)) as c:
        names={r[0] for r in c.execute('SELECT table_name FROM rm_table')}
        if not {'genotype_marker','marker_bridge_record'}<=names:return {'status':'DATA_GAP','reason':'genotype and bridge resources both required'}
        n=c.execute('SELECT count(*) FROM genotype_marker').fetchone()[0]
        b=c.execute('SELECT count(*) FROM marker_bridge_record').fetchone()[0]
        same=c.execute('SELECT count(*) FROM genotype_marker g JOIN marker_bridge_record m ON g.marker_id=m.marker_id AND g.dataset=m.dataset AND g.marker_name=m.marker_name').fetchone()[0]
        legacy=c.execute('SELECT count(*) FROM marker_bridge_record WHERE legacy_resolved=1').fetchone()[0]
        return {'status':'KEYS_MATCH_NOT_IDENTITY_APPROVAL' if n==b==same else 'KEY_MISMATCH_REVIEW_REQUIRED','genotype_markers':n,'bridge_markers':b,'exact_dataset_id_name_keys':same,'historical_resolved_preserved_separately':legacy,'old_coordinates_written_to_new_genotype':False,'approved_identity_count':0}


def make_plan(source,out):
    active=registry(source);rows=[]
    for rid,(p,r) in recipes().items():
        if rid not in active:rows.append({'resource_id':rid,'recipe':p.relative_to(ROOT).as_posix(),'source':None,'license_record':None,'requires':r.get('requires',[]),'source_hint':r.get('source',{}).get('file_name'),'source_expected_sha256':r.get('source',{}).get('expected_sha256'),'status':'NEEDS_LOCAL_PATH_AND_PERMISSION'})
    write(out,{'schema':'rc29-p6-local-plan-v1','source_sha256':pin(source),'install':rows,'note':'Fill only actual authorized local source paths and existing typed permission records. Leave unavailable entries null. No credentials. Relative source paths resolved from plan directory.'})

def order_jobs(jobs,active):
    pending=dict(jobs);ready=set(active);result=[]
    while pending:
        eligible=sorted(k for k,v in pending.items() if set(v[1].get('requires',[]))<=ready)
        if not eligible:break
        for k in eligible:result.append(k);ready.add(k);pending.pop(k)
    return result,sorted(pending)

def compare_legacy(path,clone):
    result=[]
    with closing(ro(path)) as a,closing(ro(clone)) as b:
        # Report logical/schema parity only. Do not use legacy unregistered data as verified facts.
        for t, in a.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            if not manager.SAFE.fullmatch(t) or t.startswith(('rm_','__')):continue
            if not b.execute('SELECT 1 FROM sqlite_master WHERE name=? AND type IN (\'table\',\'view\')',(t,)).fetchone():result.append({'table':t,'status':'MISSING'});continue
            ca=[r[1] for r in a.execute('PRAGMA table_info("'+t+'")')];cb=[r[1] for r in b.execute('PRAGMA table_info("'+t+'")')]
            if ca!=cb:result.append({'table':t,'status':'SCHEMA_DIFF_REVIEW_REQUIRED'});continue
            x,y=logical_hash(a,t),logical_hash(b,t);result.append({'table':t,'status':'EXACT_LOGICAL_MATCH' if x==y else 'CONTENT_DIFF_REVIEW_REQUIRED','legacy':x,'clone':y})
    return result

def history_test(original,original_hash,previous,previous_report,clone,clone_hash,current,marker_id,work):
    """Exercise a local three-snapshot selection history; never change host config.
    Older versions cannot silently restore a different licence record.
    External permission revocation still requires operator intervention; this is not production security.
    """
    if not previous or not previous_report:return {'status':'NOT_TESTED','reason':'previous clone and its independently recorded report required'}
    previous=Path(previous).resolve();pr=read(previous_report)
    if pr.get('source_sha256')!=original_hash or pr.get('status')!='PASS_CLONE_STORAGE' or pr.get('parity',{}).get('status')!='PASS_LOCAL_CLONE_PARITY':return {'status':'BLOCKED','reason':'previous clone lineage or local acceptance mismatch'}
    ph=pr['native_sha256'];work=Path(work);pointer=work/'history_pointer.json'
    paths={'original':(Path(original).resolve(),original_hash),'previous':(previous,ph),'new':(Path(clone).resolve(),clone_hash)}
    if len({str(x[0]) for x in paths.values()})!=3:return {'status':'BLOCKED','reason':'three distinct snapshots required'}
    result={'status':'BLOCKED','host_config_changed':False,'transitions':[],'restored_original':False,'external_revocation_monitoring':'NOT_IMPLEMENTED'}
    def select_env(p,h):
        os.environ.update(ONTBREED_NATIVE_PATH=str(p),ONTBREED_NATIVE_PIN=h,ONTBREED_NATIVE_LOCAL_TEST='1',ONTBREED_NATIVE_CACHE='1');clear_cache()
    def activate(label):
        import tempfile
        p,h=paths[label]
        if pin(p)!=h:raise ValueError('snapshot pin mismatch')
        if label!='original':select_env(p,h)
        else:select_env(paths['new'][0],clone_hash)
        # Recheck records and purposes before each activation, including rollback.
        actual=registry(p,verify=False)
        for rid,v in actual.items():
            if rid not in current or v['license_sha256']!=current[rid]['license_sha256'] or not v['record_consistent'] or v['purpose_status']['local_display']!='OK':raise ValueError('historical resource permission changed or denied: '+rid)
        item={'schema':'rc29-p6-local-history-v1','label':label,'active_path':str(p),'sha256':h,'host_config_changed':False}
        if not pointer.exists():write(pointer,item)
        else:
            fd,tmp=tempfile.mkstemp(prefix=pointer.name+'.',dir=work)
            with os.fdopen(fd,'w',encoding='utf-8') as f:json.dump(item,f);f.flush();os.fsync(f.fileno())
            os.replace(tmp,pointer)
        selected=read(pointer);chosen=Path(selected['active_path'])
        if pin(chosen)!=selected['sha256']:raise ValueError('selected snapshot pin mismatch')
        x=strip_action(execute_local_native('marker_interval_genes',chosen,marker_id))
        if x['status']!='OK':raise ValueError('selected marker Action unavailable')
        result['transitions'].append({'label':label,'action_status':x['status'],'action_sha256':digest(x)})
    try:
        if pointer.exists():raise ValueError('history pointer already exists')
        for label in ('original','previous','new','previous','original'):activate(label)
        result['status']='PASS_LOCAL_THREE_SNAPSHOT_ROLLBACK' if len({x['action_sha256'] for x in result['transitions']})==1 else 'ACTION_DIFF_REVIEW_REQUIRED'
    except Exception as e:result['reason']=str(e)
    finally:
        try:
            if pointer.exists() and read(pointer)['label']!='original':activate('original')
            result['restored_original']=pointer.exists() and read(pointer)['label']=='original'
        except Exception as e:result['restore_error']=str(e)
        select_env(paths['new'][0],clone_hash)
        if not result['restored_original']:result['status']='BLOCKED'
    return result


def run(source,plan,work,endpoint=None,legacy=None,marker_ids=None,qtl_ids=None,previous=None,previous_report=None):
    source=Path(source).resolve();work=Path(work).resolve();plan=Path(plan).resolve()
    initial=pin(source);config=read(plan)
    if config.get('schema')!='rc29-p6-local-plan-v1' or config.get('source_sha256')!=initial:raise ValueError('plan/source pin mismatch')
    with closing(ro(source)) as c:
        if is_clone(c):raise ValueError('use mutable staging source, not sealed clone')
    base=registry(source)
    if any(not v['verified'] or not v['record_consistent'] for v in base.values()):raise ValueError('source registry or licence record invalid')
    recs=recipes();jobs={};skipped={}
    for row in config['install']:
        rid=row['resource_id']
        if rid in jobs or rid in skipped or rid in base:raise ValueError('duplicate or existing resource in install plan: '+rid)
        if rid not in recs:raise ValueError('unknown resource: '+rid)
        p,r=recs[rid]
        if row.get('recipe')!=str(p.relative_to(ROOT)).replace('\\','/') and row.get('recipe')!=str(p.relative_to(ROOT)):raise ValueError('recipe mismatch: '+rid)
        if not row.get('source') or not row.get('license_record'):skipped[rid]='MISSING_SOURCE_OR_PERMISSION';continue
        jobs[rid]=(p,r,(plan.parent/row['source']).resolve(),(plan.parent/row['license_record']).resolve())
    for rid in set(recs)-set(base)-set(jobs)-set(skipped):skipped[rid]='OMITTED_FROM_PLAN'
    order,unready=order_jobs(jobs,base)
    work.mkdir(parents=True,exist_ok=False);stage=work/'staging.sqlite';clone=work/'native.sqlite';report=work/'rc29_patch6_report.json'
    out={'status':'BLOCKED','source_sha256':initial,'production_migration':False,'host_status':'NOT_TESTED_LOCAL_ONLY','install':{},'missing':{**skipped,**{k:'DEPENDENCY_UNAVAILABLE' for k in unready}}}
    try:
        with stage.open('xb'):pass
        with closing(ro(source)) as a,closing(sqlite3.connect(stage)) as b:a.backup(b)
        manager.write_integrity(stage)
        active=set(base)
        for rid in order:
            p,r,src,lic=jobs[rid]
            if not set(r.get('requires',[]))<=active:out['install'][rid]={'status':'BLOCKED_DEPENDENCY'};continue
            try:
                res=manager.install(p,src,stage,lic,False,log=lambda *args:None)
                out['install'][rid]={k:res[k] for k in ('status','resource_id','version','counts','source_sha256','content_hash','elapsed_s') if k in res}
                if res['status']=='OK':active.add(rid)
                else:out['install'][rid]['reason_category']='INSTALL_REJECTED';out['install'][rid]['reason']=res.get('reason','')
            except Exception as e:out['install'][rid]={'status':'BLOCKED','exception_type':type(e).__name__}
        before=registry(stage);out['staging_coverage']=coverage(before)
        if any(not v['verified'] or not v['record_consistent'] for v in before.values()):raise ValueError('staging registry or licence record invalid')
        ep=registry(endpoint) if endpoint else None
        if ep and any(not v['verified'] or not v['record_consistent'] for v in ep.values()):raise ValueError('endpoint registry or licence invalid')
        r=build(stage,clone,True,endpoint);out['clone']=r
        os.environ.update(ONTBREED_NATIVE_PIN=r['native_sha256'],ONTBREED_NATIVE_PATH=str(clone),ONTBREED_NATIVE_LOCAL_TEST='1',ONTBREED_NATIVE_CACHE='1');clear_cache()
        after=registry(clone);out['license_audit']=license_parity(before,after,ep);out['coverage']=coverage(after);out['genotype_bridge_audit']=genotype_bridge_audit(clone);out['recorded_permissions_before']=before;out['recorded_permissions_after']=after
        mids=marker_ids or [];qids=qtl_ids or []
        out['parity']=compare(stage,clone,r['native_sha256'],mids,qids,endpoint)
        from scripts.rc29_local_probes import execute as probe_operations,graph_probe
        out['operation_probes']=probe_operations(stage,clone,before,after)
        out['graph_probe']=graph_probe(stage,clone,before,after,read(ROOT/'baseline/research_routes_baseline.json')['ids'])
        if out['parity']['status']=='PASS_LOCAL_CLONE_PARITY' and out['license_audit']['status']=='PASS_RECORDED_LICENSE_INHERITANCE':
            r['parity']=out['parity'];out['pointer_test']=exercise(work/'local_pointer.json',stage,clone,r,mids,qids)
        else:out['pointer_test']={'status':'NOT_TESTED'}
        out['history_test']=history_test(source,initial,previous,previous_report,clone,r['native_sha256'],after,mids[0],work) if mids and out['pointer_test']['status']=='PASS_LOCAL_POINTER_ROLLBACK' else {'status':'NOT_TESTED'}
        if legacy:
            old=pin(legacy);out['legacy_comparison']=compare_legacy(legacy,clone);out['legacy_unchanged']=pin(legacy)==old
        out['status']='PASS_REQUESTED_LOCAL_EXPANSION' if out['parity']['status']=='PASS_LOCAL_CLONE_PARITY' and out['license_audit']['status']=='PASS_RECORDED_LICENSE_INHERITANCE' and out['pointer_test']['status']=='PASS_LOCAL_POINTER_ROLLBACK' and not out['missing'] and all(v['status']=='OK' for v in out['install'].values()) and mids and qids and out['coverage']['baseline_ids_consistent'] and all(v['status']=='PASS_EXECUTED_LOCAL_OPERATION' for v in out['operation_probes']['checks'].values()) and (not previous or out['history_test']['status']=='PASS_LOCAL_THREE_SNAPSHOT_ROLLBACK') and (not legacy or out.get('legacy_unchanged') is True) and out['graph_probe']['status']=='PASS_LOCAL_GRAPH_AND_FRAMEWORK' else 'PARTIAL_OR_BLOCKED'
    except Exception as e:out['error_type']=type(e).__name__;out['error']=str(e);out['status']='BLOCKED'
    finally:
        try:out['source_unchanged']=pin(source)==initial
        except Exception:out['source_unchanged']=False
        if not out['source_unchanged']:out['status']='BLOCKED'
        out['public_release']='BLOCKED';out['full_host_parity']='NOT_TESTED';write(report,out)
    return out

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest='command',required=True)
    a=s.add_parser('plan');a.add_argument('--source',required=True);a.add_argument('--out',required=True)
    a=s.add_parser('run');a.add_argument('--source',required=True);a.add_argument('--plan',required=True);a.add_argument('--work',required=True);a.add_argument('--endpoint-db');a.add_argument('--legacy-db');a.add_argument('--previous-clone');a.add_argument('--previous-report');a.add_argument('--marker-id',action='append',default=[]);a.add_argument('--qtl-id',action='append',default=[])
    a=s.add_parser('audit');a.add_argument('--db',required=True);a.add_argument('--out',required=True);a.add_argument('--pin')
    x=p.parse_args()
    if x.command=='plan':make_plan(x.source,x.out);return 0
    if x.command=='audit':
        if x.pin:os.environ.update(ONTBREED_NATIVE_PIN=x.pin,ONTBREED_NATIVE_PATH=str(Path(x.db).resolve()),ONTBREED_NATIVE_LOCAL_TEST='1')
        h=pin(x.db);r=registry(x.db);write(x.out,{'db_sha256':h,'resources':r,'coverage':coverage(r),'legal_clearance':'NOT_ESTABLISHED','host_status':'NOT_TESTED','source_unchanged':pin(x.db)==h});return 0
    r=run(x.source,x.plan,x.work,x.endpoint_db,x.legacy_db,x.marker_id,x.qtl_id,x.previous_clone,x.previous_report);print(r['status']);return 0 if r['status']=='PASS_REQUESTED_LOCAL_EXPANSION' else 2
if __name__=='__main__':raise SystemExit(main())
