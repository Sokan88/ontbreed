"""Batch 5A bounded material-screening task; local-only, no authoritative identity/causality.
Input rows are the existing permission-gated, pre-collapse phenotype projections.
"""
from collections import Counter, defaultdict
from contextlib import closing
import math, json
from pathlib import Path

# These identifiers are parser source labels, not inferred cross-species aliases.
DATASETS = {
    'vanderzande_8k': ('vanderzande', 'Malus domestica', 'Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx', 'Genotypic Data'),
    'crump_seedling': ('crump', 'Prunus avium', 'Crump_frontiers_supplementary_phen_gen_data_v2.xlsx', "Genotypic Data - Seedling Pop'n"),
    'crump_combined': ('crump', 'Prunus avium', 'Crump_frontiers_supplementary_phen_gen_data_v2.xlsx', "Genotypic Data - Combined Pop'n"),
    'peach_fq_daSilvaLinge2021': ('peach', 'Prunus persica', 'tfGDR1048_FQ.xlsx', 'Genotype_B'),
}
# Stratum includes source method and replicate label; missing fields remain explicit.
FIELDS = ('species', 'source', 'trait', 'unit', 'year', 'treatment', 'replicate', 'method')
IDX = (1,9,2,4,5,6,7,8)

def source_labels():
    from resource_manager import parsers_phenotype as ph
    return {'vanderzande':ph.SRC_VANDERZANDE,'crump':ph.SRC_CRUMP,'peach':ph.SRC_PEACH}

def stratum(row):
    if len(row)!=10: raise ValueError('invalid phenotype projection')
    return tuple(row[i] for i in IDX)

def observed(row, labels):
    """Only three source-reported observation extractors, not estimates/BLUP/OOF."""
    expected={labels['vanderzande']:'Malus domestica',labels['crump']:'Prunus avium',labels['peach']:'Prunus persica'}
    return row[9] in expected and row[1]==expected[row[9]]

def strata(rows, labels):
    groups=Counter(stratum(r) for r in rows if observed(r,labels))
    return sorted(groups.items(),key=lambda x:json.dumps(x[0],ensure_ascii=False))

def finite_number(v):
    if type(v) not in (int,float) or not math.isfinite(v):raise ValueError('finite numeric threshold required')
    return float(v)

