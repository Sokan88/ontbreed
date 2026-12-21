"""RC29 P7B2: local, sealed-data operations. No host/model/publication adapter.
Only source assertions, bounded database predicates and separately attested claims.
Never interprets a missing row as absence of a biological property.
"""
from contextlib import contextmanager
from pathlib import Path
import hashlib, json, re, sqlite3
from engine.action_registry import ACTIONS, required_for, execute_local_native
from engine.identity import material_id
from engine.p7b_research import load, digest, SEEDS, route as discover_route
from resource_manager.actions import _open_readonly
from resource_manager.native_snapshot import check, check_end
from resource_manager.p7_evidence import gate, docs, checked_document

STATES=('SUPPORTED','REFUTED','UNKNOWN','CONFLICTED')
GENESYS=('apple','citrus','fragaria','fruit_trees','malus','musa','prunus','pyrus','rubus','vitis')
PASSPORT={'gdr_germplasm':(('Unique Name','Dataset'),('Name','Unique Name','Type','Organism','Accession','Institutional Name','Cultivar','Dataset','Maternal Parent','Paternal Parent','Pedigree','Citation'))}
PASSPORT.update({f'genesys_{s}':(('INSTCODE','ACCENUMB'),('INSTCODE','ACCENUMB','GENUS','SPECIES','ACCENAME','UUID','ANCEST')) for s in GENESYS})
POP='gdr_publication_genotype_bundle'

def state(s='UNKNOWN', reason='NOT_ESTABLISHED', evidence=()):
    if s not in STATES: raise ValueError('invalid state')
    return {'state':s,'reason_code':reason,'evidence':list(evidence)}

def aggregate(conditions):
    ss=[c['state'] for c in conditions]
    if 'CONFLICTED' in ss:return 'CONFLICTED'
    if 'REFUTED' in ss:return 'REFUTED'
    if ss and all(s=='SUPPORTED' for s in ss):return 'SUPPORTED'
    return 'UNKNOWN'

def token(x):
    if not isinstance(x,str) or not x.strip() or len(x)>512 or '\x00' in x:raise ValueError('bounded nonempty identifier required')
    return x

def ident(x):return '"'+x.replace('"','""')+'"'

@contextmanager
def registered(db,rid,table):
    c,err=_open_readonly(db)
    if err:raise ValueError('DB_OPEN_OR_PIN_DENIED')
    try:
        c.execute('BEGIN');proof=check(c)
        if not proof:raise ValueError('SEALED_NATIVE_REQUIRED')
        v,h,_=gate(c,rid,table,proof)
        yield c,{'resource_id':rid,'table':table,'version':v,'source_sha256':h,'snapshot_sha256':proof['db_sha256']}
        check_end(c,proof)
    finally:c.close()

def result(status,reason,**kw):
    return {'status':status,'reason_code':reason,'local_only':True,'scientific_claim_approved':False,**kw}

def passport(db,resource,key):
    """Exact source record, never a cross-resource sameAs assertion."""
    if resource not in PASSPORT:raise ValueError('passport resource not allowed')
    keys,fields=PASSPORT[resource]
    if not isinstance(key,dict) or set(key)!=set(keys):raise ValueError('exact composite source key required')
    vals=tuple(token(key[k]) for k in keys)
    with registered(db,resource,resource) as (c,src):
        where=' AND '.join(ident(k)+'=? COLLATE BINARY' for k in keys)
        rs=c.execute('SELECT '+','.join(map(ident,fields))+' FROM '+ident(resource)+' WHERE '+where+' LIMIT 2',vals).fetchall()
    if not rs:return result('DATA_GAP','SOURCE_KEY_NOT_FOUND',condition=state())
    if len(rs)!=1:return result('AMBIGUOUS','NON_UNIQUE_SOURCE_KEY',condition=state('UNKNOWN','DUPLICATE_SOURCE_KEY'))
    row=dict(zip(fields,rs[0]));ref={**src,'key':key,'row_sha256':digest(row)}
    # GDR types vary. Do not force every GDR row into the Accession type.
    kind='Accession' if resource.startswith('genesys_') else 'PassportSourceRecord'
    mid=material_id(kind,resource,digest(key)); taxon=row.get('Organism') or ' '.join(str(row.get(k) or '') for k in ('GENUS','SPECIES')).strip()
    return result('OK','EXACT_SOURCE_RECORD_RESOLVED',record=row,ref=ref,material={'id':mid,'kind':kind,'source_scope_only':True,'taxon':taxon},condition=state('SUPPORTED','EXACT_SOURCE_RECORD_EXISTS',[ref]),cross_source_identity='UNKNOWN')

