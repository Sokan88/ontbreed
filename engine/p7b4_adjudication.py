"""Deterministic, local-only audit and bounded research tasks. No fact publication.
A successful replay is not a semantic or independent experimental review.
"""
import hashlib,re
from collections import Counter
from engine.p7b3_linkage import (digest,load,rows,route_overlay,execute_action,GRAPH_PIN,SEEDS)
from engine.p7b2_science import registered,token,state,aggregate
from resource_manager.native_snapshot import check
from resource_manager.p7_evidence import gate,docs,checked_document

# Fixed projections, no sequence bytes or genotype values, no caller SQL.
CAT_SQL='SELECT source_row,source_record_id AS record_id,"Organism" AS taxon,"Trait Name" AS trait,"Dataset" AS dataset,"Genome" AS genome FROM gdr_qtl_catalog WHERE source_row=? LIMIT 2'
QTL_SQL='SELECT qtl_id,assembly_id,chr,start,end,trait FROM apple_qtl WHERE qtl_id=? COLLATE BINARY LIMIT 2'
GENE_SQL='SELECT gene_id,name,chr,start,end,strand,assembly_id FROM gddh13_gene WHERE gene_id=? COLLATE BINARY AND assembly_id=? LIMIT 2'
ANNOT={
 'Transcript':('gddh13_annotation','gddh13_mrna','mrna_id,gene_id,source_version,assembly_id','mrna_id'),
 'DomainAnnotation':('gddh13_interpro','gene_domain','gene_id,ipr,name,signature,method,source_version,assembly_id','ipr'),
 'PathwayAnnotation':('gddh13_kegg','gene_kegg','gene_id,ko,pathway_id,ko_name,source_version,assembly_id','pathway_id')}

def source_matches(db,n):
    a=n['attributes'];s=n['source'];kind=n['type'];expected={k:s[k] for k in ('assembly_id','taxon','coordinate_system') if k in s}
    if kind=='QTLSourceRecord':
        rr=rows(db,'gdr_qtl_catalog','gdr_qtl_catalog',CAT_SQL,(n['key'],),limit=2)
    elif kind=='QTLIntervalRecord':
        rr=rows(db,'gdr_qtl_apple','apple_qtl',QTL_SQL,(n['key'],),expected,2)
    elif kind=='GeneAnnotationRecord':
        rr=rows(db,'gddh13_annotation','gddh13_gene',GENE_SQL,(n['key'],a['assembly_id']),expected,2)
    elif kind in ANNOT:
        r,t,cols,key=ANNOT[kind]
        # Exact source row, duplicate identical rows are ambiguous rather than deduplicated into facts.
        fields=cols.split(',');sql='SELECT '+cols+' FROM '+t+' WHERE '+' AND '.join(f'{k} IS ? COLLATE BINARY' for k in fields)+' LIMIT 2'
        rr=rows(db,r,t,sql,tuple(a[k] for k in fields),expected,2)
        if kind=='Transcript':
            with registered(db,r,t) as (c,_):
                if c.execute('SELECT count(*) FROM gddh13_mrna WHERE mrna_id=? COLLATE BINARY AND assembly_id=?',(a['mrna_id'],a['assembly_id'])).fetchone()[0]!=1:return False
    elif kind=='PassportSourceRecord':
        from engine.p7b2_science import passport
        z=passport(db,s['resource_id'],n['key']);return z['status']=='OK' and z['record']==a and z['ref']==s
    else:return False
    return len(rr)==1 and rr[0][0]==a and all(rr[0][1].get(k)==v for k,v in s.items()) and s['row_sha256']==digest(a)

def literal_matches(db,n,q):
    ref=n['source'];m=re.fullmatch(r'(PMC[0-9]+)#p\.([1-9][0-9]*)',ref['locator'])
    if not m or not isinstance(q,str) or not q:return False
    with registered(db,'literature_fulltext','literature_fulltext') as (c,_):
        ver,_,rec=gate(c,'literature_fulltext','literature_fulltext',check(c));rr=docs(c,m[1]).fetchmany(2)
        if len(rr)!=1 or ver!=ref['source_version'] or rr[0][3]!=ref['source_sha256']:return False
        root=checked_document(rr[0],{x['file']:x for x in rec.get('article_decisions',[])})
        text=next((''.join(p.itertext()).strip() for i,p in enumerate(root.iter('p'),1) if i==int(m[2])),None)
        return text is not None and hashlib.sha256(text.encode()).hexdigest()==ref['paragraph_sha256'] and q.casefold() in text.casefold()

