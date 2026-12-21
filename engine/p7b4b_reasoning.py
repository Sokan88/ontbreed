"""Local, bounded evidence reasoning. Never promotes a source assertion to a biological fact.
Only the runner may construct fresh audits. All semantic attestations are external, local,
independently pinned, and revalidated against the licensed original text by ReviewedClaims.
"""
from collections import Counter,defaultdict
from engine.p7b3_linkage import digest,load,SEEDS,read_pinned,execute_action,GRAPH_PIN
from engine.p7b2_science import state,aggregate,registered
from engine.p7b4_adjudication import ANNOT,source_matches
from engine.p7b4_review_contracts import REQUIREMENTS

SCOPE_KEYS={'taxon','population','trait','method','assembly'}

def counts(xs,key):return dict(Counter(x[key] for x in xs))

def check_defs(rid):
    d=load('breeding_runtime/route_dossiers.json')[rid]
    return [(i,digest(c),j,digest(r),r) for i,c in enumerate(d['application_checks']) for j,r in enumerate(REQUIREMENTS[rid][i])]

class RequirementBindings:
    """Explicit review of the *relevance* of one exact proposition to one requirement.
    This is distinct from the source review. No automatic approval or arbitrary facts.
    """
    def __init__(self,path=None,pin=None):
        if (path is None)!=(pin is None):raise ValueError('binding path and independent pin required')
        self.rows=[];self.pin=pin
        if path is None:return
        d=read_pinned(path,pin,2*1024*1024)
        if set(d)!={'schema','bindings'} or d['schema']!='p7b4b-requirement-bindings-v1' or not isinstance(d['bindings'],list) or len(d['bindings'])>500:raise ValueError('binding schema')
        ids=set()
        for b in d['bindings']:
            req={'binding_id','route_id','question_sha256','check_index','check_sha256','requirement_index','requirement_sha256','proposition','scope','reviewer','approval_ref','basis','status'}
            if set(b)!=req or b['status']!='HUMAN_REVIEWED' or any(not isinstance(b[k],str) or not b[k].strip() for k in ('binding_id','reviewer','approval_ref','basis','proposition')):raise ValueError('unattested requirement binding')
            if b['binding_id'] in ids:raise ValueError('duplicate binding id')
            ids.add(b['binding_id']);rid=b['route_id'];scope=b['scope']
            if rid not in SEEDS or type(b['check_index']) is not int or type(b['requirement_index']) is not int:raise ValueError('invalid binding target')
            if (b['check_index'],b['check_sha256'],b['requirement_index'],b['requirement_sha256']) not in [x[:4] for x in check_defs(rid)]:raise ValueError('binding target hash mismatch')
            if b['question_sha256']!=digest(load('breeding_runtime/route_dossiers.json')[rid]['application_question']):raise ValueError('question hash mismatch')
            if not isinstance(scope,dict) or set(scope)!=SCOPE_KEYS or any(not isinstance(v,str) or not v.strip() or v.strip().casefold() in {'unknown','unspecified','*','any','n/a'} for v in scope.values()) or scope['taxon'].split()[0].casefold()!=SEEDS[rid][0].casefold():raise ValueError('explicit primary-route scope required')
            self.rows.append(b)
    def evaluate(self,db,rid,reviews):
        allowed=next(x['source_ids'] for x in load('baseline/research_routes_baseline.json')['routes'] if x['id']==rid)
        groups=defaultdict(list)
        for b in self.rows:
            if b['route_id']==rid:groups[(b['check_index'],b['requirement_index'],digest(b['scope']))].append(b)
        result=[]
        for (i,j,sh),bs in sorted(groups.items()):
            # Do not combine incompatible propositions even in the same scope.
            props={b['proposition'] for b in bs};b=bs[0]
            if len(props)!=1:x=state('UNKNOWN','AMBIGUOUS_PROPOSITION_BINDING')
            else:
                x=reviews.assess(db,rid,b['proposition'],b['scope'],allowed)
            result.append({'check_index':i,'requirement_index':j,'scope':b['scope'],'scope_sha256':sh,'proposition_sha256':digest(b['proposition']) if len(props)==1 else None,'binding_ids':[z['binding_id'] for z in bs],'binding_file_sha256':self.pin,'assessment':x,'review_kind':'OPERATOR_ATTESTED_NOT_INDEPENDENT_EXPERT','authoritative_release':False})
        return result

