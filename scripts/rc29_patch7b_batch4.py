#!/usr/bin/env python3
"""Local-only replay audit, revalidation, bounded joins and private review worklist."""
import argparse,hashlib,json,sys
from collections import Counter
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.p7b3_linkage import (history,route_overlay,CheckBindings,ReviewedClaims,execute_action,PROCS,SEEDS,digest,methods,assess_method,evaluate_rules,ContextBindings)
from engine.p7b4_adjudication import audit,check_worklist,bounded_task
from engine.p7b4_resources import PROBES,probe,extend_gene,extend_annotation,lookup_trait,match_bibliographic_ids,inspect_marker_bridge,inspect_ppi_endpoint
from engine.p7b4_procedures import compile_spec
from engine.p7b4_review_contracts import enrich
from engine.action_registry import ACTIONS
from scripts.rc29_patch7b import validate_db,PIN,write
from scripts.rc29_patch7b_batch2 import discover_examples,defaults
from scripts.rc29_patch7 import pinned
from resource_manager.native_snapshot import signature
from resource_manager.manager import sha256_file
PRIOR_PIN='80b09535b45870d140281c87f622a0994e7a3a9147e54e356c63062809e1150b'

def read_local(p,cap=16*1024*1024):
    p=Path(p)
    if p.is_symlink() or not p.is_file() or p.stat().st_size>cap:raise ValueError('invalid private file')
    return json.loads(p.read_bytes())

def prior_summary(prior):
    if not prior:return None
    p=Path(prior)/'shareable'/'batch3_summary.json'
    if p.is_symlink() or p.stat().st_size>2*1024*1024 or sha256_file(p)!=PRIOR_PIN:raise ValueError('returned Batch3 summary identity mismatch')
    x=read_local(p)
    if set(r['route_id'] for r in x['routes'])!=set(SEEDS) or sum(r['new_links'] for r in x['routes'])!=491:raise ValueError('historical edge count mismatch')
    return {r['route_id']:r for r in x['routes']}

def compare_prior(prior,summary,rid,fresh):
    if summary is None:return {'status':'PRIOR_RUN_NOT_SUPPLIED','historical_edge_coverage':0}
    x=read_local(Path(prior)/'private'/('route_'+rid+'.json'))
    if digest(x)!=summary[rid]['output_sha256']:raise ValueError('prior route output hash mismatch')
    old=x['overlay'];a={e['id']:digest(e) for e in old['links']};b={e['id']:digest(e) for e in fresh['links']}
    if len(a)!=summary[rid]['new_links']:raise ValueError('prior edge count mismatch')
    # An unchanged edge is a replay, NOT independent validation; audit records are separate.
    return {'status':'PRIOR_OUTPUT_PIN_VERIFIED','historical_edge_coverage':len(a),'unchanged_edges':sum(b.get(k)==v for k,v in a.items()),'changed_edges':sum(k in b and b[k]!=v for k,v in a.items()),'missing_edges':len(set(a)-set(b)),'new_edges':len(set(b)-set(a)),'prior_edges_not_replayed':[k for k,v in a.items() if b.get(k)!=v]}

def summarize_extensions(ext):
    return {'statuses':dict(Counter(x['status'] for x in ext)),'supported_resource_ids':sorted({x['resource_id'] for x in ext if x['status']=='BOUNDED_LINK_SUPPORTED'}),'candidate_resource_ids':sorted({x['resource_id'] for x in ext if x['status']=='CANDIDATE_ONLY'})}

