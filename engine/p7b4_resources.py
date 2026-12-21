"""Registered resource probes and strictly bounded typed dictionary/coordinate joins.
No query accepts caller SQL, no sequences, genotype values or article text copied.
Source-key existence is not cross-resource semantic integration.
"""
from engine.p7b3_linkage import rows,digest
from engine.p7b2_science import registered,passport,ident,PASSPORT,token

PROBES={
 'arabidopsis_string_ppi_bundle':('protein_association_evidence',('gene_a','gene_b','source_version'),'PPI_SOURCE_RECORD_ONLY_NAMESPACE_REVIEW_REQUIRED'),
 'cropontology_co370':('trait_term',('co_id','term','variable','unit'),'MEASUREMENT_VARIABLE_DEFINITION_NOT_TRAIT_EQUIVALENCE'),
 'europepmc_abstract_all':('literature_doc',('pmid','pmcid','doi'),'BIBLIOGRAPHIC_RECORD_ONLY'),
 'gddh13_annotation':('gddh13_gene',('gene_id','assembly_id'),'GENE_ANNOTATION_RECORD'),
 'gddh13_cds':('gddh13_cds',('gene_id','length','assembly_id'),'MRNA_SOURCE_CDS_LABEL_UNVERIFIED'),
 'gddh13_ensembl_ortholog_bundle':('ortholog',('gene_id','species','ortholog_id','type'),'ORTHOLOG_SOURCE_ASSERTION_NO_FUNCTION_TRANSFER'),
 'gddh13_genome_sequence':('gddh13_genome_sequence',('chr','length','assembly_id'),'CHROMOSOME_METADATA'),
 'gddh13_interpro':('gene_domain',('gene_id','ipr','signature','method','assembly_id'),'DOMAIN_ANNOTATION_ONLY'),
 'gddh13_kegg':('gene_kegg',('gene_id','ko','pathway_id','assembly_id'),'PATHWAY_ANNOTATION_ONLY'),
 'gddh13_marker':('gdr_marker',('source_row','marker_id','assembly_id'),'MARKER_SOURCE_RECORD'),
 'gddh13_protein':('gddh13_protein',('gene_id','length','assembly_id'),'SEQUENCE_LABEL_NAMESPACE_REVIEW_REQUIRED'),
 'gddh13_swissprot_annot':('gene_annot',('gene_id','symbol'),'SWISSPROT_SOURCE_ANNOTATION_NO_IDENTITY_TRANSFER'),
 'gdr_germplasm':('gdr_germplasm',('Unique Name','Dataset'),'PASSPORT_SOURCE_RECORD'),
 'gdr_publication_genotype_bundle':('genotype_source',('dataset','species','n_samples','n_markers'),'STUDY_SOURCE_METADATA_NOT_SAMPLE_IDENTITY'),
 'gdr_qtl_apple':('apple_qtl',('qtl_id','assembly_id','chr','start','end'),'REGISTERED_INTERVAL_RECORD'),
 'gdr_qtl_catalog':('gdr_qtl_catalog',('source_row','source_record_id'),'CATALOGUE_SOURCE_RECORD'),
 'literature_fulltext':('literature_fulltext',('pmcid','sha256','n_bytes'),'DOCUMENT_REGISTRY_ONLY_ARTICLE_RIGHTS_SEPARATE'),
 'rc29_literature_recovery':('literature_source_rebuilt',('source','external_id','pmid','pmcid','doi'),'REBUILT_SOURCE_RECORD_NOT_ENTAILMENT'),
 'rc29_marker_bridge':('marker_bridge_record',('marker_id','dataset','status','assembly_id'),'SOURCE_BRIDGE_RECORD_NOT_APPROVED_JOIN'),
 'rc29_ppi_endpoint':('native_ppi_endpoint',('string_protein','sequence_sha256','status'),'SOURCE_ENDPOINT_MAPPING_CANDIDATE_ONLY')}
for r in PASSPORT:
    if r.startswith('genesys_'):PROBES[r]=(r,('INSTCODE','ACCENUMB'),'PASSPORT_SOURCE_RECORD_NOT_CROSS_SOURCE_IDENTITY')

# Probe one non-null bounded source row per resource. The projection is fixed and
# checked against actual schema and ownership; it is NOT a proof of key uniqueness.
def probe(db,rid):
    t,fields,meaning=PROBES[rid];cols=','.join(map(ident,fields));key=ident(fields[0]);
    with registered(db,rid,t) as (c,ref):
        cur=c.execute(f'SELECT {cols} FROM {ident(t)} WHERE {key} IS NOT NULL LIMIT 1');r=cur.fetchone()
    if r is None:return {'resource_id':rid,'status':'DATA_GAP','semantics':meaning}
    d=dict(zip(fields,r));out={'resource_id':rid,'status':'SOURCE_RECORD_READ','table':t,'record':d,'ref':{**ref,'row_sha256':digest(d)},'semantics':meaning,'cross_resource_link':False,'scientific_claim_approved':False}
    if rid in PASSPORT and all(isinstance(v,str) and v.strip() for v in d.values()):
        z=passport(db,rid,d);out['exact_passport_status']=z['status']
        if z['status']=='OK':out['exact_passport']=z
    return out