def screen(rows, scope, direction, threshold, labels):
    """Return *source-record* candidates, not cultivar/parent recommendations.
    No unit conversion, imputation, or collapsing repeated/incomplete projections.
    Missing fields can be selected explicitly but are not asserted equivalent.
    """
    if not isinstance(scope,(list,tuple)) or len(scope)!=len(FIELDS):raise ValueError('exact eight-field scope required')
    if direction not in ('at_most','at_least'):raise ValueError('direction required')
    threshold=finite_number(threshold);scope=tuple(scope)
    from hashlib import sha256
    by=defaultdict(list)
    for r in rows:
        if observed(r,labels) and stratum(r)==scope:by[r[0]].append(r)
    accepted=[];excluded=[]
    for accession,group in sorted(by.items(),key=lambda x:str(x[0])):
        if not isinstance(accession,str) or not accession.strip():reason='MISSING_ACCESSION'
        elif len(group)!=1:reason='MULTIPLE_PROJECTIONS_NOT_COLLAPSED'
        elif type(group[0][3]) not in (int,float) or not math.isfinite(group[0][3]):reason='INVALID_NUMERIC_VALUE'
        else:
            r=group[0];v=r[3]
            ok=v<=threshold if direction=='at_most' else v>=threshold
            if ok:
                h=sha256(json.dumps(list(r),ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()).hexdigest()
                accepted.append({'accession':accession,'source_value':v,'projection_sha256':h,'reason':'SOURCE_VALUE_MEETS_LITERAL_THRESHOLD','material_identity':'UNKNOWN'})
                continue
            reason='VALUE_OUTSIDE_THRESHOLD'
        excluded.append({'accession':accession,'reason':reason,'projections':len(group)})
    accepted.sort(key=lambda x:(x['source_value'] if direction=='at_most' else -x['source_value'],x['accession']))
    return {'task':'T01_SOURCE_SCOPED_MATERIAL_SCREEN','status':'SOURCE_THRESHOLD_RESULT' if by else 'NO_RECORD_IN_EXACT_SCOPE','scope':dict(zip(FIELDS,scope)), 'direction':direction,'threshold':threshold,'candidates':accepted,'excluded':excluded,'source_accessions':len(by),'scope_has_missing_fields':any(x is None for x in scope),'measurement_semantics':'UNVERIFIED_SOURCE_LITERAL_ONLY','parent_recommendation':'UNKNOWN','scientific_acceptance':0,'host_mount':False,'external_model_transfer':'BLOCKED'}

def workbook_roster(path,dataset):
    """Re-read exact source sheet labels with original parser conventions; not a biological identity proof."""
    import openpyxl
    CRUMP_META = {'rs_SNP_Name', 'Original_Array_Name', 'SNP_Name', 'Chromosome_Physical', 'Position_Physical (bp)', 'Chromosome_Genetic', 'Position_Genetic (cM)', 'Position_Geneteic (cM)', 'Cracking_reduced_included', 'Firmness_reduced_included'}
    _,_,_,sheet=DATASETS[dataset]
    w=openpyxl.load_workbook(path,read_only=True,data_only=True)
    try:
        it=w[sheet].iter_rows(values_only=True)
        h=next(it)
        if dataset=='vanderzande_8k':
            next(it); labels=[str(r[0]).strip() for r in it if r and r[0]]
        elif dataset.startswith('crump_'):
            labels=[str(x).strip() for x in h if x and x not in CRUMP_META]
        else:
            j=h.index('*stock_name');labels=[str(r[j]).strip() for r in it if j<len(r) and r[j]]
        return Counter(labels)
    finally:w.close()

def observed_labels(conn,dataset):
    """Read compact P7 blocks directly, exact stored dataset, no full genotype export."""
    from resource_manager.professional_storage import inflate
    labels=set();n=0
    for count,payload in conn.execute('SELECT n_calls,payload FROM p7_genotype_block WHERE dataset=?',(dataset,)):
        batch=json.loads(inflate(payload))
        if not isinstance(batch,list) or len(batch)!=count:raise ValueError('invalid stored genotype block')
        for row in batch:
            if not isinstance(row,list) or len(row)!=3 or not isinstance(row[0],str) or not row[0].strip():raise ValueError('invalid stored call')
            labels.add(row[0]);n+=1
    return labels,n

def match_labels(rows, dataset, metadata, roster, labels_with_calls, labels):
    """Same source + species + exact label, unique workbook roster. Not sameAs."""
    key,taxon,filename,sheet=DATASETS[dataset]
    # Metadata is read from sealed DB, not supplied by UI.
    if tuple(metadata)!=(taxon,filename,sheet):raise ValueError('genotype source metadata mismatch')
    phen={r[0] for r in rows if r[1]==taxon and r[9]==labels[key] and isinstance(r[0],str) and r[0].strip()}
    result={}
    outside=labels_with_calls-set(roster)
    for a in sorted(phen):
        if roster.get(a,0)>1:state='AMBIGUOUS_WORKBOOK_LABEL'
        elif roster.get(a,0)!=1:state='NO_EXACT_WORKBOOK_LABEL'
        elif a not in labels_with_calls:state='NO_P7_RECORDED_CALL_LABEL'
        elif outside:state='WORKBOOK_P7_ROSTER_MISMATCH_REVIEW_REQUIRED'
        else:state='EXACT_SOURCE_LABEL_CANDIDATE'
        result[a]=state
    return {'dataset':dataset,'species':taxon,'source':labels[key],'matches':result,'counts':dict(Counter(result.values())),'workbook_distinct_labels':len(roster),'p7_distinct_call_labels':len(labels_with_calls),'p7_labels_outside_workbook':len(labels_with_calls-set(roster)),'identity_asserted':False,'effect_estimated':False}

def receipt(result):
    """Explicit allowlist: no material labels, values, thresholds or source locators."""
    return {'task':result['task'],'status':result['status'],'source_accessions':result['source_accessions'],'candidate_count':len(result['candidates']),'excluded_counts':dict(Counter(x['reason'] for x in result['excluded'])),'scope_has_missing_fields':result['scope_has_missing_fields'],'scientific_acceptance':0,'parent_recommendation':'UNKNOWN','host_mount':False,'public_release':'BLOCKED'}

def diagnostic_screens(rows,labels):
    """Deterministic non-scientific smoke: largest eligible scope per source,
    median candidate threshold, then remove one candidate in memory.
    This tests data dependence, not a breeding target or biological cutoff.
    """
    output=[]
    by_scope=defaultdict(list)
    for r in rows:
        if observed(r,labels):by_scope[stratum(r)].append(r)
    for source in labels.values():
        available=[]
        for sc,group in by_scope.items():
            if sc[1]!=source:continue
            all_rows=screen(group,sc,'at_most',float.fromhex('0x1.fffffffffffffp+1023'),labels)
            if len(all_rows['candidates'])>=2:available.append((sc,all_rows))
        if not available:
            output.append({'source':source,'status':'NO_SCOPE_WITH_TWO_UNIQUE_SOURCE_RECORDS'});continue
        sc,all_rows=sorted(available,key=lambda x:(-len(x[1]['candidates']),json.dumps(x[0],ensure_ascii=False)))[0]
        vs=all_rows['candidates'];cut=vs[(len(vs)-1)//2]['source_value']
        r=screen(by_scope[sc],sc,'at_most',cut,labels);removed=r['candidates'][0]['accession']
        changed=screen([x for x in by_scope[sc] if x[0]!=removed],sc,'at_most',cut,labels)
        if len(changed['candidates'])!=len(r['candidates'])-1:raise ValueError('diagnostic data-dependence check failed')
        v=receipt(r);v.update({'source':source,'diagnostic_cutoff_only':True,'data_removal_in_memory_changes_result':True,'candidate_count_after_removal':len(changed['candidates'])});output.append(v)
    return output

def join_sources(db,paths,rows,labels,selected=None):
    from resource_manager.manager import sha256_file
    from scripts.rc29_patch7b import PIN,resolve_db_pin,validate_db
    from scripts.rc29_patch7 import pinned
    from resource_manager.native_cutover import ro
    from resource_manager.native_snapshot import signature
    db=Path(db).resolve();matches=[]
    _pin,_mode=resolve_db_pin(db)
    with pinned(db,_pin):
        sig=signature(db);reg=validate_db(db,_pin)
        with closing(ro(db)) as conn:
            conn.execute('PRAGMA query_only=ON');conn.execute('BEGIN')
            if _mode=='LOCAL_BUILD':
                # A regular resource-manager genotype import stores ordinary calls.
                # Do not mistake a missing professional block table for no candidates.
                owners=[v for rid,v in reg.items() if rid=='gdr_publication_genotype_bundle' and {'genotype_source','genotype_call'}<=set(v['tables']) and v.get('effective',{}).get('local_research') in ('ALLOW','USER_ATTESTED_LOCAL_RESEARCH')]
                if len(owners)!=1:raise ValueError('GENOTYPE_RESOURCE_NOT_REGISTERED')
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name='p7_genotype_block'").fetchone():
                    raise ValueError('LOCAL_BUILD_NATIVE_BLOCKS_NOT_INDEPENDENTLY_VALIDATED')
            for ds,(key,taxon,filename,sheet) in DATASETS.items():
                if selected is not None and (selected['scope']['species']!=taxon or selected['scope']['source']!=labels[key]):continue
                meta=conn.execute('SELECT species,file,sheet,n_calls FROM genotype_source WHERE dataset=?',(ds,)).fetchall()
                if len(meta)!=1:raise ValueError('genotype dataset metadata absent or nonunique')
                roster=workbook_roster(paths[filename],ds)
                if _mode=='LOCAL_BUILD':
                    seen=set();n=0
                    for sample,count in conn.execute('SELECT sample,COUNT(*) FROM genotype_call WHERE dataset=? GROUP BY sample',(ds,)):
                        if not isinstance(sample,str) or not sample.strip():raise ValueError('invalid registered genotype sample')
                        seen.add(sample);n+=count
                else:seen,n=observed_labels(conn,ds)
                if n!=meta[0][3]:raise ValueError('registered genotype call count mismatch')
                m=match_labels(rows,ds,meta[0][:3],roster,seen,labels);m['p7_calls_scanned']=n
                if selected is not None:m['candidate_matches']={x['accession']:m['matches'].get(x['accession'],'NO_MATCH') for x in selected['candidates']}
                matches.append(m)
        if signature(db)!=sig or sha256_file(db)!=_pin:raise ValueError('database changed during operation')
    return matches

def aggregate_matches(matches):
    return [{k:x[k] for k in ('dataset','counts','workbook_distinct_labels','p7_distinct_call_labels','p7_labels_outside_workbook','p7_calls_scanned','identity_asserted','effect_estimated')} for x in matches]

def run_local(source, license_record, license_pin, scope=None, direction=None, threshold=None, db=None, diagnostic=False):
    from engine.p7b4c2_sources import source_gate,phenotype_rows,phenotype_projection_audit
    rid='phenotype_apple_bundle';paths,proof=source_gate(rid,source,license_record,license_pin)
    rows,ped=phenotype_rows(paths);quality=phenotype_projection_audit(rows,ped)
    if quality['legacy_count_recomputed']!=41890 or quality['pedigree_count']!=995:raise ValueError('source baseline mismatch')
    labels=source_labels()
    if diagnostic:
        if scope is not None:raise ValueError('diagnostic mode is not a user task')
        result={'status':'DIAGNOSTIC_NOT_SCIENTIFIC_ACCEPTANCE','screens':diagnostic_screens(rows,labels),'excluded_sources':['NIAB_BLUP_AND_MISSING_GENOTYPE_WORKBOOK','REFPOP_OOF_WITHOUT_GENOTYPE','HOWARD_PEDIGREE_ONLY_FOR_THIS_TASK'],'scientific_acceptance':0,'host_mount':False}
        if db is not None:result['genotype_candidate_matching']=aggregate_matches(join_sources(db,paths,rows,labels))
    elif scope is None:
        if db is not None:raise ValueError('screen scope required before genotype candidate matching')
        result={'strata':strata(rows,labels)}
    else:
        result=screen(rows,scope,direction,threshold,labels)
        if db is not None:result['genotype_candidate_matching']=join_sources(db,paths,rows,labels,result)
    _,end=source_gate(rid,source,license_record,license_pin)
    if end!=proof:raise ValueError('source or authorization changed during task')
    return result
