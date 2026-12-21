"""Batch 4C1: allowlisted historical-run aggregate projection; no private host mount."""
from collections import Counter
from pathlib import Path
import hashlib,json
from engine.p7b3_linkage import GRAPH_PIN,SEEDS,PROCS,read_pinned,digest
from engine.action_registry import ACTIONS
from engine.p7b4_review_contracts import REQUIREMENTS

SUMMARY_PIN='c6dcd20f2510271682ffb361cc99c84bb831306ad67a2eee7f36c7af8b8694c2'
CLIENT_PIN='91ce08f9b632183beb8c89719cbb6a75ab03f90de390e3f03122e235326e4516'
STATES=('SUPPORTED','UNKNOWN')
FRONTIER=('REVIEW_FRONTIER','WAITING_ON_DEPENDENCIES','UNRESOLVED','EXCLUDED')

def number(x):
    if type(x) is not int or x<0 or x>10000:raise ValueError('invalid aggregate count')
    return x

def countmap(m,allowed):
    if not isinstance(m,dict) or not set(m)<=set(allowed):raise ValueError('unexpected count-map keys')
    return {k:number(m.get(k,0)) for k in allowed}

def projection(summary,graph):
    """Only known enums and numeric aggregates cross into the candidate renderer.
    Never accepts private payloads. The entrypoint independently pins both input files.
    """
    flags={'schema':'rc29-p7b-batch4b-run-v1','status':'PARTIAL_OR_BLOCKED','public_release':'BLOCKED','external_model_transfer':'BLOCKED','production_migration':False,'authoritative_release':False,'full_scientific_acceptance':0,'host':'NOT_TESTED','frozen96':'NOT_TESTED','history_verified':7,'active_resources_verified':30,'prior_aggregate_replay_complete':True,'source_unchanged':True,'history_unchanged_and_authorized_at_end':True,'check_count':57,'requirement_count':133,'run_completed':True}
    if any(type(summary.get(k)) is not type(v) or summary[k]!=v for k,v in flags.items()):raise ValueError('unexpected accepted run status')
    rs=summary['routes'];history=graph['routes'];rt={r['route_id']:r for r in rs};ht={r['id']:r for r in history}
    if len(rs)!=19 or len(history)!=19 or set(rt)!=set(SEEDS) or set(ht)!=set(SEEDS):raise ValueError('route coverage mismatch')
    if len({r['title'] for r in history})!=19 or any(not isinstance(r['title'],str) or not r['title'].strip() or len(r['title'])>160 for r in history):raise ValueError('route title mapping invalid')
    routes=[]
    for rid in SEEDS:
        r=rt[rid];h=ht[rid];checks=REQUIREMENTS[rid];n=sum(map(len,checks))
        if r['status']!='EXECUTED' or r['prior_aggregate_replay'] is not True or r['full_application_judgment']!='UNKNOWN' or number(r['check_count'])!=len(checks) or number(r['requirement_count'])!=n or r['reviewed_context_links']!=0 or r['attested_requirement_states'] or r['scoped_conjunctions'] or r['invalid_context_bindings']!=0 or r['rejected_unverified_context_targets']!=0:raise ValueError('unexpected route state')
        a=countmap(r['audit_states'],STATES);p=countmap(r['positional_tasks'],STATES);c=countmap(r['context_states'],('REVIEW_REQUIRED',));f=countmap(r['annotation_failure_reasons'],('ANNOTATION_ROW_NONUNIQUE',));passport=countmap(r['passport_calls'],STATES)
        if p['UNKNOWN'] or a['UNKNOWN']!=c['REVIEW_REQUIRED']+f['ANNOTATION_ROW_NONUNIQUE'] or number(r['annotation_failures'])!=f['ANNOTATION_ROW_NONUNIQUE']:raise ValueError('route audit arithmetic mismatch')
        # Titles are the existing locally pinned navigation labels, not raw graph/paragraph records.
        routes.append({'id':rid,'title':h['title'],'supported':a['SUPPORTED'],'unknown':a['UNKNOWN'],'position_supported':p['SUPPORTED'],'annotation_children_occurrences':number(r['verified_annotation_children']),'context_review_required':c['REVIEW_REQUIRED'],'nonunique_annotations':f['ANNOTATION_ROW_NONUNIQUE'],'passport_supported':passport['SUPPORTED'],'checks':len(checks),'requirements':n,'bounded_source_requirements':number(r['bounded_source_requirement_count']),'judgment':'UNKNOWN'})
    totals={k:sum(r[k] for r in routes) for k in ('supported','unknown','position_supported','context_review_required','nonunique_annotations','checks','requirements','bounded_source_requirements')}
    if totals!={'supported':273,'unknown':218,'position_supported':11,'context_review_required':210,'nonunique_annotations':8,'checks':57,'requirements':133,'bounded_source_requirements':1}:raise ValueError('global aggregate mismatch')
    aa=summary['actions'];by={x['action_id']:x for x in aa}
    if len(aa)!=14 or set(by)!=set(ACTIONS):raise ValueError('action coverage mismatch')
    actions=[]
    for aid in sorted(ACTIONS):
        x=by[aid];j=x['judgment'];conditions=x['conditions']
        if x['status']!='EXECUTED' or j not in STATES or not isinstance(conditions,dict) or any(not isinstance(k,str) or not k.isidentifier() or len(k)>80 or v not in ('SUPPORTED','REFUTED','CONFLICTED','UNKNOWN') for k,v in conditions.items()):raise ValueError('unexpected action state')
        if not isinstance(x['unresolved'],list) or not set(x['unresolved'])<=set(conditions):raise ValueError('invalid unresolved list')
        # Condition names come from frozen action definitions / the pinned report. No values or evidence.
        actions.append({'id':aid,'judgment':j,'conditions':[{ 'id':k,'state':conditions[k]} for k in sorted(conditions)],'unresolved':len(x['unresolved'])})
    if Counter(x['judgment'] for x in actions)!={'SUPPORTED':1,'UNKNOWN':13}:raise ValueError('action count mismatch')
    pp=summary['procedures'];by={x['procedure_id']:x for x in pp};procs=[]
    if len(pp)!=3 or set(by)!=set(PROCS):raise ValueError('procedure coverage mismatch')
    for pid in PROCS:
        x=by[pid];st=countmap(x['step_statuses'],FRONTIER)
        if x['readiness']!='UNKNOWN' or x['execution']!='NOT_EXECUTED' or x['mcp_execution_spec_installed'] is not False:raise ValueError('procedure execution state mismatch')
        procs.append({'id':pid,'states':st,'steps':sum(st.values())})
    if sum(x['steps'] for x in procs)!=23:raise ValueError('procedure step count mismatch')
    return {'schema':'p7b4c-aggregate-preview-v1','summary_sha256':SUMMARY_PIN,'graph_sha256':GRAPH_PIN,'routes':routes,'totals':totals,'actions':actions,'procedures':procs,'live_execution':False,'scientific_acceptance':0,'private_overlay_mounted':False,'external_model_transfer':'BLOCKED','public_release':'BLOCKED'}

