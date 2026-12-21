"""Local-only review queue; never a host payload or a science approval."""
import json,hashlib
from pathlib import Path
from collections import Counter
from engine.p7b3_linkage import SEEDS,ContextBindings,digest,history,route_overlay
from engine.p7b4b_reasoning import verified_view,context_review,annotation_diagnostics,check_defs,counts
from engine.p7b4_adjudication import audit,ANNOT
from engine.p7b2_science import registered
from engine.p7b4c_workbench import SUMMARY_PIN,load_projection
from scripts.rc29_patch7b import PIN,validate_db
from scripts.rc29_patch7 import pinned
from resource_manager.native_snapshot import signature
from resource_manager.manager import sha256_file

def local_payload(path):
    p=Path(path)
    if p.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()) or not p.is_file() or p.stat().st_size>32*1024*1024:raise ValueError('invalid local route payload')
    raw=p.read_bytes()
    if len(raw)>32*1024*1024:raise ValueError('local payload too large')
    return json.loads(raw),hashlib.sha256(raw).hexdigest()

def annotation_projection_counts(db,node):
    """Distinguish repeated selected-field tuples from conflicting projected variants.
    Does not assert full source-row identity, physical duplicates or fix an annotation.
    """
    kind=node['type'];r,t,cols,key=ANNOT[kind];fields=cols.split(',');a=node['attributes']
    if node['source']['resource_id']!=r or set(a)!=set(fields):raise ValueError('unexpected annotation projection')
    exact=' AND '.join(f'{k} IS ? COLLATE BINARY' for k in fields)
    scope_fields=list(dict.fromkeys(('gene_id','assembly_id',key)))
    scope=' AND '.join(f'{k} IS ? COLLATE BINARY' for k in scope_fields)
    with registered(db,r,t) as (c,_):
        n=c.execute(f'SELECT count(*) FROM {t} WHERE {exact}',tuple(a[k] for k in fields)).fetchone()[0]
        m=c.execute(f'SELECT count(*) FROM {t} WHERE {scope}',tuple(a[k] for k in scope_fields)).fetchone()[0]
        groups=','.join(f'{k} COLLATE BINARY' for k in fields)
        v=c.execute(f'SELECT count(*) FROM (SELECT {cols} FROM {t} WHERE {scope} GROUP BY {groups})',tuple(a[k] for k in scope_fields)).fetchone()[0]
    if n<2 or m<n or v<1 or v>m:raise ValueError('nonunique diagnostic no longer reproducible')
    return {'exact_projection_occurrences':n,'same_key_gene_assembly_occurrences':m,'distinct_projected_variants':v,'projection_fields':fields,'classification':'DISTINCT_PROJECTED_VARIANTS_PRESENT' if v>1 else 'REPEATED_SELECTED_FIELD_TUPLE_ONLY','not_whole_row_identity':True,'repair_applied':False,'state':'UNKNOWN'}

def validate_prior_payload(rid,payload,row):
    if payload['route_id']!=rid or payload['full_application_judgment']!='UNKNOWN':raise ValueError('private route scope mismatch')
    o=payload['fresh_overlay'];old=payload['fresh_audit'];ns,es,av=verified_view(o,old)
    if o['route_id']!=rid or o['local_only'] is not True or o['external_model_transfer']!='BLOCKED' or o['authoritative_release'] is not False:raise ValueError('overlay policy mismatch')
    if Counter(x['bounded_verdict'] for x in old)!=Counter({k:row[k.lower()] for k in ('SUPPORTED','UNKNOWN') if row[k.lower()]}):raise ValueError('private audit count differs from accepted aggregate')
    req=payload['requirements'];actual={(x['check_index'],x['check_sha256'],x['requirement_index'],x['requirement_sha256'],x['requirement']) for x in req}
    if actual!=set(check_defs(rid)) or len(req)!=row['requirements'] or any(x['full_check_completed'] is not False or x['scoped_attestations'] or x['unscoped_scientific_state']!='UNKNOWN' for x in req):raise ValueError('requirement snapshot mismatch')
    if payload['scoped_check_assessments'] or payload['context_review']['links']:raise ValueError('unexpected prior approvals')
    return o,old,ns,es,av