def run(a):
    db=Path(a.db).resolve();assets=Path(a.assets).resolve();work=Path(a.work).resolve();root=Path(__file__).resolve().parents[1];prior=Path(a.prior_run).resolve() if a.prior_run else None
    if any(work==p or work in p.parents or p in work.parents for p in [root,assets,db]+([prior] if prior else [])):raise ValueError('new independent private work directory required')
    work.mkdir(parents=True,exist_ok=False);private=work/'private';private.mkdir(mode=0o700);share=work/'shareable';share.mkdir()
    out={'schema':'rc29-p7b-batch4-run-v1','status':'PARTIAL_OR_BLOCKED','full_scientific_acceptance':0,'authoritative_release':False,'external_model_transfer':'BLOCKED','public_release':'BLOCKED','production_migration':False,'host':'NOT_TESTED','frozen96':'NOT_TESTED','routes':[],'actions':[],'resource_probes':[],'methods':[],'procedures':[]}
    try:
        cfg=read_local(a.cases) if a.cases else {}
        if set(cfg)-{'actions','procedure_contexts','method_objectives','rule_request','co_ids'} or set(cfg.get('actions',{}))-set(ACTIONS) or set(cfg.get('procedure_contexts',{}))-set(PROCS) or set(cfg.get('method_objectives',{}))-set(methods()):raise ValueError('invalid case fields')
        co_ids=cfg.get('co_ids',[])
        if not isinstance(co_ids,list) or len(co_ids)>20:raise ValueError('bounded CO ID list required')
        summary=prior_summary(prior);reviews=ReviewedClaims(a.reviews,a.review_pin);bindings=CheckBindings(a.bindings,a.binding_pin);ctx=ContextBindings(a.context_bindings,a.context_pin)
        graph,tree=history(assets);out['history_verified']=7;global_audit=[];all_ext=[]
        with pinned(db,PIN):
            sig=signature(db);reg=validate_db(db);out['active_resources_verified']=len(reg)
            if set(reg)!=set(PROBES):raise ValueError('registered resource set changed; no unreviewed adapter')
            for rid in sorted(reg):
                try:x=probe(str(db),rid);write(private/('probe_'+rid+'.json'),x);v={'resource_id':rid,'status':x['status'],'semantic_scope':x['semantics'],'exact_passport_status':x.get('exact_passport_status')}
                except Exception as e:v={'resource_id':rid,'status':'BLOCKED','error_type':type(e).__name__}
                out['resource_probes'].append(v)
            out['standalone_source_operations']={}
            for rid,fn in [('rc29_marker_bridge',lambda d:inspect_marker_bridge(str(db),d['marker_id'],d['dataset'])),('rc29_ppi_endpoint',lambda d:inspect_ppi_endpoint(str(db),d['string_protein'],d['sequence_sha256']))]:
                try:
                    q=probe(str(db),rid);x=fn(q['record']);write(private/('source_operation_'+rid+'.json'),x);out['standalone_source_operations'][rid]={'status':x['status'],'truncated':x.get('truncated',False)}
                except Exception as e:out['standalone_source_operations'][rid]={'status':'BLOCKED','error_type':type(e).__name__}
            try:
                q=probe(str(db),'cropontology_co370');ids=list(dict.fromkeys([q['record']['co_id']]+co_ids));definitions=[lookup_trait(str(db),k) for k in ids];write(private/'trait_definitions.json',definitions);out['trait_definition_lookup']={'attempts':len(ids),'statuses':dict(Counter(x['status'] for x in definitions))}
            except Exception as e:out['trait_definition_lookup']={'status':'BLOCKED','error_type':type(e).__name__}
            try:ex=discover_examples(str(db))
            except Exception as e:ex={};out['source_examples_error_type']=type(e).__name__
            cases=defaults(ex);cases.update(cfg.get('actions',{}))
            for aid in ACTIONS:
                try:
                    x=execute_action(str(db),aid,cases.get(aid,{}));write(private/('action_'+aid+'.json'),x)
                    v={'action_id':aid,'status':x['status'],'judgment':x['judgment'],'conditions':{k:z['state'] for k,z in x['conditions'].items()},'operations':{k:z.get('reason_code') for k,z in x['operations'].items()}}
                except Exception as e:v={'action_id':aid,'status':'FAILED','error_type':type(e).__name__}
                out['actions'].append(v)
            for rid in SEEDS:
                try:
                    x=route_overlay(str(db),graph,rid);o=x['overlay'];p=compare_prior(prior,summary,rid,o);audit_rows=audit(str(db),o);tasks=bounded_task(str(db),o,audit_rows)
                    checks=check_worklist(rid,o,bindings.evaluate(str(db),rid,reviews));mapping=ctx.project(graph,tree,o,PIN)
                    ns={n['id']:n for n in o['nodes']};vs={v['edge_id']:v for v in audit_rows};good={e['target'] for e in o['links'] if vs[e['id']]['bounded_verdict']=='SUPPORTED'};ext=[]
                    for k in sorted(good):
                        n=ns[k]
                        if n['type']=='GeneAnnotationRecord':ext.extend(extend_gene(str(db),n))
                        elif n['type'] in ('DomainAnnotation','PathwayAnnotation'):ext.extend(extend_annotation(str(db),n))
                        elif n['type']=='EvidenceLocator':ext.extend(match_bibliographic_ids(str(db),n['source']['locator']))
                    checks=enrich(rid,checks,o,audit_rows,ext)
                    write(private/('route_'+rid+'.json'),{'fresh_overlay':o,'prior_replay':p,'audit':audit_rows,'bounded_tasks':tasks,'extensions':ext,'checks':checks,'context_mappings':mapping,'full_application_judgment':'UNKNOWN'})
                    v={'route_id':rid,'status':'EXECUTED','fresh_edges':len(o['links']),'fresh_nodes':len(o['nodes']),'prior_replay':{k:w for k,w in p.items() if k!='prior_edges_not_replayed'},'audit_states':dict(Counter(z['bounded_verdict'] for z in audit_rows)),'audit_levels':dict(Counter(z['level'] for z in audit_rows)),'audit_reasons':dict(Counter(z['reason'] for z in audit_rows)),'bounded_task_states':dict(Counter(z['bounded_task_status'] for z in tasks)),'check_count':len(checks),'limited_check_findings':sum('limited_finding' in c for c in checks),'reviewed_proposition_states':dict(Counter(z['status'] for c in checks for z in c['reviewed_propositions'])),'reviewed_context_links':len(mapping['links']),'extensions':summarize_extensions(ext),'full_application_judgment':'UNKNOWN'}
                    global_audit.extend(audit_rows);all_ext.extend(ext)
                except Exception as e:v={'route_id':rid,'status':'FAILED','error_type':type(e).__name__}
                out['routes'].append(v);print(rid,v['status'],flush=True)
            groups={}
            for v in global_audit:groups.setdefault(v['dedup_key'],[]).append({'route_id':v['route_id'],'edge_id':v['edge_id'],'bounded_verdict':v['bounded_verdict']})
            write(private/'deduplicated_edge_occurrences.json',groups);out['audit_occurrences']=len(global_audit);out['exact_edge_groups']=len(groups);out['historical_edge_coverage']=sum(x.get('prior_replay',{}).get('historical_edge_coverage',0) for x in out['routes']);out['historical_edges_unchanged']=sum(x.get('prior_replay',{}).get('unchanged_edges',0) for x in out['routes']);out['historical_edge_exact_replay_complete']=out['historical_edge_coverage']==491 and out['historical_edges_unchanged']==491 and all(x['status']=='EXECUTED' for x in out['routes']);out['extension_summary']=summarize_extensions(all_ext);out['check_count']=sum(x.get('check_count',0) for x in out['routes'])
            if signature(db)!=sig or sha256_file(db)!=PIN:raise ValueError('snapshot changed')
            out['source_unchanged']=True
        history(assets);out['history_unchanged_and_authorized_at_end']=True
        for pid in PROCS:
            x=compile_spec(pid,cfg.get('procedure_contexts',{}).get(pid,{}));write(private/('procedure_'+pid.split(':')[1]+'.json'),x);out['procedures'].append({'procedure_id':pid,'steps':len(x['steps']),'review_status':x['review_status'],'readiness':x['readiness'],'mcp_execution_spec_installed':False})
        for mid in methods():
            x=assess_method(mid,cfg.get('method_objectives',{}).get(mid));write(private/('method_'+mid.replace(':','_')+'.json'),x);out['methods'].append({'method_id':mid,'judgment':x['judgment']})
        x=evaluate_rules(cfg.get('rule_request',{}));write(private/'rules.json',x);out['rules']={'rules_count':x['rules_count'],'baseline_manifest_count':x['baseline_manifest_count'],'scope_states':dict(Counter(z['scope_match'] for z in x['rows']))}
    except Exception as e:out['run_error_type']=type(e).__name__;write(private/'failure.json',{'error_type':type(e).__name__,'message':str(e)})
    write(share/'batch4_summary.json',out);print('PARTIAL_OR_BLOCKED; private outputs must not be transferred',flush=True);return 2
if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ('db','assets','work'):p.add_argument('--'+k,required=True)
    for k in ('prior-run','cases','reviews','review-pin','bindings','binding-pin','context-bindings','context-pin'):p.add_argument('--'+k)
    p.add_argument('--confirm-local-only',action='store_true');a=p.parse_args()
    if not a.confirm_local_only:p.error('explicit local-only confirmation required')
    raise SystemExit(run(a))
