#!/usr/bin/env python3
"""Batch 4B local-only runner. Fresh source replay; private proof traces; aggregate export only."""
import argparse,json,sys
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.p7b3_linkage import history,route_overlay,ReviewedClaims,ContextBindings,SEEDS,PROCS,execute_action,read_pinned,digest
from engine.p7b4_adjudication import audit,bounded_task
from engine.p7b4_procedures import compile_spec
from engine.p7b4b_reasoning import RequirementBindings,annotation_diagnostics,chains_and_actions,requirement_results,procedure_frontier,counts,context_review
from engine.action_registry import ACTIONS
from scripts.rc29_patch7b import validate_db,PIN,write
from scripts.rc29_patch7b_batch2 import discover_examples,defaults
from scripts.rc29_patch7 import pinned
from scripts.rc29_patch7b_batch4 import read_local
from resource_manager.native_snapshot import signature
from resource_manager.manager import sha256_file
PRIOR_PIN='c6d263a65975aa6be7bc37ff2134ab9decd75c23d742b4182268afe1e3864b88'

def prior_report(path):
    s=read_pinned(path,PRIOR_PIN,2*1024*1024)
    if s['schema']!='rc29-p7b-batch4-run-v1' or s['audit_occurrences']!=491 or s['historical_edge_exact_replay_complete'] is not True or s['source_unchanged'] is not True or s['history_unchanged_and_authorized_at_end'] is not True or s['check_count']!=57:raise ValueError('prior accepted run mismatch')
    routes={x['route_id']:x for x in s['routes']}
    if set(routes)!=set(SEEDS) or len(routes)!=len(s['routes']) or any(x['status']!='EXECUTED' for x in routes.values()):raise ValueError('prior route coverage mismatch')
    return routes

def compare(r,o,a,t):
    return (r['fresh_edges']==len(o['links']) and r['fresh_nodes']==len(o['nodes']) and r['audit_states']==counts(a,'bounded_verdict') and r['audit_reasons']==counts(a,'reason') and r['bounded_task_states']==counts(t,'bounded_task_status'))