def lookup_trait(db,co_id):
    # Explicit CO identifier only; no automated ontology equivalence by name.
    rr=rows(db,'cropontology_co370','trait_term','SELECT co_id,term,variable,unit,ontology,status FROM trait_term WHERE co_id=? COLLATE BINARY LIMIT 2',(token(co_id),),limit=2)
    return {'status':'SOURCE_DEFINITION_FOUND' if len(rr)==1 else 'UNKNOWN','records':rr if len(rr)==1 else [],'trait_equivalence':'UNKNOWN','measurement_comparability':'UNKNOWN'}

def extend_gene(db,n):
    """Fresh source-backed candidate gene from an already revalidated B4 edge.
    Only a chromosome coordinate metadata join is added across resources. Other
    annotations are literal source-key candidate matches with namespace unverified.
    """
    a=n['attributes'];src=n['source'];key=n['key'];asm=a['assembly_id'];tax=src['taxon'];exp={'assembly_id':asm,'taxon':tax,'coordinate_system':src['coordinate_system']};out=[]
    def op(kind,r,t,sql,args,expected,judge):
        try:
            rr=rows(db,r,t,sql,args,expected,2)
            if len(rr)!=1:out.append({'kind':kind,'resource_id':r,'status':'UNKNOWN','reason':'SOURCE_KEY_ABSENT_OR_NONUNIQUE'});return
            row,ref=rr[0];ok,meaning=judge(row)
            out.append({'kind':kind,'resource_id':r,'status':'BOUNDED_LINK_SUPPORTED' if ok else 'CANDIDATE_ONLY','semantics':meaning,'source_node_id':n['id'],'record':row,'ref':ref,'scientific_claim_approved':False,'authoritative_release':False})
        except Exception as e:out.append({'kind':kind,'resource_id':r,'status':'BLOCKED','reason':type(e).__name__})
    op('registered_chromosome_bounds','gddh13_genome_sequence','gddh13_genome_sequence','SELECT chr,length,assembly_id FROM gddh13_genome_sequence WHERE chr=? COLLATE BINARY AND assembly_id=? LIMIT 2',(a['chr'],asm),exp,lambda z:(z['chr']==a['chr'] and z['assembly_id']==asm and type(z['length']) is int and 1<=a['start']<=a['end']<=z['length'],'STORED_COORDINATE_WITHIN_REGISTERED_CHROMOSOME_LENGTH_NOT_SEQUENCE_OR_FUNCTION'))
    for r in ('gddh13_cds','gddh13_protein'):
        op('sequence_label_candidate',r,r,f'SELECT gene_id,seq_type,length,source_version,assembly_id FROM {r} WHERE gene_id=? COLLATE BINARY AND assembly_id=? LIMIT 2',(key,asm),{'assembly_id':asm,'taxon':tax},lambda z:(False,'EXACT_SOURCE_LABEL_ONLY_NAMESPACE_AND_SEQUENCE_TYPE_NOT_VERIFIED'))
    return out

def extend_annotation(db,n):
    a=n['attributes'];out=[]
    if n['type']=='DomainAnnotation':
        rid,t,sql,arg,meaning='gddh13_interpro','ipr_go','SELECT ipr,go_id FROM ipr_go WHERE ipr=? COLLATE BINARY ORDER BY go_id LIMIT 21',a['ipr'],'SOURCE_IPR_GO_MAPPING_NOT_EXPERIMENTAL_GENE_FUNCTION'
    elif n['type']=='PathwayAnnotation':
        rid,t,sql,arg,meaning='gddh13_kegg','kegg_pathway','SELECT id,name FROM kegg_pathway WHERE id=? COLLATE BINARY LIMIT 2',a['pathway_id'],'SOURCE_PATHWAY_DICTIONARY_NOT_ACTIVE_PATHWAY'
    else:return []
    try:
        rr=rows(db,rid,t,sql,(arg,),limit=21)
        if n['type']=='PathwayAnnotation' and len(rr)!=1:return [{'resource_id':rid,'kind':t,'status':'UNKNOWN','reason':'SOURCE_KEY_ABSENT_OR_NONUNIQUE'}]
        counts={}
        for row,_ in rr:counts[digest(row)]=counts.get(digest(row),0)+1
        for row,ref in rr[:20]:
            out.append({'resource_id':rid,'kind':t,'status':'BOUNDED_LINK_SUPPORTED' if counts[digest(row)]==1 else 'UNKNOWN','semantics':meaning,'source_node_id':n['id'],'record':row,'ref':ref,'scientific_claim_approved':False,'authoritative_release':False})
        if len(rr)>20:out.append({'resource_id':rid,'kind':t,'status':'TRUNCATED','reason':'CAP_20'})
        if not rr:out.append({'resource_id':rid,'kind':t,'status':'UNKNOWN','reason':'NO_SOURCE_DICTIONARY_RECORD'})
    except Exception as e:out.append({'resource_id':rid,'kind':t,'status':'BLOCKED','reason':type(e).__name__})
    return out