def pedigree(db,resource,key):
    p=passport(db,resource,key)
    if p['status']!='OK':return p
    row=p['record']; names={k:row[k] for k in ('Maternal Parent','Paternal Parent','Pedigree','ANCEST') if isinstance(row.get(k),str) and row[k].strip() and row[k].strip().casefold() not in {'unknown','na','n/a','none','null','-','not available','not specified'}}
    if not names:return result('DATA_GAP','NO_RECORDED_PARENT_LABEL',ref=p['ref'],condition=state())
    return result('OK','SOURCE_REPORTED_PEDIGREE_LABELS',ref=p['ref'],labels=names,material=p['material'],condition=state('SUPPORTED','SOURCE_REPORTS_PARENT_OR_ANCESTRY_LABEL',[p['ref']]),parent_identity='UNKNOWN',biological_parentage_validated=False)

def population(db,dataset):
    with registered(db,POP,'genotype_source') as (c,src):
        r=c.execute('SELECT dataset,species,n_samples,n_markers,n_calls,source_version FROM genotype_source WHERE dataset=? COLLATE BINARY',(token(dataset),)).fetchmany(2)
    if len(r)!=1:return result('DATA_GAP' if not r else 'AMBIGUOUS','DATASET_NOT_UNIQUE_OR_ABSENT',condition=state())
    row=dict(zip(('dataset','species','n_samples','n_markers','n_calls','source_version'),r[0]));ref={**src,'row_sha256':digest(row)}
    return result('OK','EXACT_REGISTERED_DATASET',record=row,ref=ref,condition=state('SUPPORTED','REGISTERED_GENOTYPE_DATASET_EXISTS',[ref]),target_population_equivalence='UNKNOWN')

def marker_in_dataset(db,dataset,marker_id):
    p=population(db,dataset)
    if p['status']!='OK':return p
    if type(marker_id) is not int:raise ValueError('integer genotype_marker.marker_id required')
    with registered(db,POP,'genotype_marker') as (c,src):
        r=c.execute('SELECT marker_id,dataset,marker_name,gdr_name,landmark,pos_start,pos_stop,resolved FROM genotype_marker WHERE dataset=? COLLATE BINARY AND marker_id=?',(dataset,marker_id)).fetchmany(2)
    if len(r)!=1:return result('DATA_GAP' if not r else 'AMBIGUOUS','MARKER_NOT_UNIQUE_IN_DATASET',condition=state())
    row=dict(zip(('marker_id','dataset','marker_name','gdr_name','landmark','pos_start','pos_stop','resolved'),r[0]));ref={**src,'row_sha256':digest(row)}
    return result('OK','MARKER_RECORDED_IN_EXACT_DATASET',record=row,ref=ref,condition=state('SUPPORTED','DATASET_MARKER_RECORD_EXISTS',[ref]),marker_utility=state('UNKNOWN','NO_VALIDATED_SELECTION_EFFECT'))

def study_sample(db,dataset,marker_id,sample):
    m=marker_in_dataset(db,dataset,marker_id)
    if m['status']!='OK':return m
    with registered(db,POP,'genotype_call') as (c,src):
        # Limit duplicates without exposing genotype/dosage values.
        rows=c.execute('SELECT sample FROM genotype_call WHERE marker_id=? AND dataset=? COLLATE BINARY AND sample=? COLLATE BINARY LIMIT 2',(marker_id,dataset,token(sample))).fetchall()
    if len(rows)!=1:return result('AMBIGUOUS' if rows else 'DATA_GAP','STUDY_SAMPLE_MARKER_KEY_NOT_UNIQUE_OR_ABSENT',condition=state())
    ref={**src,'dataset':dataset,'marker_id':marker_id,'sample':sample}
    return result('OK','EXACT_GENOTYPE_SAMPLE_MARKER_RECORD',ref=ref,material={'id':material_id('GenotypeSample',POP,digest([dataset,sample])),'kind':'GenotypeSample','dataset_scope_only':True},condition=state('SUPPORTED','WITHIN_DATASET_SAMPLE_RECORD_EXISTS',[ref]),external_identity='UNKNOWN')

