"""Compile actual published procedure definitions into local review specifications.
Not a production MCP execution spec; no supplied empirical booleans accepted.
"""
from engine.p7b3_linkage import ROOT,PROCS,procedure_plan,digest
import yaml

def compile_spec(pid,ctx):
    plan=procedure_plan(pid,ctx);p=yaml.safe_load((ROOT/'pack_publish/procedures'/PROCS[pid]).read_bytes());states={s['step_id']:s for s in plan['steps']}
    specs=[]
    for s in p['steps']:
        status=states[s['id']]['branch_status'];checks=s.get('check');refs=s.get('evidence',[])
        specs.append({'step_id':s['id'],'step_sha256':digest(s),'label':s.get('label'),'operation_description':s.get('action'),'branch_status':status,'depends_on':s.get('depends_on',[]),'depends_on_any':s.get('depends_on_any',[]),'required_roles':s.get('requires',[]),'produces_definition':s.get('produces',[]),'checkpoint':{'text':checks,'text_sha256':digest(checks),'state':'UNKNOWN','reason':'NO_VERIFIED_EMPIRICAL_CHECKPOINT'},'evidence_source_ids':refs,'failure_conditions_as_defined':s.get('failure',[]),'execution_status':'EXCLUDED_BY_REQUEST_CONTEXT' if status=='EXCLUDED' else 'NOT_EXECUTED'})
    return {'schema':'p7b4-procedure-review-spec-v1','procedure_id':pid,'source_sha256':plan['source_sha256'],'method_id':p.get('method'),'request_context':ctx,'branches':plan['branch_states'],'missing_context':plan['missing_required_context'],'preconditions':plan['preconditions'],'steps':specs,'owner_review_as_defined':p.get('owner_review'),'verification_as_defined':p.get('verification'),'review_status':'DRAFT_NOT_APPROVED','readiness':'UNKNOWN','mcp_execution_spec_installed':False,'experimental_execution':False,'scientifically_authorized':False}
