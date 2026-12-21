"""Local-only scientific overlay: preserved historical graph + registered evidence.
No write to the fact graph, no host endpoint, no model calls. Source records are
not biological identities. All joins use exact keys and registered provenance.
"""
from pathlib import Path
from collections import Counter
import hashlib,json,re
from engine.p7b_research import ROOT,SEEDS,load,digest,route as discover
from engine.p7b2_science import (registered,token,state,aggregate,marker_in_dataset,
    ReviewedClaims,execute as execute_b2,methods,assess_method,evaluate_rules)
from engine.action_registry import ACTIONS,execute_local_native
from resource_manager.native_snapshot import check,check_end
from resource_manager.p7_evidence import gate

GRAPH_PIN='1d6689da3947e10ee474b34e6ba8eb184c6a5acfb6d9118a572ebe4a5edd9d14'
TREE_PIN='a3db1bd4cdc1082ad259d1c254f6c74bbcfcc561743542ea44e2efb5e9986695'
PASSAGES_PIN='61afe67cd85b3502f7e1a777a99b2c39448a7b22c16f8558403580b7649f8ccd'
PROCS={'proc:hybridization':'proc__hybridization.yaml','proc:hybridization-backcross':'proc__hybridization-backcross.yaml','proc:seedling-selection':'proc__seedling-selection.yaml'}

def read_pinned(path,pin,max_bytes=32*1024*1024):
    p=Path(path)
    if p.stat().st_size>max_bytes:raise ValueError('asset too large')
    raw=p.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('asset identity mismatch')
    return json.loads(raw)

def history(asset_dir):
    """Verify byte preservation without exporting or modifying historical assets."""
    p=Path(asset_dir).resolve()
    if p==ROOT or ROOT in p.parents or p in ROOT.parents:raise ValueError('historical assets must stay outside plugin')
    f=p/'display_authorization.local.json'
    if f.is_symlink() or f.stat().st_size>16384:raise ValueError('local display authorization unavailable')
    a=json.loads(f.read_text(encoding='utf-8-sig'))
    if a.get('schema')!='ontbreed.p7r.local-display/1' or a.get('local_display_only') is not True or a.get('external_model_transfer') is not False or a.get('redistribution') is not False or any(not isinstance(a.get(k),str) or not a[k].strip() for k in ('approved_by','approval_ref')):raise ValueError('local display authorization invalid')
    for k,h in [('tree',TREE_PIN),('graph',GRAPH_PIN)]:
        z=a.get('assets',{}).get(k,{})
        if z.get('sha256')!=h or z.get('local_display') is not True or not isinstance(z.get('basis'),str) or not z['basis'].strip():raise ValueError('local display authorization missing for graph')
    pins={'graph.json':TREE_PIN,'breeding_graph.json':GRAPH_PIN,'passages.json':PASSAGES_PIN,'library.json':'c126ff6e308b4523fb86f278fc09421b32d2e997dca0efd3cb923c5b0e34c92d','research_tables.json':'2957779deed7cd7a4c369040fc599bab6572a4e055ac837e1024de1297d35d4e','observations.json':'768c0258f1468345f304451b99b887c8b85fcb970b282f7da27ae04f09416f9a','route_dossiers.json':'4e5b05b014b494c319187cca52d91ff4d81fdb94aa92fa2c9700aa84fff1882d'}
    for name,h in pins.items():
        f=p/name
        if f.is_symlink() or not f.is_file() or f.stat().st_size>32*1024*1024 or hashlib.sha256(f.read_bytes()).hexdigest()!=h:raise ValueError('historical asset mismatch')
    g=read_pinned(p/'breeding_graph.json',GRAPH_PIN)
    t=read_pinned(p/'graph.json',TREE_PIN)
    a=p/'passages.json'
    if a.stat().st_size!=13470463 or hashlib.sha256(a.read_bytes()).hexdigest()!=PASSAGES_PIN:raise ValueError('passage asset identity mismatch')
    if [len(g[k]) for k in ('nodes','links','routes','dossiers','research_tables')]!=[280,378,19,19,25] or [len(t[k]) for k in ('nodes','links')]!=[733,1522]:raise ValueError('historical counts mismatch')
    if set(r['id'] for r in g['routes'])!=set(SEEDS):raise ValueError('route set mismatch')
    for graph in (g,t):
        for k in ('nodes','links'):
            ids=[v['id'] for v in graph[k]]
            if len(set(ids))!=len(ids):raise ValueError('duplicate historical IDs')
        ns={v['id'] for v in graph['nodes']}
        if any(e['source'] not in ns or e['target'] not in ns for e in graph['links']):raise ValueError('dangling historical edge')
    return g,t

