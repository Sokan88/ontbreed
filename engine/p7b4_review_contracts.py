"""Reviewer worklist decomposition of the frozen 57 application checks.
Requirements are proposed review prompts, not changes to the frozen check text.
A machine-verified source predicate never automatically completes a compound check.
"""
from engine.p7b3_linkage import load,digest,SEEDS
# Each entry follows the original three check texts in order.
REQUIREMENTS={
'acid':[['TA measurement definition','malate assay definition','separate record types'],['Ma locus identity','CAPS1455 marker identity','production assembly and gene ID mapping'],['same material and developmental stage','paired genotype and fruit observations','effect and counterexamples']],
'firm':[['puncture/compression measurement definition','unit','storage time'],['apple PG1 identity and population','strawberry PG1-6A1 identity and population'],['experimental intervention evidence','target-population breeding utility kept separate']],
'sugar':[['sucrose/fructose/glucose/sorbitol concentrations','SSC kept separate'],['pear association scope','apple source-sink experiment scope'],['target family','paired genotype and sugar measurements']],
'color':[['color measurement','anthocyanin quantification','tissue'],['plum bud sport scope','apple expression scope','strawberry allele scope'],['material identity','light and maturity','target marker utility']],
'nutrition':[['dose','year','treatment and control'],['photosynthesis variables','sugar/acidity and biochemical variables'],['cross-genotype design','genotype-by-treatment analysis']],
'aroma':[['Fenghuayulu/Achutao material identity'],['gamma-decalactone measurement','full volatile spectrum kept separate'],['target population','paired genotype and aroma measurements']],
'pear':[['stone cell content/size','lignin measurement'],['PbrMADS1 identity','PbrMYB169 identity','target material'],['silencing experiment scope','separate sensory and marker utility evidence']],
'scab':[['germplasm identity','Rvi locus','marker identity'],['pathogen isolate','inoculation and field assessment'],['resistance breakdown','gene pyramiding','quality background']],
'fire':[['LIFT donor identity','advanced selection identity'],['resistance gene evidence','heterologous experiment scope','rootstock association scope'],['target population resistance phenotype','fruit weight','marker utility']],
'cold':[['4 C, water deficit, combined stress','observation stage'],['cold tolerance','freezing tolerance','dormancy/chilling requirement distinction'],['target material environmental adaptation measurements','genetic effect']],
'dormancy':[['chilling model','chilling units'],['peach PpDAM6 scope','apple MdDAM4 scope'],['phenology phenotype','population','target environment marker evidence']],
'root':[['rootstock/scion identity','age','cultivation environment'],['Dw1 and MdARF3 identity','assembly','actual study population'],['combination performance','lateral-root mechanism breeding utility']],
'crack':[['cracking definition','rainfall/water immersion','maturity'],['cherry ex vivo scope','apple field intervention scope'],['genetic resistance evidence','treatment effect kept separate']],
'fertility':[['parent accession identity','S alleles','ploidy'],['flowering overlap','pollen viability','species-specific compatibility'],['target material compatibility testing']],
'seedless':[['seed traces/seed weight','population'],['VviAGL11 marker and allele identity','source study'],['target family marker utility','background differences']],
'size':[['weight, length, width, shape index definitions'],['REFPOP marker','assembly','candidate ID','local annotation'],['OFP naming conflict','original source and genome version']],
'chandler':[['PI 660777 exact accession record'],['parent name vs inventory/sample identity'],['same variable and comparable trials','mechanism gaps']],
'peachdata':[['PI 673774 vs inventory ID','trial','original variable'],['TA units','BRIX definition','sample and year'],['genetic mapping vs accession material identity']],
'mab':[['target family','marker','screened count','observed phenotype and controls'],['predicted quality vs screening condition vs harvest measurement'],['apple resistance pyramiding scope','peach D locus scope']]}

def enrich(rid,checks,overlay,audits,extensions):
    d=load('breeding_runtime/route_dossiers.json')[rid]
    if set(REQUIREMENTS)!=set(SEEDS) or len(checks)!=len(d['application_checks']) or len(checks)!=len(REQUIREMENTS[rid]):raise ValueError('review requirements mismatch')
    by={v['edge_id']:v for v in audits};ns={n['id']:n for n in overlay['nodes']}
    findings=[]
    for e in overlay['links']:
        v=by[e['id']]
        if v['bounded_verdict']=='SUPPORTED':findings.append({'edge_id':e['id'],'predicate':e['predicate'],'level':v['level'],'reason':v['reason'],'status':'SUPPORTED_BOUNDED_ONLY'})
    for i,c in enumerate(checks):
        if c['check_sha256']!=digest(d['application_checks'][i]):raise ValueError('frozen check mismatch')
        c['proposed_review_requirements']=[{'requirement':r,'state':'UNKNOWN','reason':'NO_EXACT_SCOPED_BINDING_TO_REQUIREMENT'} for r in REQUIREMENTS[rid][i]]
        c['route_level_bounded_findings_unassigned']=findings
        c['scope_warning']='Not evidence of the whole check; reviewer must bind exact proposition and scope.'
    # Explicit narrow accession finding, tied to the actual exact check wording.
    if rid=='chandler':
        ids=[e['id'] for e in overlay['links'] if e['predicate']=='exact_passport_label_candidate' and by[e['id']]['bounded_verdict']=='SUPPORTED']
        if ids:checks[0]['limited_finding']={'state':'SUPPORTED','scope':'Exact PI 660777 source passport label exists, no cross-source identity','edge_ids':ids,'check_completion':'NOT_ESTABLISHED'}
    if rid=='peachdata':
        ids=[e['id'] for e in overlay['links'] if e['predicate']=='exact_passport_label_candidate' and by[e['id']]['bounded_verdict']=='SUPPORTED']
        if ids:checks[0]['limited_finding']={'state':'SUPPORTED','scope':'Exact PI 673774 source passport label exists; inventory, trial and variable not established','edge_ids':ids,'check_completion':'NOT_ESTABLISHED'}
    return checks