def local_queue_for_route(db,graph,tree,rid,payload,row):
    o,old,ns,es,av=validate_prior_payload(rid,payload,row)
    fresh=audit(str(db),o);verified_view(o,fresh)
    if {x['edge_id']:x for x in fresh}!={x['edge_id']:x for x in old}:raise ValueError('fresh deterministic audit differs from stored run')
    current=context_review(graph,tree,o,fresh,ContextBindings(),PIN)
    if current!=payload['context_review'] or len(current['pending'])!=row['context_review_required'] or current['links']:raise ValueError('context replay mismatch')
    jobs=[]
    anchors={n['id']:n for n in graph['nodes']}
    for x in current['pending']:
        if x['status']!='REVIEW_REQUIRED' or x['scientific_claim_approved'] is not False or not x['source_verification']:raise ValueError('unexpected context evidence status')
        node=ns[x['target_id']];asserted=x['target_sha256']==digest(node) and x['edge_sha256']==av[x['edge_id']]['edge_sha256']
        if not asserted:raise ValueError('context identity mismatch')
        jobs.append({'route_id':rid,'edge_id':x['edge_id'],'edge_sha256':x['edge_sha256'],'anchor_id':x['anchor_id'],'target_id':node['id'],'target_sha256':x['target_sha256'],'object_type':node['type'],'resource_id':node['source'].get('resource_id','literature_fulltext' if node['type']=='EvidenceLocator' else None),'anchor_sha256':digest(anchors[x['anchor_id']]),'snapshot_sha256':PIN,'proof_edges':x['source_verification'],'question_sha256':digest(graph['dossiers'][rid]['application_question']),'status':'REVIEW_REQUIRED','scientific_claim_approved':False,'review_question':'Does this exact source object belong in the specified research context, without asserting identity, causality, or function?'})
    diag=annotation_diagnostics(str(db),o,fresh)
    if diag!=payload['annotation_diagnostics'] or len(diag)!=row['nonunique_annotations']:raise ValueError('annotation diagnostic replay mismatch')
    failed=[]
    for x in diag:
        if x['reasons']!=['ANNOTATION_ROW_NONUNIQUE']:raise ValueError('unexpected annotation reason')
        edge=es[x['edge_id']];node=ns[edge['target']]
        failed.append({'route_id':rid,'edge_id':edge['id'],'edge_sha256':av[edge['id']]['edge_sha256'],'target_id':node['id'],'target_sha256':digest(node),'object_type':node['type'],'resource_id':node['source']['resource_id'],**annotation_projection_counts(str(db),node)})
    # Preserve actual chain identifiers locally, verify against audited links. No invented biology.
    chain_index=[]
    taskmap={(x['qtl_node'],x['gene_node']):x for x in payload['positional_actions']}
    if len(taskmap)!=len(payload['positional_actions']):raise ValueError('duplicate position task')
    seen=set()
    for x in payload['bounded_chains']:
        edge=es[x['interval_edge']];a=av[edge['id']]
        if edge['predicate']!='overlaps_interval' or edge['source']!=x['qtl_node'] or edge['target']!=x['gene_node'] or a['bounded_verdict']!='SUPPORTED' or x['interval_edge_sha256']!=a['edge_sha256'] or x['position_task_state']!='SUPPORTED' or x['authoritative_release'] is not False or any(x[k]!='UNKNOWN' for k in ('causal_gene','trait_identity','marker_utility','biological_function','route_relevance')):raise ValueError('chain proof mismatch')
        if edge['id'] in seen:raise ValueError('duplicate chain edge')
        seen.add(edge['id']);task=taskmap.get((x['qtl_node'],x['gene_node']))
        if not task or task['bounded_task_status']!='SUPPORTED' or x['action_output_sha256']!=digest(task['action']):raise ValueError('prior position task trace mismatch')
        kids=[]
        for child in x['source_annotation_children']:
            e=es[child['edge_id']];z=av[e['id']]
            if e['source']!=x['gene_node'] or child['target']!=e['target'] or child['predicate']!=e['predicate'] or child['edge_sha256']!=z['edge_sha256'] or z['bounded_verdict']!='SUPPORTED':raise ValueError('annotation child proof mismatch')
            kids.append({'edge_id':e['id'],'predicate':e['predicate'],'target_id':e['target'],'target_type':ns[e['target']]['type']})
        expected={k for k,e in es.items() if e['source']==x['gene_node'] and e['predicate'] in ('annotation_parent_of_transcript','source_reports_domain_annotation','source_reports_pathway_annotation') and av[k]['bounded_verdict']=='SUPPORTED'}
        if len(kids)!=len(expected) or {k['edge_id'] for k in kids}!=expected:raise ValueError('chain annotation coverage mismatch')
        chain_index.append({'route_id':rid,'qtl_node':x['qtl_node'],'gene_node':x['gene_node'],'interval_edge':edge['id'],'children':kids,'position_task_state':'REPORTED_SUPPORTED_IN_PINNED_RUN','action_not_reexecuted_here':True,'causal_gene':'UNKNOWN'})
    if seen!={k for k,e in es.items() if e['predicate']=='overlaps_interval' and av[k]['bounded_verdict']=='SUPPORTED'}:raise ValueError('missing interval edge')
    if len(chain_index)!=row['position_supported'] or sum(len(x['children']) for x in chain_index)!=row['annotation_children_occurrences']:raise ValueError('chain coverage mismatch')
    return {'route_id':rid,'context_jobs':jobs,'annotation_jobs':failed,'chain_index':chain_index,'requirement_index':[{'check_index':x['check_index'],'check_sha256':x['check_sha256'],'requirement_index':x['requirement_index'],'requirement_sha256':x['requirement_sha256'],'state':'UNKNOWN','bounded_source_findings_count':len(x['bounded_source_findings'])} for x in payload['requirements']]}