class Overlay:
    def __init__(self,graph,rid):
        self.rid=rid;self.route=next(r for r in graph['routes'] if r['id']==rid)
        self.base={n['id'] for n in graph['nodes']};self.anchor='question:'+rid
        if self.anchor not in self.base or self.anchor not in self.route['nodes']:raise ValueError('missing frozen question anchor')
        self.nodes={};self.links={}
    def node(self,kind,key,ref,attributes=None):
        # Versioned source-scoped identity, not sameAs.
        id='p7b3:'+digest([kind,key,ref]);n={'id':id,'type':kind,'key':key,'source':ref,'attributes':attributes or {},'scientific_claim_approved':False,'local_only':True}
        if id in self.base or (id in self.nodes and self.nodes[id]!=n):raise ValueError('identity collision')
        self.nodes[id]=n;return id
    def edge(self,a,b,predicate,ref,meaning):
        allowed={'research_context_candidate','literal_mention_in','source_reports_trait_label','overlaps_interval','annotation_parent_of_transcript','source_reports_domain_annotation','source_reports_pathway_annotation','exact_passport_label_candidate','recorded_marker_in_dataset'}
        if predicate not in allowed or a not in self.base|self.nodes.keys() or b not in self.nodes:raise ValueError('illegal overlay edge')
        id='p7b3edge:'+digest([a,b,predicate,ref]);self.links[id]={'id':id,'source':a,'target':b,'predicate':predicate,'evidence':ref,'interpretation':meaning,'automatic_inference':False,'authoritative_release':False,'scientific_claim_approved':False,'local_only':True}
    def context(self,n,ref):self.edge(self.anchor,n,'research_context_candidate',ref,'Discovery for this question only; not trait equivalence, identity or entailment')
    def output(self):return {'schema':'p7b3-local-overlay-v1','route_id':self.rid,'historical_graph_sha256':GRAPH_PIN,'anchor_id':self.anchor,'nodes':list(self.nodes.values()),'links':list(self.links.values()),'local_only':True,'external_model_transfer':'BLOCKED','authoritative_release':False}

def rows(db,rid,table,sql,params,expected=None,limit=50):
    """Static SQL only, supplied internally. Verify active resource identity and row scope."""
    with registered(db,rid,table) as (c,src):
        meta=c.execute('SELECT assembly_id,taxon,coordinate_system FROM rm_resource WHERE resource_id=? AND version=?',(rid,src['version'])).fetchone()
        if not meta:raise ValueError('registry metadata missing')
        src={**src,**dict(zip(('assembly_id','taxon','coordinate_system'),meta))}
        if expected and any(src[k]!=v for k,v in expected.items()):raise ValueError('registered assembly/taxon mismatch')
        cur=c.execute(sql,params);fields=[x[0] for x in cur.description];rr=cur.fetchmany(limit+1)
        if len(rr)>limit:raise ValueError('bounded query unexpectedly exceeds limit')
        return [(dict(zip(fields,r)),{**src,'row_sha256':digest(dict(zip(fields,r)))}) for r in rr]