def verified_view(overlay,audits):
    """Fail closed on incomplete, stale, or wrongly scoped audit batches."""
    if overlay.get('route_id') not in SEEDS or overlay.get('historical_graph_sha256')!=GRAPH_PIN or overlay.get('anchor_id')!='question:'+overlay['route_id']:raise ValueError('historical overlay identity mismatch')
    ns={n['id']:n for n in overlay['nodes']};es={e['id']:e for e in overlay['links']};av={a['edge_id']:a for a in audits}
    if len(ns)!=len(overlay['nodes']) or len(es)!=len(overlay['links']) or len(av)!=len(audits) or set(es)!=set(av):raise ValueError('audit coverage mismatch')
    for k,e in es.items():
        a=av[k]
        if a['edge_sha256']!=digest(e) or a['route_id']!=overlay['route_id'] or a['predicate']!=e['predicate'] or a['bounded_verdict'] not in ('SUPPORTED','UNKNOWN') or a['scientific_claim_approved'] is not False or e['authoritative_release'] is not False or e['scientific_claim_approved'] is not False or e['automatic_inference'] is not False:raise ValueError('audit scope or identity mismatch')
        if e['target'] not in ns or (e['source'] not in ns and e['source']!=overlay['anchor_id']):raise ValueError('dangling link')
    return ns,es,av

def context_review(graph,tree,overlay,audits,bindings,snapshot):
    """Only freshly source-verified targets may be used for contextual mapping.
    A reviewed context edge is not trait equivalence or a claim of function.
    """
    ns,es,av=verified_view(overlay,audits)
    allowed={'QTLSourceRecord','QTLIntervalRecord','GeneAnnotationRecord','Transcript','DomainAnnotation','PathwayAnnotation','PassportSourceRecord','EvidenceLocator'}
    proof=defaultdict(list)
    for k,e in es.items():
        if av[k]['bounded_verdict']=='SUPPORTED':
            for n in (e['source'],e['target']):
                if n in ns and ns[n]['type'] in allowed:proof[n].append({'edge_id':k,'edge_sha256':av[k]['edge_sha256'],'level':av[k]['level']})
    mapped=bindings.project(graph,tree,overlay,snapshot)
    valid=[e for e in mapped['links'] if e['target'] in proof]
    pending=[]
    for k,e in es.items():
        if e['predicate']!='research_context_candidate':continue
        n=ns[e['target']];reviewed=any(z['source']==e['source'] and z['target']==e['target'] and z['graph_kind']=='mechanism' for z in valid)
        pending.append({'edge_id':k,'edge_sha256':av[k]['edge_sha256'],'anchor_id':e['source'],'target_id':n['id'],'target_sha256':digest(n),'source_verification':proof.get(n['id'],[]),'status':'REVIEWED_CONTEXT_ONLY' if reviewed else 'REVIEW_REQUIRED' if n['id'] in proof else 'SOURCE_NOT_INDEPENDENTLY_VERIFIED','scientific_claim_approved':False})
    return {'links':valid,'pending':pending,'rejected_unverified_targets':len(mapped['links'])-len(valid),'invalid_binding_count':len(mapped['issues']),'authoritative_release':False}