def measurement_availability(db):
    # Accepted P7 resource registry contains no registered phenotype resource.
    # Never read a legacy table just because its name exists in SQLite.
    c,err=_open_readonly(db)
    if err:return result('BLOCKED','DB_OPEN_OR_PIN_DENIED')
    try:
        c.execute('BEGIN');proof=check(c)
        if not proof:return result('BLOCKED','SEALED_NATIVE_REQUIRED')
        n=c.execute("SELECT count(*) FROM rm_active WHERE resource_id='phenotype_apple_bundle'").fetchone()[0];check_end(c,proof)
        return result('BLOCKED' if n else 'DATA_GAP','NEW_PHENOTYPE_RECIPE_REQUIRES_ADAPTER_REVIEW' if n else 'PHENOTYPE_RESOURCE_NOT_ACTIVE',condition=state())
    finally:c.close()

def positional(db,kind,record_id,assembly=None):
    if kind not in ('qtl','marker'):raise ValueError('invalid interval kind')
    x=execute_local_native(kind+'_interval_genes',db,token(record_id),limit=25)
    r=x.get('result',{})
    if r.get('status')!='OK' or r.get('integrity_verified') is not True or r.get('assembly_match') is not True or not r.get('assembly_id') or not r.get('taxon') or not r.get('coordinate_system'):
        return result('BLOCKED' if x.get('status')=='BLOCKED' else 'DATA_GAP','POSITIONAL_EVIDENCE_NOT_VERIFIED',condition=state())
    if assembly is not None and assembly!=r['assembly_id']:
        return result('BLOCKED','ASSEMBLY_MISMATCH',condition=state('REFUTED','REQUESTED_ASSEMBLY_MISMATCH'))
    ref={'record_id':record_id,'assembly_id':r['assembly_id'],'taxon':r['taxon'],'coordinate_system':r['coordinate_system'],'result_sha256':digest(r)}
    return result('OK','EXACT_REGISTERED_ASSEMBLY_POSITION_ONLY',native=x,condition=state('SUPPORTED','ASSEMBLY_COMPATIBLE',[ref]),candidate_overlap=state('SUPPORTED','POSITIONAL_OVERLAP_RECORDED',[ref]) if x.get('relations') else state('UNKNOWN','NO_RETURNED_POSITIONAL_CANDIDATE'),causal_gene='UNKNOWN')

