#!/usr/bin/env python3
"""Run Batch 3 in a local-only independent process; no server or model calls."""
import argparse,json,sys
from pathlib import Path
from collections import Counter
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.p7b3_linkage import history,route_overlay,CheckBindings,ContextBindings,ReviewedClaims,execute_action,procedure_plan,PROCS,SEEDS,digest,methods,assess_method,evaluate_rules
from engine.action_registry import ACTIONS
from scripts.rc29_patch7b import validate_db,PIN
from scripts.rc29_patch7b_batch2 import discover_examples,defaults,write
from scripts.rc29_patch7 import pinned
from resource_manager.native_snapshot import signature
from resource_manager.manager import sha256_file

def run(a):
    db=Path(a.db).resolve();assets=Path(a.assets).resolve();work=Path(a.work).resolve();root=Path(__file__).resolve().parents[1]
    if any(work==p or p in work.parents or work in p.parents for p in (root,assets)) or work==db or db in work.parents or work in db.parents:raise ValueError('new separate private work directory required')
    work.mkdir(parents=True,exist_ok=False);private=work/'private';private.mkdir(mode=0o700);share=work/'shareable';share.mkdir()
    out={'schema':'rc29-p7b-batch3-run-v1','status':'PARTIAL_OR_BLOCKED','external_model_transfer':'BLOCKED','public_release':'BLOCKED','production_migration':False,'full_scientific_acceptance':0,'routes':[],'actions':[],'methods':[],'procedures':[],'host':'NOT_TESTED','frozen96':'NOT_TESTED','private_output_not_shareable':True}
    try:
        cfg=json.loads(Path(a.cases).read_text(encoding='utf-8-sig')) if a.cases else {}
        if set(cfg)-{'actions','procedure_contexts','method_objectives','rule_request'} or set(cfg.get('actions',{}))-set(ACTIONS) or set(cfg.get('procedure_contexts',{}))-set(PROCS) or set(cfg.get('method_objectives',{}))-set(methods()):raise ValueError('unknown case field')
        reviews=ReviewedClaims(a.reviews,a.review_pin);bindings=CheckBindings(a.bindings,a.binding_pin);context_bindings=ContextBindings(a.context_bindings,a.context_pin)
        graph,tree=history(assets);out['historical_pins_verified']=7;out['historical_counts']={'tree_nodes':len(tree['nodes']),'tree_links':len(tree['links']),'graph_nodes':len(graph['nodes']),'graph_links':len(graph['links']),'routes':len(graph['routes']),'dossiers':len(graph['dossiers']),'research_tables':len(graph['research_tables'])}
        with pinned(db,PIN):
            sig=signature(db);reg=validate_db(db);out['active_resources_verified']=len(reg);out['registry_sha256']=digest(reg)
            try:ex=discover_examples(str(db));write(private/'source_examples.json',ex)
            except Exception as e:ex={};out['source_examples_error_type']=type(e).__name__
            cases=defaults(ex);cases.update(cfg.get('actions',{}))
            for aid in ACTIONS:
                try:
                    x=execute_action(str(db),aid,cases.get(aid,{}));write(private/('action_'+aid+'.json'),x)
                    y={'action_id':aid,'status':x['status'],'operation_status':x['operation_status'],'judgment':x['judgment'],'operations':{k:{'status':v['status'],'reason_code':v.get('reason_code')} for k,v in x['operations'].items()},'conditions':{k:v['state'] for k,v in x['conditions'].items()},'output_sha256':digest(x),'scientific_claim_approved':False}
                except Exception as e:y={'action_id':aid,'status':'FAILED','error_type':type(e).__name__}
                out['actions'].append(y)
            for rid in SEEDS:
                try:
                    x=route_overlay(str(db),graph,rid);x['check_assessments']=bindings.evaluate(str(db),rid,reviews);x['context_mappings']=context_bindings.project(graph,tree,x['overlay'],PIN);write(private/('route_'+rid+'.json'),x)
                    o=x['overlay'];y={'route_id':rid,'status':'EXECUTED','new_nodes':len(o['nodes']),'new_links':len(o['links']),'predicate_counts':dict(Counter(e['predicate'] for e in o['links'])),'resource_ids_used':sorted({n['source']['resource_id'] for n in o['nodes'] if 'resource_id' in n['source']}|({'literature_fulltext'} if any(n['type']=='EvidenceLocator' for n in o['nodes']) else set())), 'reviewed_context_links':len(x['context_mappings']['links']), 'context_binding_issues':len(x['context_mappings']['issues']),'position_chain_count':x['position_chain_count'],'catalogue_matches':x['catalogue_matches'],'bounded_judgments':{k:v['state'] for k,v in x['bounded_judgments'].items()},'issue_codes':dict(Counter(i['reason'] for i in x['issues'])),'check_count':len(x['check_assessments']),'reviewed_proposition_states':dict(Counter(z['status'] for c in x['check_assessments'] for z in c['proposition_assessments'])),'full_application_judgment':'UNKNOWN','output_sha256':digest(x)}
                except Exception as e:y={'route_id':rid,'status':'FAILED','error_type':type(e).__name__}
                out['routes'].append(y);print(rid,y['status'],flush=True)
            if signature(db)!=sig or sha256_file(db)!=PIN:raise ValueError('source snapshot changed')
            out['source_unchanged']=True
        # Recheck display grants and all historical bytes before declaring preservation.
        history(assets);out['history_unchanged_and_authorized_at_end']=True
        for pid in PROCS:
            x=procedure_plan(pid,cfg.get('procedure_contexts',{}).get(pid,{}));write(private/('procedure_'+pid.split(':')[1]+'.json'),x)
            out['procedures'].append({'procedure_id':pid,'status':x['status'],'branch_states':x['branch_states'],'step_states':dict(Counter(s['branch_status'] for s in x['steps'])),'output_sha256':digest(x),'scientifically_authorized':False,'mcp_execution_spec_installed':False})
        for mid in methods():
            x=assess_method(mid,cfg.get('method_objectives',{}).get(mid));write(private/('method_'+mid.replace(':','_')+'.json'),x)
            out['methods'].append({'method_id':mid,'judgment':x['judgment'],'output_sha256':digest(x),'experimental_method_executed':False})
        x=evaluate_rules(cfg.get('rule_request',{}));write(private/'rules.json',x)
        out['rules']={'rules_count':x['rules_count'],'baseline_manifest_count':x['baseline_manifest_count'],'match_states':dict(Counter(r['scope_match'] for r in x['rows'])),'scientific_recommendation_released':False}
        out['overlay_resource_ids_used']=sorted({i for r in out['routes'] for i in r.get('resource_ids_used',[])})
    except Exception as e:
        out['run_error_type']=type(e).__name__;write(private/'failure.json',{'error_type':type(e).__name__,'message':str(e)})
    write(share/'batch3_summary.json',out);print('PARTIAL_OR_BLOCKED; private directory must not be shared',flush=True);return 2

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('--assets',required=True);p.add_argument('--work',required=True);p.add_argument('--cases');p.add_argument('--reviews');p.add_argument('--review-pin');p.add_argument('--bindings');p.add_argument('--binding-pin');p.add_argument('--context-bindings');p.add_argument('--context-pin');p.add_argument('--confirm-local-only',action='store_true');a=p.parse_args()
    if not a.confirm_local_only:p.error('explicit local-only confirmation required')
    raise SystemExit(run(a))