def audit(db,overlay):
    """Audit freshly generated overlay, not arbitrary user-provided claims."""
    rid=overlay['route_id'];nodes={n['id']:n for n in overlay['nodes']};edges=overlay['links']
    if rid not in SEEDS or overlay['historical_graph_sha256']!=GRAPH_PIN or len(nodes)!=len(overlay['nodes']) or len({e['id'] for e in edges})!=len(edges):raise ValueError('invalid overlay')
    cache={};out=[]
    def valid(n):
        if n['id'] not in cache:cache[n['id']]=source_matches(db,n)
        return cache[n['id']]
    for e in edges:
        p=e['predicate'];a=nodes.get(e['source']);b=nodes.get(e['target']);verdict='UNKNOWN';reason='NO_VALIDATOR';level='UNREVIEWED'
        try:
            if b is None or e.get('scientific_claim_approved') is not False or e.get('automatic_inference') is not False or e.get('authoritative_release') is not False:raise ValueError('unsafe edge')
            if p=='research_context_candidate':
                if e['source']!='question:'+rid:raise ValueError('wrong anchor')
                level='CONTEXT_CANDIDATE';reason='ROUTE_RELEVANCE_REQUIRES_REVIEW'
            elif p=='literal_mention_in':
                level='LITERAL_RETRIEVAL_ONLY';ok=a['type']=='QueryLiteral' and b['type']=='EvidenceLocator' and e['evidence']==b['source'] and literal_matches(db,b,a['key'])
                verdict='SUPPORTED' if ok else 'UNKNOWN';reason='RECHECKED_LITERAL_NOT_ENTAILMENT' if ok else 'LOCATOR_OR_LITERAL_CHECK_FAILED'
            elif p=='source_reports_trait_label':
                level='SOURCE_ASSERTION_ONLY';ok=a['type']=='QTLSourceRecord' and b['type']=='SourceTraitLabel' and b['key']==[a['key'],a['attributes']['trait']] and b['source']==a['source']==e['evidence'] and valid(a)
                verdict='SUPPORTED' if ok else 'UNKNOWN';reason='EXACT_SOURCE_LABEL' if ok else 'SOURCE_LABEL_CHECK_FAILED'
            elif p=='overlaps_interval':
                level='COMPUTED_INTERVAL_ONLY';x,y=a['attributes'],b['attributes'];sa,sb=a['source'],b['source']
                ok=(a['type']=='QTLIntervalRecord' and b['type']=='GeneAnnotationRecord' and valid(a) and valid(b) and all(sa.get(k) and sa[k]==sb.get(k) for k in ('assembly_id','taxon','coordinate_system')) and sa['coordinate_system'] in ('one_based_closed','1-based inclusive','1-based closed','1-based_closed','GDDH13_v1.1') and x['assembly_id']==y['assembly_id']==sa['assembly_id'] and x['chr']==y['chr'] and all(type(v) is int and v>=1 for v in (x['start'],x['end'],y['start'],y['end'])) and x['start']<=x['end'] and y['start']<=y['end'] and max(x['start'],y['start'])<=min(x['end'],y['end']) and e['evidence']=={'qtl':sa,'gene':sb,'coordinate_system':sa['coordinate_system']})
                verdict='SUPPORTED' if ok else 'UNKNOWN';reason='STORED_NUMERIC_INTERVAL_RECOMPUTATION_COORDINATE_CONVENTION_UNVERIFIED' if ok and sa['coordinate_system']=='GDDH13_v1.1' else 'INDEPENDENT_INTERVAL_RECOMPUTATION' if ok else 'INTERVAL_OR_COORDINATE_CHECK_FAILED'
            elif p in ('annotation_parent_of_transcript','source_reports_domain_annotation','source_reports_pathway_annotation'):
                level='SOURCE_ANNOTATION_ONLY';kind={'annotation_parent_of_transcript':'Transcript','source_reports_domain_annotation':'DomainAnnotation','source_reports_pathway_annotation':'PathwayAnnotation'}[p]
                ok=a['type']=='GeneAnnotationRecord' and b['type']==kind and valid(a) and valid(b) and b['attributes']['gene_id']==a['key'] and b['attributes']['assembly_id']==a['attributes']['assembly_id'] and all(a['source'].get(k) and a['source'][k]==b['source'].get(k) for k in ('taxon','assembly_id')) and e['evidence']==b['source']
                verdict='SUPPORTED' if ok else 'UNKNOWN';reason='EXACT_SOURCE_ANNOTATION_NOT_FUNCTION' if ok else 'ANNOTATION_CHECK_FAILED'
            elif p=='exact_passport_label_candidate':
                level='SOURCE_LABEL_ONLY';expected={'chandler':('genesys_fragaria','PI 660777'),'peachdata':('genesys_prunus','PI 673774')}.get(rid)
                ok=expected and e['source']=='question:'+rid and b['type']=='PassportSourceRecord' and (b['source']['resource_id'],b['attributes'].get('ACCENUMB'))==expected and e['evidence']==b['source'] and valid(b)
                verdict='SUPPORTED' if ok else 'UNKNOWN';reason='EXACT_PASSPORT_LABEL_NOT_IDENTITY' if ok else 'PASSPORT_CHECK_FAILED'
        except Exception as exc:reason='REVALIDATION_BLOCKED_'+type(exc).__name__;verdict='UNKNOWN'
        out.append({'edge_id':e['id'],'edge_sha256':digest(e),'route_id':rid,'predicate':p,'level':level,'bounded_verdict':verdict,'reason':reason,'semantic_status':'NOT_REVIEWED','scientific_claim_approved':False,'authoritative_release':False,'dedup_key':digest([e['source'],e['target'],p,e['evidence']])})
    return out