# Review is an explicit local trust boundary, not an expert signature verifier.
# Independently pinned operator review file; no review supplied in Action parameters.
class ReviewedClaims:
    def __init__(self,path=None,pin=None):
        self.rows=[]; self.pin=None
        if path is None:
            if pin is not None:raise ValueError('review path required')
            return
        if not isinstance(pin,str) or not re.fullmatch('[0-9a-f]{64}',pin):raise ValueError('independent review SHA256 required')
        p=Path(path)
        if p.stat().st_size>4*1024*1024:raise ValueError('review file too large')
        raw=p.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=pin:raise ValueError('review file hash mismatch')
        d=json.loads(raw)
        if d.get('schema')!='p7b2-local-review-v1' or not isinstance(d.get('reviews'),list):raise ValueError('invalid review file')
        self.rows=d['reviews']; self.pin=pin
        ids=[token(r['review_id']) for r in self.rows]
        if len(ids)!=len(set(ids)):raise ValueError('duplicate review IDs')
    def assess(self,db,route_id,proposition,scope,allowed_sources):
        # Exact proposition AND exact full scope match. No fuzzy inference or cross-scope transfer.
        token(proposition)
        if not isinstance(scope,dict) or set(scope)!={'taxon','population','trait','method','assembly'} or any(not isinstance(v,str) or not v.strip() or v.strip().casefold() in {'unknown','unspecified','*','any','n/a'} for v in scope.values()):
            return state('UNKNOWN','EXPLICIT_SCOPE_REQUIRED')
        relevant=[r for r in self.rows if r.get('route_id')==route_id and r.get('proposition')==proposition and r.get('scope')==scope]
        if not relevant:return state('UNKNOWN','NO_SCOPED_INDEPENDENT_REVIEW')
        valid=[];invalid=0
        for r in relevant:
            try:
                if r.get('review_status')!='HUMAN_REVIEWED' or r.get('decision') not in ('SUPPORTED','REFUTED') or not all(isinstance(r.get(k),str) and r[k].strip() for k in ('reviewer','approval_ref','review_basis','quote')):raise ValueError('review fields')
                pm=r['pmcid'];loc=r['locator'];m=re.fullmatch(re.escape(pm)+r'#p\.([1-9][0-9]*)',loc)
                if pm not in allowed_sources or not re.fullmatch(r'PMC[0-9]+',pm) or not m:raise ValueError('source scope')
                with registered(db,'literature_fulltext','literature_fulltext') as (c,src):
                    ver,_,rec=gate(c,'literature_fulltext','literature_fulltext',check(c))
                    rr=docs(c,pm).fetchmany(2)
                    if len(rr)!=1 or rr[0][3]!=r['source_sha256'] or ver!=r['source_version']:raise ValueError('version mismatch')
                    root=checked_document(rr[0],{a['file']:a for a in rec.get('article_decisions',[])})
                    text=next((''.join(p.itertext()).strip() for i,p in enumerate(root.iter('p'),1) if i==int(m.group(1))),None)
                    if text is None or hashlib.sha256(text.encode()).hexdigest()!=r['paragraph_sha256'] or r['quote'] not in text:raise ValueError('quote mismatch')
                valid.append({'review_id':r['review_id'],'decision':r['decision'],'source_sha256':r['source_sha256'],'paragraph_sha256':r['paragraph_sha256'],'locator':loc,'review_file_sha256':self.pin,'proposition_sha256':digest(proposition),'scope_sha256':digest(scope)})
            except (KeyError,TypeError,ValueError,OSError,RuntimeError,sqlite3.Error):invalid+=1
        if invalid:return state('UNKNOWN','RELEVANT_REVIEW_FAILED_INTEGRITY_OR_SCOPE',valid)
        decisions={r['decision'] for r in valid}
        if len(decisions)>1:return state('CONFLICTED','OPERATOR_ATTESTED_REVIEW_CONFLICT',valid)
        if decisions:return state(next(iter(decisions)),'OPERATOR_ATTESTED_SEMANTIC_REVIEW_NOT_INDEPENDENT_EXPERT_VERIFICATION',valid)
        return state('UNKNOWN','NO_VERIFIED_REVIEW')

PARAMS={
 'investigate_identity':{'resource','key'},'inspect_material_pedigree':{'resource','key'},
 'resolve_study_material':{'dataset','marker_id','sample'},'locate_candidates':{'kind','record_id','assembly'},
 'evaluate_marker_utility':{'dataset','marker_id'},'assess_research_lead':{'route_id'},
 'assess_backcross_applicability':{'resource','key','dataset','marker_id','qtl_id','assembly'},
 'assess_material_suitability':{'resource','key','dataset'},'assess_breeding_evidence':{'resource','key','dataset','qtl_id','assembly'},
 'retrieve_trait_records':set(),'retrieve_trait_estimates':set(),'compare_measurements':set(),'compare_study_materials':set(),'summarize_trait_distribution':set()}

