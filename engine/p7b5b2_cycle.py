"""Bounded scientific cycle. Model proposals are not facts or authority."""
import re
from engine.p7b5b_orchestrator import validate_task, execute
ACTIONS={'CHECK_GENOTYPE','KEEP_SCREEN','RESEARCH_METHOD'}
ID_RE=re.compile(r'(?:10\.\d{4,9}/[A-Za-z0-9._;()/:-]{1,180}|PMID:[0-9]{1,12}|PMC[0-9]{1,12})\Z')

def validate_proposal(p):
    if type(p) is not dict or set(p)!={'action','literature_ids'} or p['action'] not in ACTIONS or type(p['literature_ids']) is not list or len(p['literature_ids'])>8 or any(type(x) is not str or not ID_RE.fullmatch(x) for x in p['literature_ids']) or len(set(p['literature_ids']))!=len(p['literature_ids']):
        raise ValueError('INVALID_MODEL_PROPOSAL')
    return p

def initial(task,grant,runner=execute):
    t=validate_task(task); screen=dict(t,lookup_genotype=False)
    if t['lookup_genotype'] and not grant['genotype_lookup_allowed']:raise PermissionError('GENOTYPE_SCOPE_NOT_APPROVED')
    return runner(screen,grant)

def continue_cycle(task,grant,first,proposal,runner=execute):
    t=validate_task(task);p=validate_proposal(proposal)
    # Verify same source records again; model cannot modify scope/threshold/identity.
    current=initial(t,grant,runner)
    if current!=first:raise ValueError('INITIAL_EVIDENCE_CHANGED')
    if p['action']=='CHECK_GENOTYPE' and t['lookup_genotype'] and current['result']['candidates']:
        joined=runner(dict(t,lookup_genotype=True),grant)
        if {k:v for k,v in joined['result'].items() if k!='genotype_candidate_matching'}!=current['result']:raise ValueError('SCREEN_CHANGED_BEFORE_FOLLOWUP')
        decision='GENOTYPE_LOOKUP_EXECUTED';final=joined
    else:
        final=current
        decision=('NO_CANDIDATES' if not current['result']['candidates'] else 'OUTSIDE_USER_SCOPE' if p['action']=='CHECK_GENOTYPE' else 'MODEL_PROPOSED_NO_ADDITIONAL_LOCAL_OPERATION')
    return {'schema':'ontbreed.b5b2.private-cycle/1','initial':first,'final':final,'followup':decision,
            'external_proposal':p,'literature_status':'UNVERIFIED_PUBLIC_LEADS_NOT_EVIDENCE','scientific_acceptance':0,'identity_asserted':False,'effect_estimated':False,'model_proposal_is_authority':False}

def projection(first):
    """Only permitted after explicit independent derivative-release review; not anonymization."""
    r=first['result']
    if r['status']=='NO_RECORD_IN_EXACT_SCOPE':return {'source_scope_has_records':False,'has_literal_threshold_candidates':False}
    return {'source_scope_has_records':True,'has_literal_threshold_candidates':bool(r['candidates'])}
