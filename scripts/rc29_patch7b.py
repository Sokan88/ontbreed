#!/usr/bin/env python3
"""Run P7B against the accepted local-only P7 snapshot. No installation/download/mutation.
Outputs under private/ must never be shared. Public release stays blocked.
"""
import argparse,hashlib,json,sys,time,os
from pathlib import Path
from collections import Counter
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.p7b_research import route,action,digest,SEEDS,ROOT,load
from engine.action_registry import ACTIONS
from resource_manager.manager import sha256_file
from resource_manager.native_snapshot import signature,check,is_clone
from resource_manager.native_cutover import ro
from scripts.rc29_patch7 import pinned
from scripts.rc29_patch6 import registry
PIN='7ce2ffac9072d24574f31ee4ce04a456bb8d09d2d4f8aeda3853e5ad0bbf6f45'
SIZE=912474112

def write(p,x):
    with Path(p).open('x',encoding='utf-8') as f:json.dump(x,f,ensure_ascii=False,indent=2,allow_nan=False)

def resolve_db_pin(db):
    """Accept EITHER the frozen local-only P7 snapshot OR a locally-built database
    that carries a verified build seal. The frozen PIN/SIZE path is unchanged; a local
    build is never accepted on an arbitrary hash - it must have a matching seal written
    by the installer/build (sha256 == this file, host_cutover_approved False, built_by known)."""
    db=Path(db)
    if not db.is_file():raise ValueError('database file missing')
    side=Path(str(db)+'.rc29_local_only.json')
    if side.is_file():
        try:s=json.loads(side.read_text(encoding='utf-8-sig'))
        except Exception as e:raise ValueError('local seal unreadable: %s'%e)
        st=s.get('status');sh=s.get('sha256')
        if st=='LOCAL_TEST_ONLY' and sh==PIN and db.stat().st_size==SIZE and sha256_file(db)==PIN:
            return PIN,'FROZEN_P7_SNAPSHOT'
        if st=='LOCAL_BUILD_LOCAL_ONLY' and isinstance(sh,str) and len(sh)==64 and s.get('host_cutover_approved') is False and sha256_file(db)==sh and s.get('built_by') in ('ontbreed-installer','ontbreed-build_data','ontbreed-bootstrap'):
            return sh,'LOCAL_BUILD'
        raise ValueError('local seal present but does not validate this database (status=%r)'%st)
    raise ValueError('no local seal (%s.rc29_local_only.json): run install.ps1 or provide the frozen local-only snapshot'%db)

def validate_db(db,pin=None):
    db=Path(db)
    if pin is None:pin,mode=resolve_db_pin(db)
    elif pin==PIN:mode='FROZEN_P7_SNAPSHOT'
    else:mode='LOCAL_BUILD'
    if sha256_file(db)!=pin:raise ValueError('database changed during use (pin mismatch)')
    side=Path(str(db)+'.rc29_local_only.json');s=json.loads(side.read_text(encoding='utf-8-sig'))
    if s.get('sha256')!=pin or s.get('host_cutover_approved') is not False:raise ValueError('accepted local seal required')
    if mode=='FROZEN_P7_SNAPSHOT':
        with closing(ro(db)) as c:
            if not is_clone(c) or not check(c) or not c.execute('SELECT 1 FROM p7_storage_manifest WHERE schema_version=1').fetchone():raise ValueError('accepted professional storage marker missing')
        reg=registry(db)
        if len(reg)!=30 or any(not x['verified'] or not x['record_consistent'] or x['purpose_status']['local_display']!='OK' for x in reg.values()):raise ValueError('resource registry/permission mismatch')
        if {'expression_apple','phenotype_apple_bundle'} & set(reg):raise ValueError('blocked resources unexpectedly active')
        return reg
    # LOCAL_BUILD: verify independently recorded active resources, not just a self-written seal.
    if s.get('status')!='LOCAL_BUILD_LOCAL_ONLY':raise ValueError('local build seal status mismatch')
    with closing(ro(db)) as c:
        if c.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('local build database integrity failure')
    reg=registry(db)
    if not reg or any(not x['verified'] or not x['record_consistent'] or x.get('test_only_detected') or x['purpose_status']['local_display']!='OK' for x in reg.values()):
        raise ValueError('LOCAL_BUILD_RESOURCE_REGISTRY_NOT_VERIFIED')
    return reg

def summarize_route(x):
    return {'route_id':x['route_id'],'execution':'LOCAL_RESEARCH_WORKFLOW_EXECUTED_REVIEW_REQUIRED','output_sha256':digest(x),'bounded_result':x['bounded_result'],'target_judgment':x['target_judgment'],'scientific_task_completion':x['scientific_task_completion'],'relation_counts':dict(Counter(r['predicate'] for r in x['relations'])),'catalogue_status':x['catalogue']['status'],'catalogue_matches':x['catalogue'].get('total',0),'source_coverage_status':x['source_coverage'].get('status'),'retrieval_attempts':len(x['retrieval']),'retrieval_status_counts':dict(Counter(r['status'] or 'UNKNOWN' for r in x['retrieval'])),'interval_action_attempts':len(x['actions']),'gate_decisions':[g['rule_decision'] for g in x['gates']],'scientific_claim_approved':False,'host':'NOT_TESTED'}