def execute(db,aid,params):
    if aid not in ACTIONS or not isinstance(params,dict) or set(params)-PARAMS[aid]:raise ValueError('unknown action/parameter or caller fact override')
    required=required_for(aid);conditions={k:state() for k in required};ops={}
    def do(name,fn,*args):
        try:ops[name]=fn(db,*args)
        except Exception as e:ops[name]=result('BLOCKED','OPERATION_FAILED',error_type=type(e).__name__)
        return ops[name]
    if {'resource','key'}<=params.keys():
        p=do('passport',passport,params['resource'],params['key'])
        # A source record does not establish material identity in a target experiment.
        if aid=='inspect_material_pedigree':do('pedigree',pedigree,params['resource'],params['key'])
    if 'dataset' in params:
        do('population',population,params['dataset'])
        if 'marker_id' in params:do('dataset_marker',marker_in_dataset,params['dataset'],params['marker_id'])
        if aid=='resolve_study_material' and {'marker_id','sample'}<=params.keys():
            p=do('study_sample',study_sample,params['dataset'],params['marker_id'],params['sample'])
            if p['status']=='OK':
                conditions['study_scope']=state('SUPPORTED','EXACT_GENOTYPE_DATASET_SCOPE',[p['ref']])
                conditions['identity_scope']=state('SUPPORTED','WITHIN_DATASET_SAMPLE_KEY_ONLY',[p['ref']])
    if aid=='locate_candidates' and 'record_id' in params:
        p=do('position',positional,params.get('kind','qtl'),params['record_id'],params.get('assembly'));conditions['assembly_compatibility']=p.get('condition',state())
    if 'qtl_id' in params:
        p=do('position',positional,'qtl',params['qtl_id'],params.get('assembly'))
        if 'assembly_compatibility' in conditions:conditions['assembly_compatibility']=p.get('condition',state())
    if aid=='assess_research_lead' and 'route_id' in params:
        rid=params['route_id']
        if rid not in SEEDS:raise ValueError('unknown route')
        try:
            x=discover_route(db,rid);ops['lead']=result('OK' if x['relations'] else 'DATA_GAP','DISCOVERY_ONLY',relation_count=len(x['relations']),bounded_result=x['bounded_result'])
        except Exception as e:ops['lead']=result('BLOCKED','DISCOVERY_FAILED',error_type=type(e).__name__)
    if set(required)&{'phenotype_comparability','estimator_semantics','unit_status','trait_definition'}:do('phenotype',measurement_availability)
    # No cross-dataset identity/target-population/marker-utility inference.
    judgment=aggregate(list(conditions.values()))
    decision={'SUPPORTED':'ELIGIBLE','REFUTED':'NOT_ELIGIBLE','CONFLICTED':'NEEDS_INFO','UNKNOWN':'CONDITIONAL' if any(v['state']=='SUPPORTED' for v in conditions.values()) else 'NEEDS_INFO'}[judgment]
    return result('EXECUTED' if ops else 'NEEDS_INFO','BOUNDED_OPERATIONS_NOT_FULL_SCIENTIFIC_ACCEPTANCE',action_id=aid,conditions=conditions,operations=ops,judgment=judgment,judgment_scope='REGISTERED_ACTION_CONDITIONS_ONLY_NOT_BIOLOGICAL_RECOMMENDATION',rule_decision=decision,operation_status='BLOCKED' if judgment=='REFUTED' or any(x['status']=='BLOCKED' for x in ops.values()) else 'ALLOWED',unresolved=[k for k,v in conditions.items() if v['state']!='SUPPORTED'])

def accession_discovery(db,resource,accession):
    """Exact source label discovery. Distinct institutions/rows stay distinct."""
    if resource not in PASSPORT:raise ValueError('invalid passport resource')
    keys,fields=PASSPORT[resource];field='Accession' if resource=='gdr_germplasm' else 'ACCENUMB'
    with registered(db,resource,resource) as (c,src):
        n=c.execute('SELECT count(*) FROM '+ident(resource)+' WHERE '+ident(field)+'=? COLLATE BINARY',(token(accession),)).fetchone()[0]
        rr=c.execute('SELECT '+','.join(map(ident,keys))+' FROM '+ident(resource)+' WHERE '+ident(field)+'=? COLLATE BINARY ORDER BY '+','.join(map(ident,keys))+' LIMIT 10',(accession,)).fetchall()
    return result('OK' if n else 'DATA_GAP','EXACT_ACCESSION_LABEL_DISCOVERY_NOT_IDENTITY',source=src,match_count=n,candidate_keys=[dict(zip(keys,r)) for r in rr],truncated=n>len(rr),cross_source_identity='UNKNOWN')