def gene_details(db,gene,assembly,taxon):
    token(gene);token(assembly);token(taxon);expected={'assembly_id':assembly,'taxon':taxon}
    rs=rows(db,'gddh13_annotation','gddh13_gene','SELECT gene_id,name,chr,start,end,strand,assembly_id FROM gddh13_gene WHERE gene_id=? COLLATE BINARY AND assembly_id=? LIMIT 2',(gene,assembly),expected,2)
    if len(rs)!=1:return {'status':'DATA_GAP' if not rs else 'AMBIGUOUS','reason':'GENE_KEY_NOT_UNIQUE_OR_ABSENT','children':[]}
    root,ref=rs[0];out={'status':'OK','gene':root,'ref':ref,'children':[],'gaps':[]}
    specs=[('gddh13_annotation','gddh13_mrna','SELECT mrna_id,gene_id,source_version,assembly_id FROM gddh13_mrna WHERE gene_id=? COLLATE BINARY AND assembly_id=? ORDER BY mrna_id LIMIT 21','Transcript','mrna_id','annotation_parent_of_transcript'),('gddh13_interpro','gene_domain','SELECT gene_id,ipr,name,signature,method,source_version,assembly_id FROM gene_domain WHERE gene_id=? COLLATE BINARY AND assembly_id=? ORDER BY ipr,signature,method LIMIT 21','DomainAnnotation','ipr','source_reports_domain_annotation'),('gddh13_kegg','gene_kegg','SELECT gene_id,ko,pathway_id,ko_name,source_version,assembly_id FROM gene_kegg WHERE gene_id=? COLLATE BINARY AND assembly_id=? ORDER BY ko,pathway_id LIMIT 21','PathwayAnnotation','pathway_id','source_reports_pathway_annotation')]
    for rid,table,sql,kind,key,pred in specs:
        try:
            rr=rows(db,rid,table,sql,(gene,assembly),expected,21)
            if not rr:out['gaps'].append({'table':table,'reason':'NO_REGISTERED_RECORD_RETURNED'})
            if len(rr)>20:out['gaps'].append({'table':table,'reason':'TRUNCATED_TO_20'})
            if kind=='Transcript':
                if len({r['mrna_id'] for r,_ in rr})!=len(rr):raise ValueError('duplicate transcript key')
                with registered(db,rid,table) as (c,_):
                    for r,_ in rr[:20]:
                        if c.execute('SELECT count(*) FROM gddh13_mrna WHERE mrna_id=? COLLATE BINARY AND assembly_id=?',(r['mrna_id'],assembly)).fetchone()[0]!=1:raise ValueError('transcript identity not unique')
            for r,s in rr[:20]:
                if not r.get(key) or r['gene_id']!=gene or r['assembly_id']!=assembly:raise ValueError('row join mismatch')
                out['children'].append({'kind':kind,'key':r[key],'predicate':pred,'row':r,'ref':s})
        except Exception as e:out['gaps'].append({'table':table,'reason':'REGISTERED_JOIN_BLOCKED','error_type':type(e).__name__})
    return out

def marker_quality(db,dataset,marker_id):
    """Count exact source rows/duplicates and blank calls; never infer allele frequency or effect."""
    m=marker_in_dataset(db,dataset,marker_id)
    if m['status']!='OK':return m
    with registered(db,'gdr_publication_genotype_bundle','genotype_call') as (c,src):
        total,unique,blank_sample,blank_call=c.execute('SELECT count(*),count(DISTINCT sample COLLATE BINARY),coalesce(sum(sample IS NULL OR trim(sample)=\'\'),0),coalesce(sum(genotype IS NULL OR trim(genotype)=\'\'),0) FROM genotype_call WHERE dataset=? COLLATE BINARY AND marker_id=?',(dataset,marker_id)).fetchone()
        dup=c.execute('SELECT count(*) FROM (SELECT sample FROM genotype_call WHERE dataset=? COLLATE BINARY AND marker_id=? AND sample IS NOT NULL AND trim(sample)<>\'\' GROUP BY sample COLLATE BINARY HAVING count(*)>1)',(dataset,marker_id)).fetchone()[0]
    return {'status':'OK' if total else 'DATA_GAP','reason_code':'SOURCE_RECORD_QUALITY_ONLY','counts':{'rows':total,'distinct_nonnull_sample_labels':unique,'blank_sample_rows':blank_sample,'blank_genotype_rows':blank_call,'duplicate_nonblank_sample_keys':dup},'ref':src,'marker_ref':m['ref'],'marker_utility':'UNKNOWN','selection_effect':'UNKNOWN','scientific_claim_approved':False,'local_only':True}

