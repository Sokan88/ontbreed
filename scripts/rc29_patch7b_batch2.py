#!/usr/bin/env python3
"""Read-only run of P7B2. Private outputs are not return-package material."""
import argparse,json,sys,os,time
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.p7b2_science import (execute,run_route,ReviewedClaims,methods,assess_method,evaluate_rules,registered,PASSPORT,POP,SEEDS,digest)
from engine.action_registry import ACTIONS
from scripts.rc29_patch7b import validate_db,PIN
from scripts.rc29_patch7 import pinned
from resource_manager.native_snapshot import signature
from resource_manager.manager import sha256_file

def write(path,x):
    with path.open('x',encoding='utf-8') as f:json.dump(x,f,ensure_ascii=False,indent=2,allow_nan=False)

def discover_examples(db):
    """Deterministic source-key examples, not a common material/population or a breeding target."""
    out={}
    with registered(db,'gdr_germplasm','gdr_germplasm') as (c,_):
        rows=c.execute('SELECT "Unique Name","Dataset" FROM gdr_germplasm WHERE coalesce("Unique Name",\'\')<>\'\' AND coalesce("Dataset",\'\')<>\'\' GROUP BY "Unique Name","Dataset" HAVING count(*)=1 ORDER BY "Unique Name","Dataset" LIMIT 1').fetchone()
        if rows:out['material']={'resource':'gdr_germplasm','key':dict(zip(('Unique Name','Dataset'),rows))}
    with registered(db,POP,'genotype_source') as (c,_):
        r=c.execute('SELECT dataset FROM genotype_source WHERE dataset IS NOT NULL AND dataset<>\'\' ORDER BY dataset LIMIT 1').fetchone()
        if r:out['population']={'dataset':r[0]}
    if 'population' in out:
        dataset=out['population']['dataset']
        with registered(db,POP,'genotype_marker') as (c,_):
            r=c.execute('SELECT marker_id FROM genotype_marker WHERE dataset=? ORDER BY marker_id LIMIT 1',(dataset,)).fetchone()
            if r:out['marker']={'dataset':dataset,'marker_id':r[0]}
        if 'marker' in out:
            with registered(db,POP,'genotype_call') as (c,_):
                m=out['marker'];r=c.execute('SELECT sample FROM genotype_call WHERE dataset=? AND marker_id=? AND sample IS NOT NULL AND sample<>\'\' GROUP BY sample HAVING count(*)=1 ORDER BY sample LIMIT 1',(dataset,m['marker_id'])).fetchone()
                if r:out['sample']={**m,'sample':r[0]}
    with registered(db,'gdr_qtl_apple','apple_qtl') as (c,_):
        r=c.execute('SELECT qtl_id FROM apple_qtl WHERE qtl_id IS NOT NULL AND start IS NOT NULL AND end IS NOT NULL ORDER BY qtl_id LIMIT 1').fetchone()
        if r:out['qtl']={'kind':'qtl','record_id':r[0]}
    return out

def defaults(ex):
    # Separate calls, NEVER join automatically selected examples across sources.
    return {'investigate_identity':ex.get('material',{}),'inspect_material_pedigree':ex.get('material',{}), 'resolve_study_material':ex.get('sample',ex.get('marker',ex.get('population',{}))), 'evaluate_marker_utility':ex.get('marker',{}),'locate_candidates':ex.get('qtl',{}),'assess_research_lead':{'route_id':'acid'}}

