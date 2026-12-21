"""Independent operator-local live execution; no DSH, HTTP, export or model adapter."""
from collections import Counter
from pathlib import Path
from engine.p7b3_linkage import (history, route_overlay, ContextBindings, SEEDS, digest)
from engine.p7b4_adjudication import audit, bounded_task
from engine.p7b4b_reasoning import (verified_view, context_review, annotation_diagnostics,
                                    chains_and_actions, requirement_results)
from engine.p7b4c_local_review import annotation_projection_counts
from scripts.rc29_patch7b import PIN, resolve_db_pin, validate_db
from scripts.rc29_patch7 import pinned
from resource_manager.native_snapshot import signature
from resource_manager.manager import sha256_file


def execute_selected(db, assets, rid):
    """Fresh re-execution, not a load of the 4B summary. Return only to local UI."""
    if rid not in SEEDS:
        raise ValueError('unknown frozen research route')
    db, assets = Path(db).resolve(), Path(assets).resolve()
    g, t = history(assets)
    _pin, _mode = resolve_db_pin(db)
    with pinned(db, _pin):
        sig = signature(db)
        validate_db(db, _pin)
        result = execute_under_seal(str(db), g, t, rid, _pin)
        if signature(db) != sig or sha256_file(db) != _pin:
            raise ValueError('source snapshot changed')
    history(assets)
    return result


def execute_under_seal(db, graph, tree, rid, pin):
    """Internal runner also used by synthetic test fixtures; production caller pins P7."""
    before = (digest(graph), digest(tree))
    execution = route_overlay(db, graph, rid)
    o = execution['overlay']
    av = audit(db, o)
    ns, es, audits = verified_view(o, av)
    tasks = bounded_task(db, o, av)
    chains, calls = chains_and_actions(db, o, av, tasks)
    context = context_review(graph, tree, o, av, ContextBindings(), pin)
    diagnostics = []
    for x in annotation_diagnostics(db, o, av):
        detail = dict(x)
        if x['reasons'] == ['ANNOTATION_ROW_NONUNIQUE']:
            detail['multiplicity'] = annotation_projection_counts(db, ns[es[x['edge_id']]['target']])
        diagnostics.append(detail)
    requirements, _ = requirement_results(o, av, [])
    anchor = next(n for n in graph['nodes'] if n['id'] == o['anchor_id'])
    if before != (digest(graph), digest(tree)):
        raise ValueError('historical graph mutation')
    return {'route_id': rid, 'anchor': anchor, 'question': graph.get('dossiers',{}).get(rid,{}).get('application_question'),
            'overlay': o, 'audits': av, 'position_tasks': tasks, 'chains': chains,
            'passport_actions': calls, 'context': context, 'annotation_diagnostics': diagnostics,
            'requirements': requirements, 'source_snapshot_sha256': pin,
            'discovery_status':execution['bounded_result'],'issues':execution['issues'],
            'discovery_judgments':execution['bounded_judgments'],
            'full_application_judgment': 'UNKNOWN', 'scientific_acceptance': 0,
            'private_only': True, 'external_model_transfer': 'BLOCKED', 'host_mount': False,
            'historical_content_unchanged': True}


def inspect_node(result, node_id):
    ns, es, av = verified_view(result['overlay'], result['audits'])
    if node_id == result['anchor']['id']:
        node = result['anchor']
    else:
        node = ns[node_id]
    return {'node': node,
            'incident_edges': [{'edge': e, 'audit': av[k]} for k,e in es.items()
                               if node_id in (e['source'],e['target'])],
            'candidate_chains': [x for x in result['chains'] if node_id in (x['gene_node'],x['qtl_node']) or any(y['target']==node_id for y in x['source_annotation_children'])],
            'context_review': [x for x in result['context']['pending'] if x['target_id']==node_id],
            'annotation_diagnostics': [x for x in result['annotation_diagnostics'] if es[x['edge_id']]['target']==node_id],
            'scientific_claim_approved': False}


def summary(result):
    """Strict aggregate-only receipt, never serializes nodes/keys/locators/records."""
    ns, es, av = verified_view(result['overlay'],result['audits'])
    return {'route_id':result['route_id'], 'nodes':len(ns), 'edges':len(es),
            'bounded_verdicts':dict(Counter(x['bounded_verdict'] for x in av.values())),
            'position_tasks':dict(Counter(x['position_task_state'] for x in result['chains'])),
            'context_states':dict(Counter(x['status'] for x in result['context']['pending'])),
            'requirements':len(result['requirements']), 'annotation_diagnostics':len(result['annotation_diagnostics']),
            'discovery_status':result['discovery_status'],'issue_counts':dict(Counter(x['reason'] for x in result['issues'])),
            'scientific_acceptance':0,'full_application_judgment':'UNKNOWN','host_mount':False}
