"""Source-scoped scientific operations over verified REFPOP resources.
No cross-database identity, reference-assembly inference, genetic effect, or parent ranking.
"""
import contextlib, hashlib, json, re, sqlite3, statistics
from resource_manager.parsers_refpop_plink import SAMPLE,MARKER,STRIDE,decode_block
from engine.rules import cond,SUPPORTED,UNKNOWN
from pathlib import Path
DOI='10.5281/zenodo.14191209'
NS='REFPOP:14191209:'
CODES=('A1_A1','MISSING','A1_A2','A2_A2')
PAPER='10.1093/hr/uhae319'

def trait_concepts():
    # Reuse actual frozen original concepts, not duplicate terms or rename them.
    kb=Path(__file__).resolve().parents[1]/'pack_publish/kb/traits.jsonl'
    records={r['id']:r for r in (json.loads(line) for line in kb.read_text(encoding='utf-8').splitlines() if line.strip())}
    out=[]
    for key,field,unit,note in [('trait:fruit-ssc','Sugar','°Brix','SSC construct; no cross-protocol numerical equivalence'),('trait:fruit-ta','Acidity','g/L','TA construct; acid-equivalent basis not established by this source, no conversion or cross-protocol numerical equivalence')]:
        r=records[key];out.append({'concept_id':key,'label':r['label_zh'],'source_column':field,'source_unit':unit,'relation':'source_trait_concept_reference','evidence':{'doi':PAPER,'section':'Materials and methods / Phenotyping','file':'Pheno_raw.xlsx','column':field},'scope_note':note,'identity_or_comparability_asserted':False})
    return out

def connect(db):return contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True))
def require(v,msg):
    if not v:raise ValueError(msg)
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def sample_ids(db):
    with connect(db) as c:return dict(c.execute(f'SELECT iid,sample_index FROM {SAMPLE}'))
def identity(pheno,geno):
    with connect(pheno) as c:labels={x[0] for x in c.execute('SELECT DISTINCT genotype FROM dc_zenodo_pheno')}
    ids=set(sample_ids(geno));return {'phenotype_source_labels':len(labels),'fam_samples':len(ids),'exact_source_label_matches':len(labels&ids),'phenotype_only_labels':sorted(labels-ids),'fam_only_labels':sorted(ids-labels),'link_predicate':'exact_source_label_match','material_identity':'UNKNOWN_OUTSIDE_SOURCE','cross_database_sameAs':False,'source_doi':DOI}
def annotate(screen,geno):
    ids=sample_ids(geno);n=0
    for r in screen['candidates']:
        i=ids.get(r['genotype_source_id']);n+=i is not None
        r['genotype_link']={'status':'EXACT_SOURCE_LABEL_MATCH' if i is not None else 'NO_FAM_LABEL_MATCH','sample_index':i,'evidence':'same dataset Pheno_raw.xlsx Genotype and SNPs_final_2022.fam IID; no biological identity assertion'}
    screen['genotype_coverage']={'exact_source_label_matches':n,'without_fam_label':len(screen['candidates'])-n}
    screen['rule_states']['marker_genotype_availability']='SOURCE_SAMPLE_LINKS_AVAILABLE_NOT_MARKER_EFFECT'
    screen['rule_states']['assembly_compatibility']='UNKNOWN';screen['rule_states']['marker_utility']='UNKNOWN';screen['trait_concepts']=trait_concepts()
    return screen

def lookup_marker(geno,marker):
    require(isinstance(marker,str) and re.fullmatch(r'AX-[0-9]{1,30}',marker),'INVALID_MARKER_ID')
    with connect(geno) as c:r=c.execute(f'SELECT marker_index,chromosome,marker_id,cm,bp,a1,a2 FROM {MARKER} WHERE marker_id=?',(marker,)).fetchone()
    require(r is not None,'MARKER_NOT_IN_PINNED_SOURCE')
    return dict(zip(('marker_index','chromosome','marker_id','cm','bp','a1','a2'),r))
def marker_examples(geno):
    with connect(geno) as c:return [dict(zip(('chromosome','marker_id','bp'),r)) for r in c.execute(f'SELECT m.chromosome,m.marker_id,m.bp FROM {MARKER} m JOIN (SELECT chromosome,min(marker_index) i FROM {MARKER} GROUP BY chromosome) x ON m.marker_index=x.i ORDER BY m.chromosome')]
def marker_block(bed,index):
    with bed.open('rb') as f:
        require(f.read(3)==b'\x6c\x1b\x01','INVALID_BED_HEADER');f.seek(3+index*STRIDE);block=f.read(STRIDE)
    require(len(block)==STRIDE,'TRUNCATED_BED_BLOCK');return block