def run(a):
    db=Path(a.db).resolve();assets=Path(a.assets).resolve();work=Path(a.work).resolve();root=Path(__file__).resolve().parents[1]
    inputs=[root,db,assets,Path(a.prior_summary).resolve()]+[Path(v).resolve() for v in (a.cases,a.reviews,a.requirement_bindings,a.context_bindings) if v]
    if any(work==p or work in p.parents or p in work.parents for p in inputs):raise ValueError('independent work directory required')
    work.mkdir(parents=True,exist_ok=False);private=work/'private';private.mkdir(mode=0o700);share=work/'shareable';share.mkdir()
    out={'schema':'rc29-p7b-batch4b-run-v1','status':'PARTIAL_OR_BLOCKED','public_release':'BLOCKED','external_model_transfer':'BLOCKED','production_migration':False,'authoritative_release':False,'full_scientific_acceptance':0,'host':'NOT_TESTED','frozen96':'NOT_TESTED','routes':[],'actions':[],'procedures':[]}
    try:
        prior=prior_report(a.prior_summary);cfg=read_local(a.cases) if a.cases else {}
        if set(cfg)-{'actions','procedure_contexts'} or set(cfg.get('actions',{}))-set(ACTIONS) or set(cfg.get('procedure_contexts',{}))-set(PROCS):raise ValueError('invalid case IDs')
        if (a.reviews is None)!=(a.review_pin is None):raise ValueError('review path and pin required together')
        reviews=ReviewedClaims(a.reviews,a.review_pin);bind=RequirementBindings(a.requirement_bindings,a.requirement_pin)
        ctx=ContextBindings(a.context_bindings,a.context_pin);graph,tree=history(assets);out['history_verified']=7
        with pinned(db,PIN):
            sig=signature(db);out['active_resources_verified']=len(validate_db(db));replays=[]
            for rid in SEEDS:
                try:
                    overlay=route_overlay(str(db),graph,rid)['overlay'];aud=audit(str(db),overlay);tasks=bounded_task(str(db),overlay,aud)
                    same=compare(prior[rid],overlay,aud,tasks);replays.append(same)
                    if not same:raise ValueError('prior aggregate replay differs; do not propagate')
                    d=annotation_diagnostics(str(db),overlay,aud);chains,calls=chains_and_actions(str(db),overlay,aud,tasks)
                    mapping=context_review(graph,tree,overlay,aud,ctx,PIN);attested=bind.evaluate(str(db),rid,reviews);req,scoped=requirement_results(overlay,aud,attested)
                    payload={'route_id':rid,'fresh_overlay':overlay,'fresh_audit':aud,'positional_actions':tasks,'bounded_chains':chains,'passport_actions':calls,'annotation_diagnostics':d,'requirements':req,'scoped_check_assessments':scoped,'context_review':mapping,'full_application_judgment':'UNKNOWN'}
                    write(private/('route_'+rid+'.json'),payload)
                    v={'route_id':rid,'status':'EXECUTED','prior_aggregate_replay':True,'audit_states':counts(aud,'bounded_verdict'),'positional_tasks':counts(chains,'position_task_state'),'verified_annotation_children':sum(len(x['source_annotation_children']) for x in chains),'passport_calls':counts(calls,'exact_source_record'),'annotation_failures':len(d),'context_states':counts(mapping['pending'],'status'),'reviewed_context_links':len(mapping['links']),'rejected_unverified_context_targets':mapping['rejected_unverified_targets'],'invalid_context_bindings':mapping['invalid_binding_count'],'annotation_failure_reasons':dict(Counter(r for x in d for r in x['reasons'])),'check_count':len({x['check_index'] for x in req}),'requirement_count':len(req),'bounded_source_requirement_count':sum(bool(x['bounded_source_findings']) for x in req),'attested_requirement_states':dict(Counter(x['assessment']['state'] for x in attested)),'scoped_conjunctions':counts(scoped,'attested_requirement_conjunction'),'full_application_judgment':'UNKNOWN'}
                except Exception as exc:
                    v={'route_id':rid,'status':'FAILED','error_type':type(exc).__name__}
                    write(private/('failure_'+rid+'.json'),{'error_type':type(exc).__name__,'message':str(exc)})
                out['routes'].append(v);print(rid,v['status'],flush=True)
            if len(replays)!=19 or not all(replays) or any(v['status']!='EXECUTED' for v in out['routes']):raise ValueError('incomplete fresh replay; no global acceptance')
            out['prior_aggregate_replay_complete']=True
            # Every Action still uses its frozen parameters/conditions; no semantic claim can be injected.
            ex=discover_examples(str(db));cases=defaults(ex);cases.update(cfg.get('actions',{}))
            for aid in ACTIONS:
                try:
                    x=execute_action(str(db),aid,cases.get(aid,{}));write(private/('action_'+aid+'.json'),x);v={'action_id':aid,'status':x['status'],'judgment':x['judgment'],'conditions':{k:z['state'] for k,z in x['conditions'].items()},'unresolved':x['unresolved']}
                except Exception as exc:v={'action_id':aid,'status':'FAILED','error_type':type(exc).__name__}
                out['actions'].append(v)
            if signature(db)!=sig or sha256_file(db)!=PIN:raise ValueError('snapshot changed')
            out['source_unchanged']=True
        history(assets);out['history_unchanged_and_authorized_at_end']=True
        for pid in PROCS:
            x=compile_spec(pid,cfg.get('procedure_contexts',{}).get(pid,{}));front=procedure_frontier(x);write(private/('procedure_'+pid.split(':')[1]+'.json'),{'spec':x,'frontier':front});out['procedures'].append({'procedure_id':pid,'step_statuses':counts(front,'status'),'readiness':'UNKNOWN','execution':'NOT_EXECUTED','mcp_execution_spec_installed':False})
        out['check_count']=sum(x['check_count'] for x in out['routes']);out['requirement_count']=sum(x['requirement_count'] for x in out['routes']);out['run_completed']=all(x['status']!='FAILED' for x in out['actions'])
    except Exception as exc:
        out['run_error_type']=type(exc).__name__;out['run_completed']=False;write(private/'failure.json',{'error_type':type(exc).__name__,'message':str(exc)})
    write(share/'batch4b_summary.json',out);print('PARTIAL_OR_BLOCKED; private evidence must remain local',flush=True)
    return 2 if out.get('run_completed') else 1
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('db','assets','work','prior-summary'):p.add_argument('--'+k,required=True)
    for k in ('cases','reviews','review-pin','requirement-bindings','requirement-pin','context-bindings','context-pin'):p.add_argument('--'+k)
    p.add_argument('--confirm-local-only',action='store_true');a=p.parse_args()
    if not a.confirm_local_only:p.error('explicit local-only confirmation required')
    raise SystemExit(run(a))
