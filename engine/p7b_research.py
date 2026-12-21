"""RC29 P7B local scientific task execution. No agent, publication or model transport.
The route queries are discovery tests, not approved ontology mappings.
"""
from pathlib import Path
import hashlib,json,re
from resource_manager.actions import _open_readonly
from resource_manager.native_snapshot import check,check_end
from resource_manager.p7_evidence import gate
from engine.provider import Provider
from engine.action_registry import execute_local_native,execute_local_evidence,required_for,ACTIONS
from engine.scope_gate import ResearchContext,evaluate
ROOT=Path(__file__).resolve().parents[1]
# Search seeds only. No inferred sameAs, cross-species or causal assertion.
SEEDS={
'acid':('Malus',('acidity','malic acid','titratable acidity'),('Ma1','malate')),
'firm':('Malus',('firmness','softening'),('PG1','firmness')),
'sugar':('Malus',('sucrose','fructose','glucose','sorbitol'),('sorbitol','sucrose')),
'color':('Malus',('skin color','anthocyanin'),('anthocyanin','MYB')),
'nutrition':('Malus',('magnesium','nutrient'),('magnesium','nutrition')),
'aroma':('Prunus',('aroma','lactone','volatile'),('PpAAT1','lactone')),
'pear':('Pyrus',('stone cell','lignin'),('stone cell','lignin')),
'scab':('Malus',('scab',),('scab','Venturia')),
'fire':('Malus',('fire blight',),('fire blight','Erwinia')),
'cold':('Malus',('cold','drought'),('cold','drought')),
'dormancy':('Prunus',('chilling','dormancy'),('DAM6','chilling')),
'root':('Malus',('rootstock','dwarf'),('rootstock','dwarf')),
'crack':('Prunus',('crack',),('cracking','water')),
'fertility':('Prunus',('incompatibility','fertility'),('self-incompatibility','pollen')),
'seedless':('Vitis',('seedless','seed weight'),('seedless','seedlessness')),
'size':('Malus',('fruit weight','fruit size','fruit length','fruit diameter'),('fruit weight','fruit size')),
'chandler':('Fragaria',('fruit weight','firmness'),('Chandler',)),
'peachdata':('Prunus',('fruit quality','fruit weight'),('Red Haven','Redhaven')),
'mab':('Malus',('marker assisted','acidity'),('marker-assisted','marker assisted')),
}

def digest(x):
    return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def load(name):return json.loads((ROOT/name).read_text(encoding='utf-8-sig'))

def query_catalog(db,taxon,terms,limit=10):
    """Only source-catalogue discovery; genus filter, exact row ids and source hash.
    Not coordinate conversion and not an approved trait mapping."""
    c,err=_open_readonly(db)
    if err:return {'status':'BLOCKED','reason_code':'DB_OPEN_OR_PIN_DENIED'}
    try:
        c.execute('BEGIN');proof=check(c)
        if not proof:raise ValueError('sealed clone required')
        ver,src,_=gate(c,'gdr_qtl_catalog','gdr_qtl_catalog',proof)
        # Genus token match, not substring in arbitrary species name.
        pred='(lower("Organism")=? OR lower("Organism") LIKE ?) AND ('+' OR '.join('instr(lower("Trait Name"),?)>0' for _ in terms)+')'
        args=(taxon.lower(),taxon.lower()+' %',*(x.lower() for x in terms))
        n=c.execute('SELECT count(*) FROM gdr_qtl_catalog WHERE '+pred,args).fetchone()[0]
        rows=c.execute('SELECT source_row,source_record_id,"Organism","Trait Name","Dataset","Genome" FROM gdr_qtl_catalog WHERE '+pred+' ORDER BY source_row LIMIT ?',args+(limit,)).fetchall()
        check_end(c,proof)
        return {'status':'OK' if n else 'DATA_GAP','total':n,'source_version':ver,'source_sha256':src,'rows':[dict(zip(('source_row','record_id','taxon','trait','dataset','genome'),r)) for r in rows], 'semantics':'LEXICAL_CATALOGUE_DISCOVERY_NOT_TRAIT_EQUIVALENCE','truncated':n>len(rows)}
    except Exception as e:return {'status':'BLOCKED','reason_code':'CATALOGUE_GATE_OR_QUERY_FAILED','error_type':type(e).__name__}
    finally:c.close()