def run_route(db,rid,reviews=None,target=None,action_cases=None):
    x=discover_route(db,rid);rs=next(r for r in load('baseline/research_routes_baseline.json')['routes'] if r['id']==rid)
    d=load('breeding_runtime/route_dossiers.json')[rid]
    # Existing route checks are NOT rewritten. A target proposition is distinct from the full application question.
    scoped=state('UNKNOWN','NO_EXPLICIT_TARGET_PROPOSITION_AND_SCOPE')
    actions={}; scoped_discovery={}
    # Source identifiers specified in the frozen dossiers, not inferred from cultivar names.
    if rid in ('chandler','peachdata'):
        accession,genesys=('PI 660777','genesys_fragaria') if rid=='chandler' else ('PI 673774','genesys_prunus')
        for resource in (genesys,'gdr_germplasm'):
            try:scoped_discovery[resource]=accession_discovery(db,resource,accession)
            except Exception as e:scoped_discovery[resource]=result('BLOCKED','SOURCE_LOOKUP_FAILED',error_type=type(e).__name__)
    # User supplies explicit exact keys for the research task; no inferred material links.
    for aid,params in (action_cases or {}).items():
        actions[aid]=execute(db,aid,params)
    # A review of one proposition never completes all frozen application checks.
    if target is not None:
        if set(target)!={'proposition','scope','question_sha256'} or target['question_sha256']!=digest(d['application_question']):raise ValueError('target not bound to frozen question')
        scope=target['scope'];taxon=scope.get('taxon','') if isinstance(scope,dict) else ''
        # Route search genus is not an approved trait mapping. Reject a target outside
        # that narrow execution scope rather than transferring evidence across crops.
        if not isinstance(taxon,str) or taxon.split(' ')[0].casefold()!=SEEDS[rid][0].casefold():
            scoped=state('UNKNOWN','TARGET_OUTSIDE_NARROW_ROUTE_EXECUTION_SCOPE')
        else:scoped=(reviews or ReviewedClaims()).assess(db,rid,target['proposition'],scope,rs['source_ids'])
    # Private review worklist: candidate locators are not assumed to support any check.
    candidates=[{k:p[k] for k in ('pmcid','locator','source_sha256','paragraph_sha256') if k in p} for p in x.get('private_passages',[])]
    review_worklist={'question_sha256':digest(d['application_question']),'checks':[{'check_index':i,'check_sha256':digest(c),'check':c,'status':'REQUIRES_SEMANTIC_AND_CONTEXT_REVIEW'} for i,c in enumerate(d['application_checks'])],'candidate_locators':candidates,'candidate_semantics':'LITERAL_RETRIEVAL_ONLY_NO_CHECK_BINDING'}
    return {**x,'review_worklist':review_worklist,'explicit_context_actions':actions,'accession_discovery':scoped_discovery,'target_judgment':scoped['state'],'target_judgment_scope':'EXPLICIT_SCOPED_PROPOSITION_ONLY_NOT_FULL_APPLICATION_QUESTION','target_review':scoped,'full_application_judgment':'UNKNOWN','scientific_task_completion':'PARTIAL_REQUIRES_SCOPE_AND_SEMANTIC_REVIEW' if x['relations'] or scoped['state']!='UNKNOWN' else 'DATA_GAP_OR_BLOCKED','scientific_claim_approved':False}

# Request semantics are not experimental facts. Evaluate only the requested
# measurement construct; do not assert that measurements were performed.
MEASUREMENT_CONSTRUCTS={
 'method:hplc-sugar':'individual_soluble_sugar_components',
 'method:ph-meter':'ph', 'method:refractometry-ssc':'ssc', 'method:titration-ta':'titratable_acidity'}

def methods():
    from engine.p7b_research import ROOT
    rows=[json.loads(l) for l in (ROOT/'pack_publish/kb/methods.jsonl').read_text(encoding='utf-8-sig').splitlines() if l.strip()]
    ids=[x.split(':',1)[1] for x in load('baseline/feature_baseline.json')['feature_ids'] if x.startswith('breeding_method:')]
    if len(ids)!=12 or len(set(ids))!=12:raise ValueError('method inventory mismatch')
    out={r['id']:r for r in rows if r['id'] in ids}
    if set(out)!=set(ids):raise ValueError('method record missing')
    return out