def genotype_evidence(row,marker,block,ids):
    gid=row['genotype_source_id'];i=ids.get(gid);m=marker['marker_index']
    if i is None:return {'source_label':gid,'status':'NO_FAM_LABEL_MATCH','call':None,'material_identity':'UNKNOWN_OUTSIDE_SOURCE'}
    code=decode_block(block,i);a1,a2=marker['a1'],marker['a2']
    return {'source_label':gid,'status':'IMPUTED_MISSING_CALL' if code==1 else 'IMPUTED_CALL_PRESENT','call':CODES[code],'alleles':[(a1,a1),None,(a1,a2),(a2,a2)][code],'a1_copy_count':(2,None,1,0)[code],'source_locator':{'fam_line':i+1,'bim_line':m+1,'bed_byte_offset_zero_based':3+m*STRIDE+i//4,'bed_two_bit_offset':2*(i%4)},'material_identity':'UNKNOWN_OUTSIDE_SOURCE'}
def marker_profile(screen,geno,bed,marker_id):
    marker=lookup_marker(geno,marker_id);block=marker_block(bed,marker['marker_index']);ids=sample_ids(geno)
    groups={k:[] for k in (*CODES,'NO_FAM_LABEL_MATCH')};calls=[]
    for row in screen['candidates']:
        call=genotype_evidence(row,marker,block,ids);call['ssc_mean_brix']=row['ssc_mean_brix'];call['n_ssc_trees']=row['n_ssc_trees'];calls.append(call)
        groups[call['call'] or 'NO_FAM_LABEL_MATCH'].append(row['ssc_mean_brix'])
    counts={k:{'n_source_labels':len(v),'mean_of_material_ssc_means_brix':statistics.mean(v) if v else None} for k,v in groups.items()}
    scope=screen['scope'];ev=cond(SUPPORTED if any(x['status']=='IMPUTED_CALL_PRESENT' for x in calls) else UNKNOWN,'verified_database_record',scope,{'matched_labels_with_calls':sum(x['status']=='IMPUTED_CALL_PRESENT' for x in calls)},'Observed source label links and imputed calls only')
    return {'task':'REFPOP_SCOPED_MARKER_PROFILE','marker':{**marker,'assembly':'UNRESOLVED_FOR_CROSS_RESOURCE_JOIN','allele_semantics':'BIM A1/A2, not proven reference/risk/favorable allele'},'scope':scope,'threshold_brix':screen['threshold_brix'],'direction':screen['direction'],'min_observed_trees':screen['min_observed_trees'],'total_candidates':len(calls),'calls':calls,'genotype_groups':counts,'conditions':{'marker_record_availability':ev,'material_identity':cond(UNKNOWN,'verified_database_record','outside_source',note='Exact source-label match is not sameAs'),'marker_utility':cond(UNKNOWN,'verified_database_record',scope,note='No association test or effect estimate'),'assembly_compatibility':cond(UNKNOWN,'verified_database_record','cross_resource',note='No reviewed coordinate bridge'),'causality':cond(UNKNOWN,'verified_database_record',scope,note='Descriptive only')},'scientific_acceptance':0,'trait_concepts':trait_concepts(),'method':'Imputed PLINK calls for the actual SSC-selected source labels; descriptive group means after selection, not GWAS, effects, or independent validation.'}

def material_history(pheno,geno,label):
    require(isinstance(label,str) and 0<len(label)<=128 and not any(ord(c)<32 for c in label),'INVALID_SOURCE_LABEL')
    with connect(pheno) as c:
        rows=c.execute('SELECT source_row,country,year,management,environment,orchard_row,position,ssc,acidity,firmness FROM dc_zenodo_pheno WHERE genotype=? ORDER BY country,year,management,source_row',(label,)).fetchall()
    require(rows,'SOURCE_LABEL_NOT_PRESENT');groups={}
    for r in rows:groups.setdefault(r[1:4],[]).append(r)
    weather=[];soil=[]
    with connect(pheno) as c:
        for co,y in sorted({(r[1],r[2]) for r in rows}):
            stat=c.execute('SELECT count(*),count(temperature),avg(temperature),count(humidity),avg(humidity),count(radiation),avg(radiation) FROM dc_zenodo_weather WHERE country=? AND timestamp>=? AND timestamp<?',(co,f'{y}-01-01',f'{y+1}-01-01')).fetchone()
            weather.append({'country':co,'year':y,**dict(zip(('n_rows','n_temperature','mean_temperature','n_humidity','mean_humidity','n_radiation','mean_radiation'),stat))})
        for co in sorted({r[1] for r in rows}):
            rr=c.execute('SELECT source_row,layer,variable,value FROM dc_zenodo_soil WHERE country=? ORDER BY source_row',(co,)).fetchall()
            soil.append({'country':co,'records':[dict(zip(('source_row','layer','variable','value'),x)) for x in rr]})
    out=[]
    for (co,y,m),rr in groups.items():
        vals=[x[7] for x in rr if x[7] is not None];out.append({'country':co,'year':y,'management':m,'n_rows':len(rr),'n_ssc':len(vals),'ssc_mean_brix':statistics.mean(vals) if vals else None,'source_rows':[x[0] for x in rr]})
    idx=sample_ids(geno).get(label)
    return {'task':'REFPOP_SOURCE_MATERIAL_HISTORY','source_label':label,'sample_index':idx,'link_status':'EXACT_SOURCE_LABEL_MATCH' if idx is not None else 'NO_FAM_LABEL_MATCH','scopes':out,'trait_concepts':trait_concepts(),'environment_contexts':{'weather_calendar_year':weather,'soil_country_context':soil,'semantic_status':'location context only, soil sampled 2016 according to paper; no tree-level environmental assignment'},'observations':[dict(zip(('source_row','country','year','management','environment','orchard_row','position','ssc','acidity','firmness_source_units'),r)) for r in rows],'method':'Separate descriptive strata; no pooled stability estimate, no imputation or cross-scope causal comparison.','scientific_acceptance':0}

def object_graph(history,marker=None,call=None):
    """Additive runtime data projection. Namespaced objects never overwrite historical facts."""
    label=history['source_label'];mid=NS+'material:'+label;dataset=NS+'dataset';nodes=[{'id':dataset,'type':'Dataset','label':'REFPOP 14191209','source':DOI},{'id':mid,'type':'StudyMaterialSourceLabel','label':label}];links=[{'source':mid,'target':dataset,'predicate':'recorded_in_source','evidence':DOI,'semantic_status':'source_record'}]
    for s in history['scopes']:
        sid=NS+'scope:'+s['country']+':'+str(s['year'])+':'+s['management'];nodes.append({'id':sid,'type':'ObservationScope','label':s['country']+' '+str(s['year'])+' management '+s['management'],'ssc_mean_brix':s['ssc_mean_brix'],'n_ssc':s['n_ssc']});links.append({'source':mid,'target':sid,'predicate':'has_source_observations_in_scope','evidence':{'file':'Pheno_raw.xlsx','rows':s['source_rows']},'semantic_status':'source_observation'})
    for t in history['trait_concepts']:
        nodes.append({'id':t['concept_id'],'type':'ExistingTraitConcept','label':t['label'],'source_column':t['source_column'],'source_unit':t['source_unit']})
        links.append({'source':dataset,'target':t['concept_id'],'predicate':t['relation'],'evidence':t['evidence'],'semantic_status':t['scope_note']})
    for w in history['environment_contexts']['weather_calendar_year']:
        if not w['n_rows']:continue
        wid=NS+'weather:'+w['country']+':'+str(w['year']);nodes.append({'id':wid,'type':'WeatherContext','label':'气象 '+w['country']+' '+str(w['year']),**w})
        for s in history['scopes']:
            if (s['country'],s['year'])==(w['country'],w['year']):links.append({'source':NS+'scope:'+s['country']+':'+str(s['year'])+':'+s['management'],'target':wid,'predicate':'has_location_calendar_year_weather_context','evidence':{'file':'Weather_raw.xlsx','country':w['country'],'calendar_year':w['year'],'matched_rows':w['n_rows']},'semantic_status':'site_year_context_not_causal'})
    for soil in history['environment_contexts']['soil_country_context']:
        if not soil['records']:continue
        sid=NS+'soil:'+soil['country'];nodes.append({'id':sid,'type':'SoilContext','label':'土壤 '+soil['country'],'n_records':len(soil['records'])})
        for s in history['scopes']:
            if s['country']==soil['country']:links.append({'source':NS+'scope:'+s['country']+':'+str(s['year'])+':'+s['management'],'target':sid,'predicate':'has_location_soil_context','evidence':{'file':'Soil_raw.xlsx','rows':[r['source_row'] for r in soil['records']]},'semantic_status':'site_context_not_tree_assignment_or_causal'})
    if history['sample_index'] is not None:
        sample=NS+'fam:'+label;nodes.append({'id':sample,'type':'ImputedGenotypeSample','label':label});links.append({'source':mid,'target':sample,'predicate':'exact_source_label_match','evidence':{'file':'SNPs_final_2022.fam','line':history['sample_index']+1},'semantic_status':'source_identifier_not_sameAs'})
        if marker and call and call.get('call') is not None:
            mark=NS+'marker:'+marker['marker_id'];nodes.append({'id':mark,'type':'SourceMarker','label':marker['marker_id'],'chromosome':marker['chromosome'],'bp':marker['bp'],'assembly':'UNKNOWN'});links.append({'source':sample,'target':mark,'predicate':'has_imputed_call_at_marker','evidence':call['source_locator'],'call':call['call'],'semantic_status':'imputed_call_not_effect'})
    return {'schema':'ontbreed.refpop.runtime-object-graph/1','nodes':nodes,'links':links,'source_doi':DOI,'persistent_fact_graph_modified':False,'scientific_acceptance':0}
