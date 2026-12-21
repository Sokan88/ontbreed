"""Read-only source research, outside host. Exact directory pins and existing permission records.
No new resource activation or writes. Values stay in operator-local process memory.
"""
import csv, gzip, hashlib, json, math
from collections import Counter, defaultdict
from pathlib import Path
from resource_manager import manager
from resource_manager import parsers_phenotype as ph
from engine.p7b_research import ROOT, digest

RESOURCES = {
 'expression_apple': {'recipe_pin':'01ed03f2424888f81ea2df06a7ef62d0e18c8a5d532a75dcb79f0ffdf4f83a15',
                      'files':('SRR3384922.quant.sf','GSE345841_GDDH13_featureCounts_raw_counts_21libraries.tsv.gz')},
 'phenotype_apple_bundle': {'recipe_pin':'8c29953600b4a33e18f79fffa02dcaefa6a358f1d9e31cb18f1b612e26345596',
                      'files':('Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx','Crump_frontiers_supplementary_phen_gen_data_v2.xlsx','tfGDR1048_FQ.xlsx','map(qtl)_data_template NIAB V2.xlsx','Howard_2021_Horticulture_Research.xlsx','P8_OOF_PREDICTIONS_v1.tsv')}
}
TAXA=('Malus domestica','Prunus avium','Prunus persica')
PH_FIELDS=('accession','species','trait','value','unit','year','treatment','replicate','method','source')
PED_FIELDS=('accession','genus','species','maternal_parent','paternal_parent','source')

def exact_token(s):
    if not isinstance(s,str) or not s.strip() or len(s)>512 or '\x00' in s:raise ValueError('explicit exact key required')
    return s

def no_links(p):
    if p.is_symlink() or (hasattr(p,'is_junction') and p.is_junction()):raise ValueError('linked input blocked')

def source_gate(rid,directory,license_record,license_pin):
    if rid not in RESOURCES:raise ValueError('unknown resource')
    cfg=RESOURCES[rid];d=Path(directory).absolute();l=Path(license_record).absolute()
    no_links(d);no_links(l)
    if not d.is_dir() or not l.is_file() or l.stat().st_size>65536:raise ValueError('existing local resource and permission record required')
    d=d.resolve();l=l.resolve()
    if d==ROOT or ROOT in d.parents or d in ROOT.parents or l.is_relative_to(ROOT):raise ValueError('restricted inputs must remain outside plugin')
    recipe=ROOT/'data_recipes'/f'{rid}.json'
    if manager.sha256_file(recipe)!=cfg['recipe_pin']:raise ValueError('recipe hash mismatch')
    rec=manager.load_recipe(recipe);perm=rec['license']['permission']
    if perm!={'local_research':'ALLOW','redistribute':'DENY','service_provision':'DENY','external_model_transfer':'DENY'}:raise ValueError('permission mismatch')
    if not isinstance(license_pin,str) or len(license_pin)!=64 or manager.sha256_file(l)!=license_pin:raise ValueError('existing permission record pin required')
    check=manager.license_check(rec,l)
    if check['status']!='OK' or any(check['effective'].get(k)!='DENY' for k in ('redistribute','service_provision','external_model_transfer')):raise ValueError('local research permission not established')
    paths={}
    for p in d.rglob('*'):
        no_links(p)
        if p.is_file():
            if p.name not in cfg['files'] or p.name in paths:raise ValueError('unexpected or duplicate source file')
            paths[p.name]=p
    if set(paths)!=set(cfg['files']):raise ValueError('source file set incomplete')
    h=manager.sha256_path(d)
    if h!=rec['source']['expected_sha256']:raise ValueError('source directory pin mismatch')
    return paths, {'resource':rid,'directory_sha256':h,'recipe_sha256':cfg['recipe_pin'],'license_sha256':license_pin,'local_research_only':True,'external_model_transfer':'BLOCKED'}

def number(v):
    try:x=float(v)
    except (TypeError,ValueError):return None
    return x if math.isfinite(x) and x>=0 else None