def route_overlay(db,graph,rid):
    """Materialize contextual edges plus actual QTL→gene→annotation joins.
    Discovery is always performed by the service (not caller-supplied)."""
    x=discover(db,rid);o=Overlay(graph,rid);issues=[];n_gene=0
    cat=x['catalogue']
    for row in cat.get('rows',[]):
        ref={'resource_id':'gdr_qtl_catalog','version':cat['source_version'],'source_sha256':cat['source_sha256'],'row_sha256':digest(row)}
        n=o.node('QTLSourceRecord',row['source_row'],ref,row);o.context(n,ref)
        label=o.node('SourceTraitLabel',[row['source_row'],row['trait']],ref);o.edge(n,label,'source_reports_trait_label',ref,'Literal source trait label; no ontology equivalence')
    for rel in x['relations']:
        if rel['predicate']!='literal_mention_in':continue
        ref={k:rel[k] for k in ('source_version','source_sha256','paragraph_sha256')};ref['locator']=rel['object_id']
        n=o.node('EvidenceLocator',rel['object_id'],ref);o.context(n,ref)
        # Keep literal query distinct from scientific concepts.
        q=o.node('QueryLiteral',rel['subject_id'],{'route_id':rid});o.edge(q,n,'literal_mention_in',ref,'Literal retrieval only; not semantic support')
    # Existing route selection scopes apple interval discovery to Malus.
    for a in x['actions']:
        r=(a.get('native') or {}).get('result',{})
        if r.get('status')!='OK' or not r.get('integrity_verified') or not r.get('assembly_match') or not r.get('positional_candidate_not_causal'):continue
        q=r['qtl'];ass=r['assembly_id'];tax=r['taxon'];coord=r['coordinate_system']
        try:
            qr=rows(db,'gdr_qtl_apple','apple_qtl','SELECT qtl_id,assembly_id,chr,start,end,trait FROM apple_qtl WHERE qtl_id=? COLLATE BINARY LIMIT 2',(q['qtl_id'],),{'assembly_id':ass,'taxon':tax,'coordinate_system':coord},2)
            if len(qr)!=1 or any(qr[0][0][k]!=q[k] for k in qr[0][0]):raise ValueError('QTL identity mismatch')
            qrow,qref=qr[0];qn=o.node('QTLIntervalRecord',q['qtl_id'],qref,qrow);o.context(qn,qref)
            for g in r['genes'][:5]:
                details=gene_details(db,g['gene_id'],ass,tax)
                if details['status']!='OK':issues.append({'reason':'GENE_UNRESOLVED'});continue
                gene=details['gene'];ref=details['ref']
                if gene['chr']!=qrow['chr'] or max(gene['start'],qrow['start'])>min(gene['end'],qrow['end']):raise ValueError('overlap recheck failed')
                gn=o.node('GeneAnnotationRecord',gene['gene_id'],ref,gene)
                o.edge(qn,gn,'overlaps_interval',{'qtl':qref,'gene':ref,'coordinate_system':coord},'Computed positional overlap only; not causal or validated selection marker');n_gene+=1
                for child in details['children']:
                    cn=o.node(child['kind'],child['key'],child['ref'],child['row']);o.edge(gn,cn,child['predicate'],child['ref'],'Exact registered annotation relationship; no functional or causal validation')
                issues.extend(details['gaps'])
            if r.get('count_total',0)>5:issues.append({'reason':'ANNOTATION_EXPANSION_LIMIT_5_PER_QTL'})
        except Exception as e:issues.append({'reason':'POSITION_CHAIN_BLOCKED','error_type':type(e).__name__})
    # Passport exact accession discovery only (do not join to GDR identity).
    if rid in ('chandler','peachdata'):
        from engine.p7b2_science import accession_discovery,passport
        label,res=('PI 660777','genesys_fragaria') if rid=='chandler' else ('PI 673774','genesys_prunus')
        try:
            p=accession_discovery(db,res,label)
            for key in p.get('candidate_keys',[]):
                z=passport(db,res,key)
                if z['status']!='OK':continue
                n=o.node('PassportSourceRecord',key,z['ref'],z['record']);o.edge(o.anchor,n,'exact_passport_label_candidate',z['ref'],'Exact accession label only; no cross-source identity')
        except Exception as e:issues.append({'reason':'PASSPORT_DISCOVERY_BLOCKED','error_type':type(e).__name__})
    return {'overlay':o.output(),'issues':issues,'position_chain_count':n_gene,'catalogue_matches':cat.get('total',0),'bounded_result':x['bounded_result'],
        'bounded_judgments':{'registered_positional_candidate_exists':state('SUPPORTED','EXACT_RECHECKED_INTERVAL_OVERLAP') if n_gene else state('UNKNOWN','NO_VERIFIED_RETURNED_POSITIONAL_CHAIN'),'registered_catalogue_record_found':state('SUPPORTED','SOURCE_LABEL_QUERY_RETURNED_RECORD') if cat.get('rows') else state('UNKNOWN','NO_VERIFIED_RETURNED_LABEL_RECORD')},
        'full_application_judgment':'UNKNOWN','full_scientific_acceptance':False}