def run(a):
    db=Path(a.db).resolve();work=Path(a.work).resolve();work.mkdir(parents=True,exist_ok=False)
    private=work/'private';private.mkdir(mode=0o700);share=work/'shareable';share.mkdir()
    out={'schema':'rc29-p7b-batch2-run-v1','status':'PARTIAL_OR_BLOCKED','external_model_transfer':'BLOCKED','public_release':'BLOCKED','production_migration':False,'full_scientific_acceptance':0,'routes':[],'actions':[],'methods':[],'procedures':'SEPARATE_ACTUAL_MCP_REQUIRED','host':'NOT_TESTED','frozen96':'NOT_TESTED'}
    try:
        cfg=json.loads(Path(a.cases).read_text(encoding='utf-8-sig')) if a.cases else {}
        if set(cfg)-{'actions','targets','route_actions','method_objectives','rule_request'} or set(cfg.get('actions',{}))-set(ACTIONS) or set(cfg.get('targets',{}))-set(SEEDS) or set(cfg.get('route_actions',{}))-set(SEEDS):raise ValueError('unknown case IDs')
        reviews=ReviewedClaims(a.reviews,a.review_pin)
        with pinned(db,PIN):
            sig=signature(db);reg=validate_db(db);out['active_resources']=len(reg)
            try:ex=discover_examples(str(db));write(private/'source_examples.json',ex)
            except Exception as e:ex={};out['source_examples_error_type']=type(e).__name__
            cases=defaults(ex);cases.update(cfg.get('actions',{}))
            for aid in ACTIONS:
                try:
                    x=execute(str(db),aid,cases.get(aid,{}));write(private/('action_'+aid+'.json'),x)
                    y={'action_id':aid,'status':x['status'],'operation_status':x['operation_status'],'condition_states':{k:v['state'] for k,v in x['conditions'].items()},'operation_results':{k:{'status':v['status'],'reason_code':v['reason_code']} for k,v in x['operations'].items()},'judgment':x['judgment'],'rule_decision':x['rule_decision'],'output_sha256':digest(x),'scientific_claim_approved':False}
                except Exception as e:y={'action_id':aid,'status':'FAILED','error_type':type(e).__name__}
                out['actions'].append(y);print(aid,y['status'],flush=True)
            for rid in SEEDS:
                try:
                    x=run_route(str(db),rid,reviews,cfg.get('targets',{}).get(rid),cfg.get('route_actions',{}).get(rid));write(private/('route_'+rid+'.json'),x)
                    y={'route_id':rid,'status':'EXECUTED','bounded_result':x['bounded_result'],'target_judgment':x['target_judgment'],'target_review_reason':x['target_review']['reason_code'],'explicit_context_actions':{k:{'status':v['status'],'judgment':v['judgment']} for k,v in x['explicit_context_actions'].items()},'accession_discovery':{k:{'status':v['status'],'match_count':v.get('match_count')} for k,v in x['accession_discovery'].items()},'full_application_judgment':x['full_application_judgment'],'scientific_task_completion':x['scientific_task_completion'],'output_sha256':digest(x)}
                except Exception as e:y={'route_id':rid,'status':'FAILED','error_type':type(e).__name__}
                out['routes'].append(y);print(rid,y['status'],flush=True)
            if signature(db)!=sig or sha256_file(db)!=PIN:raise ValueError('source snapshot changed')
            out['source_unchanged']=True
        for mid in methods():
            x=assess_method(mid,cfg.get('method_objectives',{}).get(mid));write(private/('method_'+mid.replace(':','_')+'.json'),x)
            out['methods'].append({'method_id':mid,'status':x['status'],'judgment':x['judgment'],'condition_states':[c['condition']['state'] for c in x['checks']],'output_sha256':digest(x),'experimental_method_executed':False})
        x=evaluate_rules(cfg.get('rule_request',{}));write(private/'rules.json',x)
        out['rules']={'status':x['status'],'rules_count':x['rules_count'],'baseline_manifest_count':x['baseline_manifest_count'],'match_states':dict(Counter(r['scope_match'] for r in x['rows'])),'output_sha256':digest(x),'scientific_recommendation_released':False}
    except Exception as e:out['run_error_type']=type(e).__name__;write(private/'failure.json',{'error_type':type(e).__name__,'message':str(e)})
    write(share/'batch2_summary.json',out);print('PARTIAL_OR_BLOCKED; review shareable summary only',flush=True);return 2

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('--work',required=True);p.add_argument('--cases');p.add_argument('--reviews');p.add_argument('--review-pin');p.add_argument('--confirm-local-only',action='store_true');a=p.parse_args()
    if not a.confirm_local_only:p.error('local-only confirmation required')
    raise SystemExit(run(a))