def expression_lookup(paths,dataset,feature):
    """Raw count + conservative CPM. Missing counts never silently become zero."""
    exact_token(feature)
    if dataset=='SRR3384922_TPM':
        file=paths[RESOURCES['expression_apple']['files'][0]];hits=[];n=0
        with file.open(encoding='utf-8',newline='') as f:
            reader=csv.DictReader(f,delimiter='\t')
            if not reader.fieldnames or not {'Name','TPM'}<=set(reader.fieldnames):raise ValueError('unexpected salmon schema')
            for row in reader:
                n+=1
                if row['Name']==feature:hits.append({'source_row':reader.line_num,'feature_label':feature,'sample':'SRR3384922','tpm':number(row['TPM'])})
        if len(hits)>1:status='AMBIGUOUS_FEATURE_LABEL';hits=[]
        else:status='SOURCE_RECORD_FOUND' if hits else 'NO_EXACT_SOURCE_LABEL'
        return {'status':status,'dataset':dataset,'feature_label_kind':'SALMON_MRNA_REFERENCE_LABEL_NOT_CONFIRMED_GENE_ID','source_rows_scanned':n,'records':hits,'expression_conclusion':'UNKNOWN','cross_dataset_comparable':False}
    if dataset!='GSE345841_CPM':raise ValueError('explicit supported dataset required')
    file=paths[RESOURCES['expression_apple']['files'][1]];n=0;hit=[]
    with gzip.open(file,'rt',encoding='utf-8',newline='') as f:
        reader=csv.reader(f,delimiter='\t');header=next(reader);samples=header[1:]
        if len(samples)!=21 or len(set(samples))!=21 or any(not x.strip() for x in samples):raise ValueError('unexpected 21-library schema')
        total=[0.0]*21;missing=[0]*21;seen=set()
        for row in reader:
            if len(row)!=22 or not row[0].strip():raise ValueError('invalid counts row shape')
            if row[0] in seen:raise ValueError('duplicate feature label')
            seen.add(row[0]);n+=1;vals=[number(x) for x in row[1:]]
            if any(v is not None and not v.is_integer() for v in vals):raise ValueError('noninteger raw count')
            for j,v in enumerate(vals):
                if v is None:missing[j]+=1
                else:total[j]+=v
            if row[0]==feature:hit.append((reader.line_num,vals))
    out=[]
    if hit:
        for j,s in enumerate(samples):
            v=hit[0][1][j];ok=v is not None and missing[j]==0 and total[j]>0
            out.append({'source_row':hit[0][0],'sample':s,'raw_count':v,'library_count_sum_observed':total[j], 'missing_feature_count':missing[j], 'cpm':v/total[j]*1e6 if ok else None,'cpm_status':'COMPUTED_COMPLETE_LIBRARY' if ok else 'UNKNOWN_INCOMPLETE_OR_EMPTY_LIBRARY'})
    return {'status':'SOURCE_RECORD_FOUND' if hit else 'NO_EXACT_SOURCE_LABEL','dataset':dataset,'feature_label_kind':'SOURCE_FEATURE_LABEL_NOT_BIOLOGICAL_IDENTITY','source_rows_scanned':n,'records':out,'expression_conclusion':'UNKNOWN','cross_dataset_comparable':False}

def phenotype_rows(paths):
    """Read source projections before the old bundle parser discards natural-key conflicts.
    REFPOP y is handled separately: retain every usable TSV row, not last-write-wins.
    Other workbook extractors are the pinned historical parsers; not exact cell locators.
    """
    f=RESOURCES['phenotype_apple_bundle']['files'];stats={}
    rows=ph._vanderzande(paths[f[0]],stats)+ph._crump(paths[f[1]],stats)+ph._peach(paths[f[2]],stats)
    niab,ped=ph._niab(paths[f[3]],stats);rows+=niab;ped+=ph._howard(paths[f[4]],stats)
    ref=[]
    with paths[f[5]].open(encoding='utf-8',newline='') as stream:
        reader=csv.DictReader(stream,delimiter='\t')
        if not reader.fieldnames or not {'genotype','trait','y'}<=set(reader.fieldnames):raise ValueError('REFPOP schema differs')
        for x in reader:
            g,t,v=ph._text(x['genotype']),ph._text(x['trait']),ph._num(x['y'])
            if g and t and v is not None:ref.append((g,'Malus domestica',t,v,None,None,None,None,ph.METHOD_REFPOP,ph.SRC_REFPOP))
    return rows+ref,ped

def natural_key(r):
    return (r[0],r[1],r[2],r[9]) if r[9]==ph.SRC_REFPOP else tuple(r[i] for i in (0,1,2,5,6,7,9))

def observation_kind(r):
    if r[9]==ph.SRC_REFPOP:return 'ESTIMATE_OR_OOF_Y_UNVERIFIED_UNIT'
    if r[9]==ph.SRC_NIAB:return 'SOURCE_LABELLED_BLUP_NOT_INDIVIDUAL_OBSERVATION'
    return 'SOURCE_REPORTED_OBSERVATION_MEASUREMENT_SEMANTICS_UNVERIFIED'