def main():
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('--work',required=True);p.add_argument('--confirm-local-only',action='store_true');p.add_argument('--marker-id',default='GDRM:1');p.add_argument('--qtl-id',default='GDR:10003');a=p.parse_args()
    if not a.confirm_local_only:p.error('explicit local-only acceptance required')
    db=Path(a.db).resolve();work=Path(a.work).resolve();work.mkdir(parents=True,exist_ok=False);(work/'private').mkdir();(work/'shareable').mkdir()
    result={'status':'PARTIAL_OR_BLOCKED','public_release':'BLOCKED','production_migration':False,'external_model_transfer':'BLOCKED','frozen_96':'NOT_TESTED','host':'NOT_TESTED','routes':[],'actions':[],'method_contracts':[]}
    start=time.monotonic()
    try:
        baseline=load('baseline/feature_baseline.json');rs=load('baseline/research_routes_baseline.json');ids=baseline['feature_ids']
        if len(ids)!=151 or len(set(ids))!=151 or set(rs['ids'])!=set(SEEDS):raise ValueError('baseline inventory mismatch')
        manifest=load('scripts/p7b_baseline_pins.json')
        for f,h in manifest.items():
            if sha256_file(ROOT/f)!=h:raise ValueError('frozen baseline/source mismatch: '+f)
        result['baseline_pins_verified']=True
        with pinned(db,PIN):
            sig=signature(db);reg=validate_db(db);result['active_resources']=len(reg)
            result['resource_registry_sha256']=digest(reg)
            # actual 19 independent route calls; one route failure does not disappear
            for rid in rs['ids']:
                t=time.monotonic()
                try:
                    x=route(str(db),rid);write(work/'private'/('route_'+rid+'.json'),x);y=summarize_route(x)
                except Exception as e:y={'route_id':rid,'execution':'FAILED','error_type':type(e).__name__,'scientific_task_completion':'NOT_ESTABLISHED'}
                y['elapsed_s']=time.monotonic()-t;result['routes'].append(y)
                print(rid,y['execution'],y.get('bounded_result',''),flush=True)
            for aid in ACTIONS:
                t=time.monotonic()
                try:
                    kw={'record_id':a.qtl_id} if aid=='locate_candidates' else {'record_id':a.marker_id,'kind':'marker'} if aid=='evaluate_marker_utility' else {}
                    x=action(str(db),aid,**kw);write(work/'private'/('action_'+aid+'.json'),x)
                    y={'action_id':aid,'execution':'GATE_EXECUTED_REVIEW_REQUIRED','scope':x['execution_scope'],'output_sha256':digest(x),'decision':x['gate']['rule_decision'],'condition_states':{k:v['state'] for k,v in x['gate']['conditions'].items()},'scientific_claim_approved':False,'native_status':(x.get('native') or {}).get('status')}
                except Exception as e:y={'action_id':aid,'execution':'FAILED','error_type':type(e).__name__}
                y['elapsed_s']=time.monotonic()-t;result['actions'].append(y)
            if signature(db)!=sig or sha256_file(db)!=PIN:raise ValueError('snapshot changed during run')
            result['source_unchanged']=True
        # Method/procedure/rule contracts inventoried, not equated to execution.
        method_rows=[json.loads(line) for line in (ROOT/'pack_publish/kb/methods.jsonl').read_text(encoding='utf-8-sig').splitlines() if line.strip()]
        by_id={x['id']:x for x in method_rows}
        for fid in ids:
            if fid.startswith('breeding_method:'):
                k=fid.split(':',1)[1];x=by_id.get(k)
                result['method_contracts'].append({'id':fid,'contract_present':x is not None,'contract_sha256':digest(x) if x else None,'execution':'NOT_TESTED','note':'lookup is not applicability evaluation'})
        # Preserve all 151; distinguish route/workflow, gate, host and method checks.
        rr={x['route_id']:x for x in result['routes']};aa={x['action_id']:x for x in result['actions']}
        ledger=[]
        for fid in ids:
            k,name=fid.split(':',1);r={'id':fid,'execution':'NOT_TESTED','scientific_acceptance':'NOT_TESTED','host':'NOT_TESTED'}
            if k=='research_path':r.update(local_workflow=rr[name]['execution'],target_judgment=rr[name].get('target_judgment','UNKNOWN'),output_sha256=rr[name].get('output_sha256'))
            if k=='action':r.update(local_gate=aa[name]['execution'],scope=aa[name].get('scope'),output_sha256=aa[name].get('output_sha256'))
            if k=='mcp_tool':r['reason']='ACTUAL_MCP_DEPLOYMENT_AND_PROTOCOL_TRACE_REQUIRED'
            ledger.append(r)
        result['feature_ledger']=ledger;result['local_route_workflows_returned']=sum(x['execution'].startswith('LOCAL_') for x in result['routes']);result['action_gates_returned']=sum(x['execution'].startswith('GATE_') for x in result['actions']);result['full_scientific_routes_accepted']=0;result['full_feature_entries_accepted']=0
    except Exception as e:
        result['run_error_type']=type(e).__name__;print('P7B blocked:',type(e).__name__,file=sys.stderr)
        write(work/'private'/'failure.json',{'error_type':type(e).__name__,'message':str(e)})
    result['elapsed_s']=time.monotonic()-start;write(work/'shareable'/'local_execution_summary.json',result)
    print('PARTIAL_OR_BLOCKED; review shareable output before upload',flush=True);return 2
if __name__=='__main__':raise SystemExit(main())