def query_apple_intervals(db,terms,limit=2):
    """Retrieve IDs from the registered apple interval table; never use catalogue coordinates."""
    c,err=_open_readonly(db)
    if err:return {'status':'BLOCKED','reason_code':'DB_OPEN_OR_PIN_DENIED','ids':[]}
    try:
        c.execute('BEGIN');proof=check(c)
        if not proof:raise ValueError('sealed clone required')
        v,h,_=gate(c,'gdr_qtl_apple','apple_qtl',proof)
        where=' OR '.join('instr(lower(trait),?)>0' for _ in terms)
        ids=[r[0] for r in c.execute('SELECT qtl_id FROM apple_qtl WHERE '+where+' ORDER BY qtl_id LIMIT ?',tuple(x.lower() for x in terms)+(limit,))]
        check_end(c,proof)
        return {'status':'OK' if ids else 'DATA_GAP','ids':ids,'source_version':v,'source_sha256':h,'semantics':'LEXICAL_INTERVAL_DISCOVERY'}
    except Exception as e:return {'status':'BLOCKED','reason_code':'APPLE_INTERVAL_GATE_OR_QUERY_FAILED','ids':[],'error_type':type(e).__name__}
    finally:c.close()

def action(db,action_id,record_id=None,kind='qtl',assembly=None):
    """Execute registered decision gate from service-produced facts only.
    The only positive adapter here is same-assembly positional candidate retrieval.
    Other domain actions are gate-tested, not claimed as full domain execution.
    """
    if action_id not in ACTIONS:raise ValueError('unknown action')
    facts={}; native=None; ctx=ResearchContext('p7b:'+action_id,action_id,reference_assembly=assembly)
    if record_id is not None and action_id in ('locate_candidates','evaluate_marker_utility'):
        if kind not in ('qtl','marker') or not isinstance(record_id,str) or not record_id or len(record_id)>200:raise ValueError('invalid record id')
        if action_id=='evaluate_marker_utility' and kind!='marker':raise ValueError('marker required')
        native=execute_local_native(kind+'_interval_genes',db,record_id,limit=10)
        result=native.get('result',{});rels=native.get('relations',[])
        if result.get('status')=='OK' and rels and result.get('integrity_verified') is True and result.get('assembly_match') is True and result.get('assembly_id') and result.get('taxon') and result.get('coordinate_system'):
            ass=result['assembly_id'];ctx.taxon_id=result['taxon']
            facts['interval_overlap']={'record_id':record_id,'gene_id':rels[0]['object_id'],'source':'registered_interval_action','coordinate_system':result['coordinate_system'],'taxon':result['taxon']}
            facts['assembly_verification']={'a':ass,'b':ass,'same':True,'method':'exact_registered_assembly_and_coordinate_system'}
            if kind=='marker':ctx.marker_ids=[record_id];facts['marker_position']={'marker':record_id}
    out=evaluate(ctx,facts)
    # Do not expose out-of-scope candidate data as a usable result.
    if native is not None and out['rule_decision']=='NOT_ELIGIBLE':
        native={'status':'BLOCKED','reason_code':'SCOPE_GATE_NOT_ELIGIBLE','relations':[]}
    # No claim approval, even for ELIGIBLE positional lookup.
    return {'action_id':action_id,'gate':out,'native':native,'execution_scope':'POSITIONAL_ACTION_AND_GATE' if native is not None and action_id=='locate_candidates' else 'DECISION_GATE_ONLY', 'scientific_claim_approved':False,'local_only':True}