class CheckBindings:
    """Operator-reviewed link of one frozen application check to a specific proposition.
    Separate from the reviewed claim itself. Neither record is authored by the runner.
    A verified proposition is not automatically proof that an entire check is complete.
    """
    def __init__(self,path=None,pin=None):
        if (path is None)!=(pin is None):raise ValueError('binding file and independent pin required together')
        self.data=[]
        if path is not None:
            d=read_pinned(path,pin,2*1024*1024)
            if d.get('schema')!='p7b3-check-bindings-v1' or not isinstance(d.get('bindings'),list):raise ValueError('binding schema')
            self.data=d['bindings']
            ids=[b['binding_id'] for b in self.data]
            if len(set(ids))!=len(ids):raise ValueError('duplicate binding id')
    def evaluate(self,db,rid,reviews):
        d=load('breeding_runtime/route_dossiers.json')[rid];r=next(x for x in load('baseline/research_routes_baseline.json')['routes'] if x['id']==rid)
        checks=[]
        for i,text in enumerate(d['application_checks']):
            candidates=[]
            for b in self.data:
                if b.get('route_id')!=rid or b.get('check_index')!=i:continue
                required={'binding_id','route_id','question_sha256','check_index','check_sha256','proposition','scope','reviewer','approval_ref','basis','status'}
                if set(b)!=required or b['status']!='HUMAN_REVIEWED' or any(not isinstance(b[k],str) or not b[k].strip() for k in ('reviewer','approval_ref','basis','binding_id')) or b['question_sha256']!=digest(d['application_question']) or b['check_sha256']!=digest(text):
                    candidates.append({'status':'UNKNOWN','reason':'INVALID_CHECK_BINDING'});continue
                scope=b['scope'];tax=scope.get('taxon') if isinstance(scope,dict) else None
                if not isinstance(tax,str) or tax.split(' ')[0].casefold()!=SEEDS[rid][0].casefold():
                    candidates.append({'status':'UNKNOWN','reason':'ROUTE_SCOPE_MISMATCH'});continue
                try:s=reviews.assess(db,rid,b['proposition'],scope,r['source_ids'])
                except (ValueError,TypeError,KeyError):s=state('UNKNOWN','REVIEW_INPUT_INVALID')
                candidates.append({'binding_id':b['binding_id'],'status':s['state'],'evidence':s['evidence'],'reason':s['reason_code'],'proposition_sha256':digest(b['proposition']),'scope_sha256':digest(scope)})
            checks.append({'check_index':i,'check_sha256':digest(text),'proposition_assessments':candidates,'check_completion':'NOT_ESTABLISHED','reason':'PROPOSITION_ASSESSMENT_IS_NOT_COMPLETE_CHECK' if candidates else 'NO_REVIEWED_BINDING'})
        return checks