def load_projection(summary_path,graph_path):
    return projection(read_pinned(summary_path,SUMMARY_PIN,128*1024),read_pinned(graph_path,GRAPH_PIN,2*1024*1024))

def replace_once(raw,old,new):
    if raw.count(old)!=1:raise ValueError('client patch anchor not unique')
    return raw.replace(old,new,1)

def render_client(client_path,template_path,data):
    raw=Path(client_path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=CLIENT_PIN:raise ValueError('client baseline mismatch; do not overwrite')
    template=Path(template_path).read_text(encoding='utf-8')
    # JSON is a JavaScript literal, not HTML or a script tag. Escape line separators too.
    block=replace_once(template,'/*__P7B4C_DATA__*/',json.dumps(data,ensure_ascii=True,separators=(',',':'),sort_keys=True))
    # preserve existing line endings outside additions; candidate is generated only from exact base.
    s=raw.decode('utf-8');nl='\r\n' if b'\r\n' in raw else '\n'
    s=replace_once(s,"    const NAV = [",block.replace('\n',nl)+nl+"    const NAV = ["+nl+"      { id: 'p7b4c', zh: '科研证据（预览）', en: 'Evidence Preview', icon: '◇' },")
    s=replace_once(s,"      else if (view === 'scigraph') center = h(BreedingEmbed, { meta, openDrawer, askAgent });","      else if (view === 'p7b4c') center = h(P7B4CPreview, null);"+nl+"      else if (view === 'scigraph') center = h(BreedingEmbed, { meta, openDrawer, askAgent });")
    return s.encode('utf-8')