def assess_method(mid,requested_construct=None):
    m=methods()[mid]
    checks=[{'requirement':p,'condition':state('UNKNOWN','NO_VERIFIED_EXPERIMENTAL_PRECONDITION')} for p in m.get('preconditions',[])]
    if mid in MEASUREMENT_CONSTRUCTS:
        actual=MEASUREMENT_CONSTRUCTS[mid]
        if requested_construct is None:match=state('UNKNOWN','MEASUREMENT_OBJECTIVE_REQUIRED')
        elif requested_construct not in MEASUREMENT_CONSTRUCTS.values():match=state('UNKNOWN','UNREGISTERED_MEASUREMENT_CONSTRUCT')
        elif requested_construct==actual:match=state('SUPPORTED','METHOD_DEFINITION_MATCHES_REQUESTED_CONSTRUCT',[{'method_id':mid,'method_record_sha256':digest(m)}])
        else:match=state('REFUTED','DISTINCT_MEASUREMENT_CONSTRUCTS',[{'method_id':mid,'method_record_sha256':digest(m)}])
        checks.append({'requirement':'measurement_construct','condition':match})
    checks.append({'requirement':'material, experimental readiness and scientific scope','condition':state('UNKNOWN','NO_VERIFIED_EXPERIMENTAL_CONTEXT')})
    return result('ASSESSMENT_EXECUTED','METHOD_SCOPE_ONLY_NOT_LAB_EXECUTION',method_id=mid,checks=checks,judgment=aggregate([x['condition'] for x in checks]),definition_record_sha256=digest(m),experimental_method_executed=False,owner_review_pending=bool((m.get('owner_revision') or {}).get('requires_owner_resign') or (m.get('owner_review') or {}).get('requires_owner_resign')))

def evaluate_rules(request):
    """Evaluate frozen rule applicability for request semantics, never biology from user flags."""
    import yaml
    from engine.p7b_research import ROOT
    allowed={'crop','task','goal','operation','question_kind','concern'}
    if not isinstance(request,dict) or set(request)-allowed:raise ValueError('only request semantics allowed; empirical facts cannot be supplied')
    if any(not isinstance(v,str) or not v.strip() for v in request.values()):raise ValueError('request semantics must be strings')
    path=ROOT/'pack_publish/rules/rules.yaml'; raw=path.read_bytes(); rules=yaml.safe_load(raw)
    if not isinstance(rules,list) or len({r['id'] for r in rules})!=len(rules):raise ValueError('invalid rule collection')
    rows=[]
    for r in rules:
        c={}
        for k,v in r.get('when',{}).items():
            if k in allowed and k in request:
                c[k]=state('SUPPORTED' if type(v)==str and request[k]==v else 'REFUTED','EXACT_REQUEST_CONTEXT_MATCH' if request[k]==v else 'REQUEST_CONTEXT_MISMATCH')
            else:c[k]=state('UNKNOWN','EMPIRICAL_PRECONDITION_OR_REQUEST_FIELD_UNVERIFIED')
        for field,key,prefix in [('crops','crop','crop:'),('tasks','task','task:')]:
            if field in r.get('scope',{}):
                v=request.get(key); allowed_values=r['scope'][field]
                c['scope:'+field]=state('UNKNOWN','REQUEST_SCOPE_UNSPECIFIED') if v is None else state('SUPPORTED' if prefix+v in allowed_values else 'REFUTED','DECLARED_RULE_SCOPE_CHECK')
        # Propagation/other scope constraints not established by request alone.
        for field in set(r.get('scope',{}))-{'crops','tasks'}:c['scope:'+field]=state('UNKNOWN','EMPIRICAL_SCOPE_NOT_VERIFIED')
        match=aggregate(list(c.values())); verification=r.get('verification') or {};pending=bool((r.get('owner_review') or {}).get('requires_owner_resign') or (r.get('owner_revision') or {}).get('requires_owner_resign'))
        rows.append({'rule_id':r['id'],'conditions':c,'scope_match':match,'rule_record_sha256':digest(r),'scientific_verification':verification.get('scientific','unchecked'),'owner_resign_required':pending,'recommendation_released':False})
    return result('ASSESSMENT_EXECUTED','RULE_MATCH_NOT_SCIENTIFIC_AUTHORIZATION',rules_sha256=hashlib.sha256(raw).hexdigest(),rules_count=len(rows),rows=rows,baseline_manifest_count=load('baseline/feature_baseline.json')['summary']['rule_entries'],scientific_recommendation_released=False)
