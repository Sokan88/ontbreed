"""151-entry evidence ledger. Backend probes are not entry execution or host traces."""
import argparse,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
# Explicit mapping of backend probes to relevant entry names; not equivalence.
PROBES={
 'route:/genotype':'genotype','tool:ont_genotype':'genotype','tool:ont_find_gene':'gene','tool:ont_find_marker':'marker','tool:ont_find_qtl':'qtl','tool:ont_find_germplasm':'germplasm','route:/pathways':'pathways','tool:ont_pathways':'pathways','route:/ppi':'ppi','route:/orthologs':'orthologs','route:/trait_terms':'trait_terms','route:/expression':'expression','tool:ont_expression':'expression','route:/phenotype':'phenotype','route:/pedigree':'pedigree'}

def annotate_features(matrix,probes,routes,root=ROOT):
    for e in matrix['features']:
        fid=e['id'];op=PROBES.get(fid)
        if op:e['related_backend_probe']={'operation':op,'status':probes.get(op,{}).get('status','NOT_TESTED'),'entry_execution_implied':False}
        if 'runtime_data_loader' in e.get('missing',[]):
            e['software_dependency']={'id':'runtime_data_loader','source_present':(root/'runtime_data_loader.js').is_file(),'runtime_execution':'NOT_TESTED'}
            e['missing_data_excluding_software']=[k for k in e['missing'] if k!='runtime_data_loader']
        if fid.startswith('research_path:'):
            route=routes.get(fid.split(':',1)[1],{});e['related_source_check']=route.get('status','NOT_TESTED');e['scientific_execution']='NOT_TESTED'
        e['execution']='NOT_TESTED';e['host']='NOT_TESTED'
    return matrix

def plan(root=ROOT):
    fb=json.loads((root/'baseline/feature_baseline.json').read_text(encoding='utf-8'));rb=json.loads((root/'baseline/research_routes_baseline.json').read_text(encoding='utf-8'))
    rows=[]
    for fid in fb['feature_ids']:
        kind=fid.split(':',1)[0]
        need=['exact_input_and_output_hashes','actual_entry_trace','expected_result_and_observed_result','resource_versions_and_permission_purpose']
        if kind in ('route','tool','mcp_tool','page'):need+=['isolated_real_host_identity','host_trace','no_unauthorized_model_transfer']
        if kind in ('research_path','action','procedure','rule','breeding_method'):need+=['scientific_scope_and_evidence','positive_negative_or_data_gap_cases','independent_scientific_review']
        if kind=='page':need+=['actual_browser_render','interaction_trace']
        rows.append({'id':fid,'execution':'NOT_TESTED','evidence_required':need,'related_backend_probe':PROBES.get(fid)})
    return {'status':'PLAN_NOT_EXECUTION','features':rows,'feature_count':len(rows),'route_ids':rb['ids'],'route_count':len(rb['ids']),'frozen_96':'UNCHANGED_NOT_EXECUTED','host_gate':'BLOCKED_FOR_RESTRICTED_CLONES'}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);a=p.parse_args()
    with Path(a.out).open('x',encoding='utf-8') as f:json.dump(plan(),f,ensure_ascii=False,indent=2)