def match_bibliographic_ids(db,locator):
    """An exact PMCID joins bibliography as a reported identifier, not fulltext rights or support."""
    import re
    pm=locator.split('#',1)[0]
    if not re.fullmatch(r'PMC[0-9]+',pm):raise ValueError('invalid PMCID')
    rr=rows(db,'literature_fulltext','literature_fulltext','SELECT pmcid,pmid,sha256 FROM literature_fulltext WHERE pmcid=? COLLATE BINARY LIMIT 2',(pm,),limit=2)
    if len(rr)!=1:return []
    a,ref=rr[0];out=[]
    for rid,t,cols in [('europepmc_abstract_all','literature_doc','pmcid,pmid,doi'),('rc29_literature_recovery','literature_source_rebuilt','pmcid,pmid,doi,source,external_id')]:
        try:
            vv=rows(db,rid,t,f'SELECT {cols} FROM {t} WHERE pmcid=? COLLATE BINARY LIMIT 2',(pm,),limit=2)
            if len(vv)!=1:out.append({'resource_id':rid,'status':'UNKNOWN','reason':'BIBLIOGRAPHIC_KEY_ABSENT_OR_NONUNIQUE'});continue
            b,other=vv[0];ok=bool(a['pmid'] and b['pmid'] and str(a['pmid'])==str(b['pmid']))
            out.append({'resource_id':rid,'status':'BOUNDED_LINK_SUPPORTED' if ok else 'CANDIDATE_ONLY','kind':'shared_bibliographic_identifiers','semantics':'EXACT_PMCID_AND_PMID_SOURCE_LABELS_NOT_FULLTEXT_RIGHTS_OR_ENTAILMENT','locator':locator,'ref':ref,'matched_ref':other,'record':b,'scientific_claim_approved':False,'authoritative_release':False})
        except Exception as e:out.append({'resource_id':rid,'status':'BLOCKED','reason':type(e).__name__})
    return out

def inspect_marker_bridge(db,marker_id,dataset):
    """Inspect a bridge record and evidence using the parser's marker key.
    Evidence has no dataset field, so require globally unique marker_id first.
    The bridge is not identity or validated marker utility.
    """
    if type(marker_id) is not int:raise ValueError('exact integer marker key required')
    rid='rc29_marker_bridge';rr=rows(db,rid,'marker_bridge_record','SELECT marker_id,dataset,status,assembly_id,scope,candidate_chr,candidate_start,candidate_stop FROM marker_bridge_record WHERE marker_id=? LIMIT 2',(marker_id,),limit=2)
    if len(rr)!=1 or rr[0][0]['dataset']!=token(dataset):return {'status':'UNKNOWN','reason':'BRIDGE_MARKER_KEY_AMBIGUOUS_OR_WRONG_DATASET'}
    e=rows(db,rid,'marker_bridge_evidence','SELECT marker_id,chromosome,start,stop,source_line,match_field,source_sha256,match_method FROM marker_bridge_evidence WHERE marker_id=? ORDER BY source_sha256,source_line,match_field LIMIT 21',(marker_id,),limit=21)
    return {'status':'SOURCE_BRIDGE_EVIDENCE_READ' if e else 'UNKNOWN','record':rr[0],'evidence':e[:20],'truncated':len(e)>20,'marker_identity':'UNKNOWN','marker_utility':'UNKNOWN','scientific_claim_approved':False}

def inspect_ppi_endpoint(db,protein,seq_sha):
    """Source parser's stored SHA join only, not independent protein sequence identity."""
    import re
    token(protein)
    if not isinstance(seq_sha,str) or not re.fullmatch('[0-9a-f]{64}',seq_sha):raise ValueError('exact sequence hash required')
    rid='rc29_ppi_endpoint';r=rows(db,rid,'native_ppi_endpoint','SELECT string_protein,sequence_sha256,sequence_length,status FROM native_ppi_endpoint WHERE string_protein=? COLLATE BINARY AND sequence_sha256=? COLLATE BINARY LIMIT 2',(protein,seq_sha),limit=2)
    if len(r)!=1:return {'status':'UNKNOWN','reason':'SOURCE_ENDPOINT_ABSENT_OR_NONUNIQUE'}
    refs=rows(db,rid,'native_ppi_reference_protein','SELECT reference_protein,sequence_sha256,sequence_length,annotation_id,status FROM native_ppi_reference_protein WHERE sequence_sha256=? COLLATE BINARY ORDER BY reference_protein LIMIT 21',(seq_sha,),limit=21)
    valid=[(x,y) for x,y in refs[:20] if x['sequence_length']==r[0][0]['sequence_length']]
    return {'status':'STORED_SEQUENCE_HASH_CANDIDATES_READ' if valid else 'UNKNOWN','endpoint':r[0],'candidates':valid,'truncated':len(refs)>20,'sequence_identity_independently_verified':False,'biological_identity':'UNKNOWN','interaction':'UNKNOWN','scientific_claim_approved':False}