def phenotype_lookup(rows,ped,taxon,source,accession,trait):
    if taxon not in TAXA:raise ValueError('explicit species required')
    for x in (source,accession,trait):exact_token(x)
    buckets=defaultdict(list)
    for r in rows:
        if len(r)!=10:raise ValueError('unexpected actual phenotype schema')
        if (r[1],r[9],r[0],r[2])==(taxon,source,accession,trait):buckets[natural_key(r)].append(r)
    out=[];conflicts=0;unclear=0;total=sum(map(len,buckets.values()))
    for key, group in buckets.items():
        conflict=len({r[3] for r in group})>1
        incomplete=any(v is None for v in key)
        conflicts+=int(conflict and not incomplete);unclear+=int(incomplete)
        flag='CONFLICTING_VALUES' if conflict and not incomplete else 'INCOMPLETE_KEY_POSSIBLE_DISTINCT_OBSERVATIONS' if incomplete else 'REPEATED_PROJECTION' if len(group)>1 else 'SINGLE_PROJECTION'
        for r in group:
            if len(out)<100:out.append({'record':dict(zip(PH_FIELDS,r)),'projection_sha256':digest(list(r)),'group_status':flag,'observation_kind':observation_kind(r),'eligible_for_effect_estimation':False})
    return {'status':'SOURCE_RECORDS_FOUND' if total else 'NO_EXACT_SOURCE_RECORD','records':out,'count':total,'truncated':total>len(out),'conflicting_complete_key_groups':conflicts,'incomplete_key_groups':unclear,'material_identity':'UNKNOWN','trait_equivalence':'UNKNOWN','scientific_effect':'UNKNOWN'}

def phenotype_projection_audit(rows,ped):
    # Reproduce old count convention for comparison only; never drop a record here.
    seen={};refpop=set();legacy=0;dup=0;conflict=0;incomplete=0;ref_values=defaultdict(set)
    for r in rows:
        k=natural_key(r)
        if r[9]==ph.SRC_REFPOP:
            refpop.add(k);ref_values[k].add(r[3]);continue
        if any(x is None for x in k):legacy+=1;incomplete+=1;continue
        if k in seen:dup+=1;conflict+=int(seen[k]!=r[3])
        else:seen[k]=r[3];legacy+=1
    legacy+=len(refpop)
    return {'precollapse_projections':len(rows),'legacy_count_recomputed':legacy,'pedigree_count':len(ped),
            'legacy_duplicate_occurrences':dup,'legacy_conflicting_duplicate_occurrences':conflict,
            'incomplete_key_occurrences':incomplete,'refpop_source_rows':sum(r[9]==ph.SRC_REFPOP for r in rows),
            'refpop_distinct_labels':len(refpop),'refpop_conflicting_label_groups':sum(len(v)>1 for v in ref_values.values()),
            'no_new_rows_dropped':True}

def pedigree_lookup(ped,taxon,source,accession):
    if taxon not in TAXA:raise ValueError('explicit species required')
    exact_token(source);exact_token(accession)
    genus,species=taxon.split(' ',1);hits=[]
    for row in ped:
        if len(row)!=6:raise ValueError('unexpected pedigree schema')
        # Source species may be epithet or full binomial; do not infer absent genus.
        if row[0]==accession and row[1]==genus and row[2] in (species,taxon) and row[5]==source:
            hits.append({'record':dict(zip(PED_FIELDS,row)),'projection_sha256':digest(list(row))})
    return {'status':'SOURCE_PARENT_LABELS_FOUND' if hits else 'NO_EXACT_SOURCE_RECORD','count':len(hits),'records':hits[:100], 'truncated':len(hits)>100,'parent_identity':'UNKNOWN','complete_pedigree':False,'biological_parentage_validated':False}

def run_source(rid,directory,license_record,license_pin,operation,**kwargs):
    paths,proof=source_gate(rid,directory,license_record,license_pin)
    if rid=='expression_apple' and operation=='expression':
        result=expression_lookup(paths,**kwargs)
        result['reference_rows_scanned']=45063 if kwargs['dataset']=='SRR3384922_TPM' else 46558
        result['reference_count_matches']=result['source_rows_scanned']==result['reference_rows_scanned']
    elif rid=='phenotype_apple_bundle' and operation in ('phenotype','catalog','pedigree'):
        rows,ped=phenotype_rows(paths)
        quality=phenotype_projection_audit(rows,ped)
        if quality['legacy_count_recomputed']!=41890 or len(ped)!=995:raise ValueError('source projection count differs from recipe baseline')
        if operation=='phenotype':result=phenotype_lookup(rows,ped,**kwargs)
        elif operation=='pedigree':result=pedigree_lookup(ped,**kwargs)
        else:
            counts=Counter((r[1],r[9],r[2]) for r in rows)
            result={'status':'SOURCE_PROJECTIONS_READ','phenotype_projections':len(rows),'pedigree_projections':len(ped),'groups':[{'species':k[0],'source':k[1],'trait':k[2],'rows':v} for k,v in sorted(counts.items())],'pedigree_groups':[{'genus':k[0],'species':k[1],'source':k[2],'rows':v} for k,v in sorted(Counter((r[1],r[2],r[5]) for r in ped).items(),key=lambda x:str(x[0]))],'scientific_effect':'UNKNOWN'}
        result['projection_audit']=quality
    else:raise ValueError('unsupported local operation')
    _,end=source_gate(rid,directory,license_record,license_pin)
    if proof!=end:raise ValueError('source or permission changed during read')
    return {'proof':proof,'result':result,'host_mount':False,'scientific_acceptance':0,'public_release':'BLOCKED'}