def procedure_plan(proc_id,context):
    """Compile the existing published procedure DAG. Request context selects branches,
    not biological facts; no laboratory step is claimed executed or authorized.
    No writes to pack_publish and no automatic promotion of candidate specs.
    """
    import yaml
    if proc_id not in PROCS or not isinstance(context,dict) or any(not isinstance(v,str) or not v.strip() for v in context.values()):raise ValueError('invalid procedure context')
    path=ROOT/'pack_publish/procedures'/PROCS[proc_id];raw=path.read_bytes();p=yaml.safe_load(raw)
    if p['id']!=proc_id:raise ValueError('wrong procedure identity')
    allowed={'crop'}|{k for r in p.get('routes',[]) for k in r.get('when',{})}|{k for s in p['steps'] for k in (s.get('applicability') or {}).get('context',{})}
    if set(context)-allowed:raise ValueError('only branch selection context, not empirical facts')
    def match(req):
        if any(k in context and context[k]!=v for k,v in req.items()):return 'EXCLUDED'
        return 'SELECTED' if all(k in context for k in req) else 'UNRESOLVED'
    branches={r['id']:match(r.get('when',{})) for r in p.get('routes',[])}
    if proc_id=='proc:hybridization' and branches.get('r_clonal_f1')==branches.get('r_sexual_advance')=='SELECTED':raise ValueError('ambiguous propagation route; select one explicit plan')
    ss={s['id']:s for s in p['steps']}
    if len(ss)!=len(p['steps']):raise ValueError('duplicate procedure step')
    deps={k:set(s.get('depends_on') or [])|set(s.get('depends_on_any') or []) for k,s in ss.items()}
    if any(v-set(ss) for v in deps.values()):raise ValueError('unknown dependency')
    order=[];remaining=set(ss)
    while remaining:
        ready=[k for k in ss if k in remaining and not (deps[k]&remaining)]
        if not ready:raise ValueError('procedure cycle')
        order.extend(ready);remaining.difference_update(ready)
    statuses={};out=[]
    for k in order:
        s=ss[k];ap=s.get('applicability') or {}
        if set(ap)-{'route','context'}:raise ValueError('unsupported applicability structure')
        choices=[match(ap['context'])] if 'context' in ap else []
        if 'route' in ap:choices.append(branches[ap['route']])
        v='EXCLUDED' if 'EXCLUDED' in choices else 'UNRESOLVED' if 'UNRESOLVED' in choices else 'SELECTED'
        if v=='SELECTED' and (any(statuses[d]!='SELECTED' for d in s.get('depends_on') or []) or (s.get('depends_on_any') and not any(statuses[d]=='SELECTED' for d in s['depends_on_any']))):v='UNRESOLVED'
        statuses[k]=v;out.append({'step_id':k,'branch_status':v,'step_sha256':digest(s),'checklist':s.get('check'),'evidence_refs':s.get('evidence',[]),'execution_status':'NOT_EXECUTED','scientifically_authorized':False})
    return {'procedure_id':proc_id,'source_sha256':hashlib.sha256(raw).hexdigest(),'context':context,'branch_states':branches,'steps':out,'missing_required_context':[k for k in p.get('requires_context',[]) if k not in context],'preconditions':[{'requirement':x,'state':'UNKNOWN'} for x in p.get('preconditions',[])],'status':'CANDIDATE_PLAN_REQUIRES_REVIEW','scientifically_authorized':False,'mcp_execution_spec_installed':False,'experimental_execution':False}

def execute_action(db,aid,params):
    """Retain all fourteen frozen action contracts; add a real data-quality operation
    to marker utility without upgrading it to selection evidence."""
    x=execute_b2(db,aid,params)
    if aid=='evaluate_marker_utility' and {'dataset','marker_id'}<=params.keys():
        try:x['operations']['marker_quality']=marker_quality(db,params['dataset'],params['marker_id'])
        except Exception as e:x['operations']['marker_quality']={'status':'BLOCKED','reason_code':'QUALITY_OPERATION_FAILED','error_type':type(e).__name__}
        if x['operations']['marker_quality'].get('status')=='BLOCKED':x['operation_status']='BLOCKED'
    return x

