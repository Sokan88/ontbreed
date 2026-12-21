"""T01 hybrid dispatch: local computation and next-step decisions, no model or host I/O.
The host receives lifecycle state only; this module's return is private.
"""
import math
from engine.p7b5_tasks import FIELDS, run_local

TASK='T01_SOURCE_SCOPED_MATERIAL_SCREEN'
SPECIES={'Malus domestica','Prunus avium','Prunus persica'}

def validate_task(t):
    if type(t) is not dict or set(t)!={'task','scope','direction','threshold','lookup_genotype'} or t['task']!=TASK:
        raise ValueError('INVALID_TASK_SCHEMA')
    s=t['scope']
    if not isinstance(s,list) or len(s)!=len(FIELDS) or s[0] not in SPECIES or any(type(s[i]) is not str or not s[i].strip() for i in (1,2)):
        raise ValueError('EXACT_SOURCE_SCOPE_REQUIRED')
    for v in s:
        if v is None:continue
        if type(v) is str and 0<len(v)<=512 and not any(ord(c)<32 for c in v):continue
        if type(v) in (int,float) and math.isfinite(v) and abs(v)<=1e15:continue
        raise ValueError('INVALID_SCOPE_VALUE')
    if t['direction'] not in ('at_most','at_least') or type(t['threshold']) not in (int,float) or not math.isfinite(t['threshold']) or abs(t['threshold'])>1e15 or type(t['lookup_genotype']) is not bool:
        raise ValueError('INVALID_TASK_CONDITIONS')
    return t

def next_steps(result, lookup):
    """Bounded decision from actual output, NOT an identity/effect or parent assertion."""
    candidates=result['candidates']
    if result.get('status')=='NO_RECORD_IN_EXACT_SCOPE':
        return {'state':'NO_RECORD_IN_EXACT_SCOPE','next_action':'VERIFY_SOURCE_SCOPE','reason':'No observed record matched the exact eight-field scope.'}
    if not candidates:
        return {'state':'NO_SOURCE_THRESHOLD_CANDIDATES','next_action':'REVIEW_TARGET_AND_EXCLUSIONS','reason':'No unique source observation meets the specified threshold. No relaxation is automatic.'}
    if not lookup:
        return {'state':'SOURCE_CANDIDATES_FOUND','next_action':'REQUEST_GENOTYPE_ROSTER_CHECK','reason':'Genotype lookup was not requested; no claim about availability.'}
    matches=result.get('genotype_candidate_matching',[])
    if not matches:
        return {'state':'NO_REGISTERED_GENOTYPE_DATASET_FOR_SCOPE','next_action':'INVESTIGATE_SOURCE_PROVENANCE','reason':'No eligible genotype dataset was returned for this source.'}
    # A material may be represented in more than one dataset. Do not pool groups or count biological identities.
    by_dataset=[]
    for m in matches:
        statuses=m.get('candidate_matches',{})
        n=sum(statuses.get(x['accession'])=='EXACT_SOURCE_LABEL_CANDIDATE' for x in candidates)
        by_dataset.append({'dataset':m['dataset'],'exact_source_label_candidate_count':n,'identity_asserted':False})
    if not any(x['exact_source_label_candidate_count'] for x in by_dataset):
        return {'state':'NO_EXACT_GENOTYPE_LABEL_FOR_SELECTED_MATERIALS','next_action':'RESOLVE_SAMPLE_PROVENANCE','datasets':by_dataset}
    return {'state':'GENOTYPE_LABEL_CANDIDATES_REQUIRE_REVIEW','next_action':'VERIFY_SAMPLE_IDENTITY_AND_MEASUREMENT_SEMANTICS','datasets':by_dataset,'effect_estimation_allowed':False}

def checked_result(result):
    if not isinstance(result,dict) or result.get('task')!=TASK or result.get('scientific_acceptance')!=0 or result.get('host_mount') is not False or result.get('external_model_transfer')!='BLOCKED' or not isinstance(result.get('candidates'),list):
        raise ValueError('UNEXPECTED_LOCAL_RESULT_CONTRACT')
    return result

def execute(task,grant,runner=run_local):
    t=validate_task(task)
    if t['lookup_genotype'] and not grant.get('genotype_lookup_allowed'):
        raise PermissionError('GENOTYPE_LOCAL_DISPATCH_NOT_APPROVED')
    args=(grant['phenotype_source'],grant['phenotype_license'],grant['phenotype_pin'])
    kwargs=dict(scope=t['scope'],direction=t['direction'],threshold=t['threshold'])
    # Real data changes the plan: no genotype scan if no source candidate.
    result=checked_result(runner(*args,**kwargs,db=None))
    trace=[{'operation':'T01_SOURCE_SCREEN','executed':True}]
    if t['lookup_genotype'] and result['candidates']:
        joined=checked_result(runner(*args,**kwargs,db=grant['db']))
        # Re-read through the original permission and integrity gates; no stale screen accepted.
        if {k:v for k,v in joined.items() if k!='genotype_candidate_matching'}!=result or 'genotype_candidate_matching' not in joined:
            raise ValueError('SOURCE_SCREEN_CHANGED_OR_JOIN_RESULT_MISSING')
        result=joined
        trace.append({'operation':'GENOTYPE_SOURCE_LABEL_LOOKUP','executed':True})
    else:
        trace.append({'operation':'GENOTYPE_SOURCE_LABEL_LOOKUP','executed':False,'reason':'NO_CANDIDATES' if not result['candidates'] else 'NOT_REQUESTED'})
    return {'schema':'ontbreed.b5b.private-task-result/1','task':TASK,'result':result,'execution_trace':trace,'decision':next_steps(result,t['lookup_genotype']),
            'boundary':{'source_record_screening_only':True,'scientific_acceptance':0,'material_identity':'UNKNOWN','parent_recommendation':'UNKNOWN','effect_estimation_allowed':False,'external_model_transfer':'DENY','host_mount':False,'public_release':'BLOCKED'}}