def annotation_diagnostics(db,overlay,audits):
    ns,es,av=verified_view(overlay,audits);out=[]
    for k,e in es.items():
        if av[k]['reason']!='ANNOTATION_CHECK_FAILED':continue
        a,b=ns[e['source']],ns[e['target']];reasons=[]
        try:
            if not source_matches(db,a):reasons.append('GENE_SOURCE_REVALIDATION_FAILED')
            if not source_matches(db,b):
                r,t,cols,key=ANNOT[b['type']];fields=cols.split(',');attrs=b['attributes']
                with registered(db,r,t) as (c,_):
                    # Cap at two rows; distinguish absent, nonunique, and changed provenance.
                    rr=c.execute('SELECT 1 FROM '+t+' WHERE '+' AND '.join(f'{f} IS ? COLLATE BINARY' for f in fields)+' LIMIT 2',tuple(attrs[f] for f in fields)).fetchall()
                    if b['type']=='Transcript' and c.execute('SELECT count(*) FROM gddh13_mrna WHERE mrna_id=? COLLATE BINARY AND assembly_id=?',(attrs['mrna_id'],attrs['assembly_id'])).fetchone()[0]!=1:reasons.append('TRANSCRIPT_KEY_NOT_UNIQUE_OR_ABSENT')
                reasons.append('ANNOTATION_ROW_ABSENT' if not rr else 'ANNOTATION_ROW_NONUNIQUE' if len(rr)>1 else 'ANNOTATION_SOURCE_METADATA_OR_HASH_MISMATCH')
            if b['attributes'].get('gene_id')!=a['key'] or b['attributes'].get('assembly_id')!=a['attributes'].get('assembly_id') or any(not a['source'].get(f) or a['source'][f]!=b['source'].get(f) for f in ('taxon','assembly_id')):reasons.append('ANNOTATION_PARENT_OR_SCOPE_MISMATCH')
            if e['evidence']!=b['source']:reasons.append('EDGE_EVIDENCE_MISMATCH')
        except Exception as exc:reasons.append('DIAGNOSTIC_BLOCKED_'+type(exc).__name__)
        out.append({'edge_id':k,'state':'UNKNOWN','reasons':reasons or ['OTHER_VALIDATION_FAILURE'],'repair_applied':False})
    return out

def chains_and_actions(db,overlay,audits,tasks):
    ns,es,av=verified_view(overlay,audits);chains=[];calls=[];taskmap={(t['qtl_node'],t['gene_node']):t for t in tasks}
    if len(taskmap)!=len(tasks):raise ValueError('duplicate positional task')
    for k,e in es.items():
        if e['predicate']!='overlaps_interval' or av[k]['bounded_verdict']!='SUPPORTED':continue
        q,g=ns[e['source']],ns[e['target']];t=taskmap.get((q['id'],g['id']))
        ok=t is not None and t['bounded_task_status']=='SUPPORTED'
        children=[{'edge_id':n,'edge_sha256':av[n]['edge_sha256'],'predicate':z['predicate'],'level':av[n]['level'],'target':z['target']} for n,z in es.items() if z['source']==g['id'] and av[n]['bounded_verdict']=='SUPPORTED' and z['predicate'] in ('annotation_parent_of_transcript','source_reports_domain_annotation','source_reports_pathway_annotation')]
        chains.append({'qtl_node':q['id'],'gene_node':g['id'],'interval_edge':k,'interval_edge_sha256':av[k]['edge_sha256'],'coordinate_status':av[k]['reason'],'position_task_state':'SUPPORTED' if ok else 'UNKNOWN','action_output_sha256':digest(t['action']) if ok else None,'source_annotation_children':children,'causal_gene':'UNKNOWN','trait_identity':'UNKNOWN','marker_utility':'UNKNOWN','biological_function':'UNKNOWN','route_relevance':'UNKNOWN','authoritative_release':False})
    for k,e in es.items():
        if e['predicate']!='exact_passport_label_candidate' or av[k]['bounded_verdict']!='SUPPORTED':continue
        n=ns[e['target']];params={'resource':n['source']['resource_id'],'key':n['key']}
        for aid in ('investigate_identity','inspect_material_pedigree'):
            x=execute_action(db,aid,params);op=x['operations'].get('passport',{});same=op.get('status')=='OK' and op.get('ref')==n['source'] and op.get('record')==n['attributes']
            calls.append({'edge_id':k,'action_id':aid,'exact_source_record':'SUPPORTED' if same else 'UNKNOWN','action':x,'cross_source_identity':'UNKNOWN'})
    return chains,calls