def build_queue(db,assets,run):
    run=Path(run).resolve();private=run/'private'
    if private.resolve().parent!=run or private.is_symlink() or (hasattr(private,'is_junction') and private.is_junction()):raise ValueError('private source root invalid')
    projection=load_projection(run/'shareable'/'batch4b_summary.json',Path(assets)/'breeding_graph.json');graph,tree=history(assets)
    routes=[]
    with pinned(Path(db),PIN):
        sig=signature(Path(db));validate_db(Path(db))
        for row in projection['routes']:
            rid=row['id'];payload,sha=local_payload(private/('route_'+rid+'.json'))
            replay=route_overlay(str(db),graph,rid)['overlay']
            if digest(replay)!=digest(payload['fresh_overlay']):raise ValueError('private overlay differs from new source replay')
            result=local_queue_for_route(db,graph,tree,rid,payload,row);result['private_route_sha256']=sha;routes.append(result)
        if signature(Path(db))!=sig or sha256_file(Path(db))!=PIN:raise ValueError('database changed')
    history(assets)
    totals={'context_jobs':sum(len(r['context_jobs']) for r in routes),'annotation_jobs':sum(len(r['annotation_jobs']) for r in routes),'chain_index':sum(len(r['chain_index']) for r in routes),'requirement_index':sum(len(r['requirement_index']) for r in routes)}
    if totals!={'context_jobs':210,'annotation_jobs':8,'chain_index':11,'requirement_index':133}:raise ValueError('review queue totals mismatch')
    return {'schema':'p7b4c-local-review-index-v1','summary_sha256':SUMMARY_PIN,'database_sha256':PIN,'route_records':routes,'totals':totals,'fresh_deterministic_audit':True,'private_only':True,'external_model_transfer':'BLOCKED','authoritative_release':False,'scientific_acceptance':0}