def route(db,rid):
    if rid not in SEEDS:raise ValueError('unknown route')
    r=next(r for r in load('baseline/research_routes_baseline.json')['routes'] if r['id']==rid)
    d=load('breeding_runtime/route_dossiers.json')[rid]; taxon,terms,keywords=SEEDS[rid]
    provider=Provider(db); coverage=provider.route_source_coverage(rid)
    # Search only sources declared in this route, never treat hits as support.
    retrieval=[]; seen=set(); relations=[]; passages=[]
    for s in r['source_ids']:
        if not re.fullmatch(r'PMC[0-9]+',s):continue
        for kw in keywords:
            hit=execute_local_evidence('search_registered_fulltext',db,{'query':kw,'pmcid':s,'limit':5})
            raw=hit.get('result',{}); retrieval.append({'source_id':s,'term':kw,'status':hit.get('status'),'scanned':raw.get('scanned_documents',0),'blocked':raw.get('blocked_documents',0),'count_total':raw.get('count_total',0),'result_sha256':digest(raw)})
            for rel in hit.get('relations',[]):
                key=(rel['object_id'],rel['paragraph_sha256'])
                if key not in seen:
                    seen.add(key);relations.append(rel)
                    passages.extend(x for x in raw.get('rows',[]) if x.get('locator')==rel['object_id'] and x.get('paragraph_sha256')==rel['paragraph_sha256'])
    cat=query_catalog(db,taxon,terms)
    for row in cat.get('rows',[]):
        relations.append({'subject_type':'QTLSourceRecord','subject_id':'gdr_qtl_catalog:'+str(row['source_row']),'predicate':'has_source_trait_label','object_type':'SourceTraitLabel','object_id':row['trait'],'source_version':cat['source_version'],'source_sha256':cat['source_sha256'],'scope':{'taxon':row['taxon'],'dataset':row['dataset'],'genome':row['genome']},'interpretation':{'supports':['catalogue_label'],'does_not_support':['trait_equivalence','causal_gene','coordinate_conversion']},'scientific_claim_approved':False})
    # Only apple-scope routes use apple interval records. For cross-taxon routes
    # the apple portion is explicitly partial, not transferred to peach/pear.
    interval=query_apple_intervals(db,terms) if taxon=='Malus' else {'status':'NOT_APPLICABLE','ids':[]}
    acts=[action(db,'locate_candidates',i) for i in interval['ids']]
    for a in acts:
        relations.extend((a.get('native') or {}).get('relations',[]))
    gates=[{ 'action_id':a['action_id'],'rule_decision':a['gate']['rule_decision'],'operation_status':a['gate']['operation_status'],'conditions':a['gate']['conditions']} for a in acts]
    if not gates:
        a=action(db,'locate_candidates');gates=[{'action_id':a['action_id'],'rule_decision':a['gate']['rule_decision'],'conditions':a['gate']['conditions'],'operation_status':a['gate']['operation_status']}]
    n_pos=sum(len((a.get('native') or {}).get('relations',[])) for a in acts)
    # Separate useful bounded research outputs from target scientific judgment.
    bounded='POSITIONAL_CANDIDATES_ONLY' if n_pos else 'EVIDENCE_DISCOVERY_ONLY' if relations else 'DATA_GAP_OR_BLOCKED'
    return {'route_id':rid,'question':d['application_question'],'application_checks':d['application_checks'],'registered_gaps':d['gaps'],'query_scope':{'genus':taxon,'trait_search_seeds':terms,'literal_terms':keywords,'not_approved_mapping':True,'partial_for_multi_taxon_routes':True},'source_coverage':coverage,'retrieval':retrieval,'private_passages':passages,'catalogue':cat,'interval_discovery':interval,'actions':acts,'gates':gates,'relations':relations,'bounded_result':bounded,'target_judgment':'UNKNOWN','scientific_task_completion':'PARTIAL_REQUIRES_SCOPE_AND_SEMANTIC_REVIEW' if relations else 'DATA_GAP_OR_BLOCKED','scientific_claim_approved':False,'not_published':True,'local_only':True}