def check_worklist(rid,overlay,review_results):
    d=load('breeding_runtime/route_dossiers.json')[rid];checks=d['application_checks'];by={x['check_index']:x for x in review_results}
    if len(by)!=len(review_results) or set(by)!=set(range(len(checks))) or any(by[i]['check_sha256']!=digest(c) for i,c in enumerate(checks)):raise ValueError('check coverage or identity mismatch')
    loc=[n['source'] for n in overlay['nodes'] if n['type']=='EvidenceLocator']
    return [{'route_id':rid,'check_index':i,'check_sha256':digest(c),'question_sha256':digest(d['application_question']),'check':c,'unassigned_candidate_locators':loc,'reviewed_propositions':by[i]['proposition_assessments'],'check_completion':'NOT_ESTABLISHED','automatic_semantic_approval':False} for i,c in enumerate(checks)]

def bounded_task(db,overlay,verdicts):
    """Execute the precise positional Action on actual positive chain IDs, not a generic first row."""
    ns={n['id']:n for n in overlay['nodes']};vv={v['edge_id']:v for v in verdicts};results=[];seen=set()
    for e in overlay['links']:
        if e['predicate']!='overlaps_interval' or vv[e['id']]['bounded_verdict']!='SUPPORTED':continue
        q=ns[e['source']];g=ns[e['target']];key=(q['key'],g['key']);
        if key in seen:continue
        seen.add(key)
        x=execute_action(db,'locate_candidates',{'kind':'qtl','record_id':q['key'],'assembly':q['attributes']['assembly_id']})
        pos=x['operations'].get('position',{});r=pos.get('native',{}).get('result',{})
        ok=x['judgment']=='SUPPORTED' and pos.get('status')=='OK' and any(z['gene_id']==g['key'] for z in r.get('genes',[]))
        results.append({'qtl_node':q['id'],'gene_node':g['id'],'action':x,'bounded_task_status':'SUPPORTED' if ok else 'UNKNOWN','full_application_judgment':'UNKNOWN','causal_gene':'UNKNOWN'})
    return results