def requirement_results(overlay,audits,attested):
    ns,es,av=verified_view(overlay,audits);rid=overlay['route_id'];defs=check_defs(rid);out=[]
    locators=[{'edge_id':k,'locator':ns[e['target']]['source']} for k,e in es.items() if e['predicate']=='literal_mention_in' and av[k]['bounded_verdict']=='SUPPORTED']
    for i,ch,j,rh,r in defs:
        results=[x for x in attested if x['check_index']==i and x['requirement_index']==j]
        # Single narrow deterministic match: the requirement is exactly a SOURCE accession record.
        source_facts=[]
        if rid=='chandler' and i==0 and j==0 and r=='PI 660777 exact accession record':
            source_facts=[{'edge_id':k,'edge_sha256':av[k]['edge_sha256'],'source':ns[e['target']]['source'],'state':'SUPPORTED','scope':'EXACT_SOURCE_PASSPORT_LABEL_ONLY'} for k,e in es.items() if e['predicate']=='exact_passport_label_candidate' and av[k]['bounded_verdict']=='SUPPORTED' and ns[e['target']]['attributes'].get('ACCENUMB')=='PI 660777']
        out.append({'check_index':i,'check_sha256':ch,'requirement_index':j,'requirement_sha256':rh,'requirement':r,'bounded_source_findings':source_facts,'scoped_attestations':results,'unassigned_literal_candidates':locators,'unscoped_scientific_state':'UNKNOWN','full_check_completed':False})
    scoped=[]
    for i in range(len(REQUIREMENTS[rid])):
        subset=[x for x in out if x['check_index']==i];scopes={v['scope_sha256']:v['scope'] for x in subset for v in x['scoped_attestations']}
        for sh,scope in sorted(scopes.items()):
            states=[]
            for x in subset:
                a=[v['assessment'] for v in x['scoped_attestations'] if v['scope_sha256']==sh];states.append(a[0] if len(a)==1 else state('UNKNOWN','NO_UNIQUE_REVIEW_FOR_REQUIREMENT_SCOPE'))
            scoped.append({'check_index':i,'scope':scope,'scope_sha256':sh,'requirement_states':[a['state'] for a in states],'attested_requirement_conjunction':aggregate(states),'full_check_completed':False,'reason':'PROPOSED_REQUIREMENTS_NOT_SUFFICIENT_PROOF_OF_FROZEN_CHECK'})
    return out,scoped

def procedure_frontier(spec):
    """An executable review scheduler, not an execution engine for wet-lab steps."""
    out=[];by={x['step_id']:x for x in spec['steps']}
    if len(by)!=len(spec['steps']):raise ValueError('duplicate step')
    for s in spec['steps']:
        all_deps=s['depends_on'] or [];any_deps=s['depends_on_any'] or []
        if not set(all_deps+any_deps)<=set(by):raise ValueError('unknown dependency')
        b=s['branch_status']; blockers=[]
        if b=='SELECTED':
            if spec['missing_context']:blockers.append('MISSING_REQUEST_CONTEXT')
            if spec['preconditions']:blockers.append('PRECONDITIONS_UNVERIFIED')
            if all_deps or any_deps:blockers.append('DEPENDENCY_CHECKPOINTS_NOT_EXECUTED')
            if s['required_roles']:blockers.append('ROLE_BINDINGS_UNVERIFIED')
            blockers.append('EMPIRICAL_CHECKPOINT_UNVERIFIED')
        out.append({'step_id':s['step_id'],'step_sha256':s['step_sha256'],'status':'REVIEW_FRONTIER' if b=='SELECTED' and not all_deps and not any_deps else 'WAITING_ON_DEPENDENCIES' if b=='SELECTED' else b,'blockers':blockers,'depends_on':all_deps,'depends_on_any':any_deps,'checkpoint_sha256':s['checkpoint']['text_sha256'],'execution_status':'NOT_EXECUTED','scientifically_authorized':False})
    return out