class ContextBindings:
    """Independently pinned contextual mappings to the two historical views.
    Resolve the source node again from the just-executed overlay; no arbitrary
    record supplied by caller, no sameAs, no fact or license approval.
    """
    def __init__(self,path=None,pin=None):
        if (path is None)!=(pin is None):raise ValueError('context file and independent pin required together')
        self.pin=pin;self.data=[]
        if path is not None:
            d=read_pinned(path,pin,2*1024*1024)
            if d.get('schema')!='p7b3-context-bindings-v1' or not isinstance(d.get('bindings'),list):raise ValueError('context binding schema')
            self.data=d['bindings'];ids=[r['mapping_id'] for r in self.data]
            if len(ids)>1000 or len(ids)!=len(set(ids)):raise ValueError('duplicate or excessive mapping IDs')
    def project(self,graph,tree,overlay,snapshot_sha256):
        rid=overlay['route_id'];ns={n['id']:n for n in overlay['nodes']};out=[];issues=[]
        bygraph={'mechanism':({n['id']:n for n in graph['nodes']},GRAPH_PIN),'tree':({n['id']:n for n in tree['nodes']},TREE_PIN)}
        members=set(next(r['nodes'] for r in graph['routes'] if r['id']==rid))
        seen=set()
        required={'mapping_id','route_id','graph_kind','graph_sha256','anchor_id','anchor_sha256','target_id','target_sha256','snapshot_sha256','scope','status','approved_by','approval_ref','provenance_ref','basis'}
        for b in self.data:
            if b.get('route_id')!=rid:continue
            try:
                if set(b)!=required or b['status']!='APPROVED' or any(not isinstance(b[k],str) or not b[k].strip() for k in ('mapping_id','approved_by','approval_ref','provenance_ref','basis')):raise ValueError('incomplete mapping approval')
                if b['scope']!={'route_id':rid,'purpose':'research_context_only'} or b['snapshot_sha256']!=snapshot_sha256:raise ValueError('scope or snapshot mismatch')
                anchors,pin=bygraph[b['graph_kind']];a=anchors[b['anchor_id']];n=ns[b['target_id']]
                if b['graph_kind']=='mechanism' and a['id'] not in members:raise ValueError('anchor not in route')
                if pin!=b['graph_sha256'] or digest(a)!=b['anchor_sha256'] or digest(n)!=b['target_sha256']:raise ValueError('anchor or fresh target mismatch')
                # Only actual registered rows (or verified JATS locator) may be mapped;
                # never map a generated QueryLiteral as though it were a scientific object.
                ref=n['source']
                if 'resource_id' not in ref and n['type']!='EvidenceLocator':raise ValueError('non-source target')
                if n['type']=='EvidenceLocator' and not all(ref.get(k) for k in ('source_sha256','paragraph_sha256','locator')):raise ValueError('unverified evidence locator')
                if 'resource_id' in ref and not all(ref.get(k) for k in ('version','source_sha256','row_sha256')):raise ValueError('unverified source row')
                if ref.get('snapshot_sha256',snapshot_sha256)!=snapshot_sha256:raise ValueError('target snapshot mismatch')
                key=(b['graph_kind'],a['id'],n['id'])
                if key in seen:raise ValueError('duplicate mapping')
                seen.add(key)
                out.append({'id':'p7b3context:'+digest([b,self.pin]),'graph_kind':b['graph_kind'],'source':a['id'],'target':n['id'],'predicate':'reviewed_research_context','mapping_id':b['mapping_id'],'mapping_file_sha256':self.pin,'approval_ref':b['approval_ref'],'provenance_ref':b['provenance_ref'],'scope':b['scope'],'target_sha256':digest(n),'scientific_claim_approved':False,'automatic_inference':False,'authoritative_release':False,'local_only':True})
            except (KeyError,TypeError,ValueError):issues.append({'reason':'INVALID_OR_STALE_CONTEXT_BINDING'})
        return {'links':out,'issues':issues,'candidate_targets':[{'target_id':n['id'],'target_sha256':digest(n),'type':n['type'],'source':n['source']} for n in ns.values() if 'resource_id' in n['source'] or n['type']=='EvidenceLocator'],'mapping_status':'OPERATOR_ATTESTED_RESEARCH_CONTEXT_ONLY' if out else 'NO_VERIFIED_CONTEXT_BINDING'}
