#!/usr/bin/env python3
"""Read only an explicitly permitted, exact local job. Never a model tool.
A separate display authorization is required; invocation alone is not display permission.
"""
import os,sys,json,hashlib,re,datetime,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.rc29_patch7b_batch5b_worker import read_grant,path_checked

MAX=64*1024*1024
ID=re.compile(r'[a-f0-9]{32}\Z'); SHA=re.compile(r'[a-f0-9]{64}\Z')
FIELDS=('species','source','trait','unit','year','treatment','replicate','method')

def digest(raw):return hashlib.sha256(raw).hexdigest()
def read_pinned(path,pin,limit=32768):
    if not SHA.fullmatch(pin or ''):raise PermissionError('PIN_REQUIRED')
    p=path_checked(path,'file')
    if p.stat().st_size>limit:raise PermissionError('FILE_LIMIT')
    raw=p.read_bytes()
    if len(raw)>limit or digest(raw)!=pin:raise PermissionError('PIN_MISMATCH')
    return json.loads(raw.decode('utf-8-sig'))
def display_policy(env,gpin):
    p=read_pinned(env.get('ONTBREED_LIVE_DISPLAY_CONFIG',''),env.get('ONTBREED_LIVE_DISPLAY_SHA256',''))
    fixed={'schema':'ontbreed.product-live.local-display/1','enabled':True,'local_grant_sha256':gpin,'destination':'AUTHENTICATED_LOCAL_OPERATOR_UI_ONLY','local_ui_display_rights_reviewed':True,'service_provision':'DENY','redistribute':'DENY','external_model_transfer':'DENY'}
    if set(p)!=set(fixed)|{'approved_by','approval_ref','source_terms_ref','expires_at'} or any(type(p.get(k)) is not type(v) or p[k]!=v for k,v in fixed.items()):raise PermissionError('DISPLAY_SCOPE_REQUIRED')
    if any(not isinstance(p[k],str) or not p[k].strip() or len(p[k])>4096 for k in ('approved_by','approval_ref','source_terms_ref')):raise PermissionError('DISPLAY_REVIEW_REQUIRED')
    if any(x in json.dumps(p,ensure_ascii=False).upper() for x in ('TEST_ONLY','NOT_LEGAL_CLEARANCE','SYNTHETIC','FIXTURE')):raise PermissionError('TEST_DISPLAY_RECORD_FORBIDDEN')
    expiry=datetime.datetime.fromisoformat(p['expires_at'].replace('Z','+00:00'))
    if expiry.tzinfo is None or expiry<=datetime.datetime.now(datetime.timezone.utc):raise PermissionError('DISPLAY_EXPIRED')
    return p

def context(env):
    gp=env.get('ONTBREED_B5B_LOCAL_CONFIG_SHA256','');g=read_grant(env.get('ONTBREED_B5B_LOCAL_CONFIG',''),gp);p=display_policy(env,gp)
    # Revalidate the original permission and exact raw source, not just the display attestation.
    from engine.p7b4c2_sources import source_gate
    _,proof=source_gate('phenotype_apple_bundle',g['phenotype_source'],g['phenotype_license'],g['phenotype_pin'])
    return g,p,proof

def text(v):
    if not isinstance(v,str) or len(v)>4096:raise ValueError('BAD_TEXT')
    return v

def number(v):
    if type(v) not in (int,float) or not math.isfinite(v):raise ValueError('BAD_NUMBER')
    return v

def receipt(root,job,pin):
    p=path_checked(str(Path(root)/(job+'.json')),'file');q=path_checked(str(Path(root)/(job+'.sha256')),'file')
    if p.stat().st_size>MAX or q.stat().st_size>256:raise ValueError('REPORT_LIMIT')
    b=p.read_bytes();h=digest(b)
    if len(b)>MAX or q.read_text(encoding='ascii').strip()!=h:raise ValueError('REPORT_HASH_MISMATCH')
    report=json.loads(b)
    if type(report) is not dict:raise ValueError('BAD_REPORT')
    if report.get('job_id')!=job or report.get('dispatch_approval_pin',report.get('grant_pin'))!=pin:raise ValueError('REPORT_GRANT_MISMATCH')
    return report,h

def projection(report,offset,limit):
    schema=report.get('schema');cycle=schema=='ontbreed.b5b2.private-cycle/1'
    if not cycle and schema!='ontbreed.b5b.private-task-result/1':raise ValueError('FINAL_REPORT_REQUIRED')
    item=report['final'] if cycle else report
    if item.get('schema')!='ontbreed.b5b.private-task-result/1':raise ValueError('TASK_REPORT_REQUIRED')
    r=item['result'];boundary=item['boundary']
    if r.get('task')!='T01_SOURCE_SCOPED_MATERIAL_SCREEN' or r.get('scientific_acceptance')!=0 or r.get('external_model_transfer')!='BLOCKED' or r.get('host_mount') is not False or boundary.get('external_model_transfer')!='DENY' or boundary.get('material_identity')!='UNKNOWN':raise ValueError('REPORT_BOUNDARY_MISMATCH')
    if set(r['scope'])!=set(FIELDS):raise ValueError('SCOPE_MISMATCH')
    candidates=r['candidates'];excluded=r['excluded']
    if not isinstance(candidates,list) or not isinstance(excluded,list):raise ValueError('BAD_ROWS')
    rows=[]
    for x in candidates[offset:offset+limit]:
        if x.get('material_identity')!='UNKNOWN' or not SHA.fullmatch(x['projection_sha256']):raise ValueError('BAD_CANDIDATE')
        rows.append({'accession':text(x['accession']),'source_value':number(x['source_value']),'projection_sha256':x['projection_sha256'],'reason':text(x['reason']),'material_identity':'UNKNOWN'})
    from collections import Counter
    m=[]
    for x in r.get('genotype_candidate_matching',[]):
        if x.get('identity_asserted') is not False or x.get('effect_estimated') is not False:raise ValueError('BAD_GENOTYPE_BOUNDARY')
        matches=x.get('candidate_matches',{})
        m.append({'dataset':text(x['dataset']),'candidate_matches':{row['accession']:text(matches[row['accession']]) for row in rows if row['accession'] in matches}})
    public=[]
    if cycle:
        for receipt in report.get('public_research',[]):
            if receipt.get('status')!='METADATA_MATCHED_NOT_SEMANTIC_EVIDENCE':raise ValueError('BAD_PUBLIC_RECEIPT')
            for c in receipt['citations']:
                public.append({'identifier':text(c['identifier']),'response_sha256':text(c['response_sha256']),'status':receipt['status']})
    return {'kind':'PERSISTED_REAL_TASK_REPORT_NOT_NEW_COMPUTATION','schema':schema,'status':text(r['status']),'scope':r['scope'],'direction':text(r['direction']),'threshold':number(r['threshold']),'source_accessions':number(r['source_accessions']),'total_candidates':len(candidates),'offset':offset,'limit':limit,'candidates':rows,'exclusion_counts':dict(Counter(text(x['reason']) for x in excluded)),'genotype':m,'execution_trace':[{k:x[k] for k in ('operation','executed','reason') if k in x} for x in item['execution_trace']],'decision':{k:item['decision'][k] for k in ('state','next_action','reason') if k in item['decision']},'followup':report.get('followup') if cycle else None,'public_research':public,'scientific_acceptance':0,'material_identity':'UNKNOWN','parent_recommendation':'UNKNOWN','effect_estimation_allowed':False}

def handle(m,env):
    if type(m) is not dict:raise ValueError('REQUEST')
    op=m.get('op');g,p,proof=context(env);gp=env['ONTBREED_B5B_LOCAL_CONFIG_SHA256']
    if op=='scopes' and set(m)=={'op'}:
        from engine.p7b5_tasks import run_local
        r=run_local(g['phenotype_source'],g['phenotype_license'],g['phenotype_pin'])
        scopes=[{'scope':list(s),'source_rows':n} for s,n in r['strata']]
        if len(scopes)>10000:raise ValueError('SCOPE_LIMIT')
        out={'kind':'REAL_SOURCE_STRATA','scopes':scopes,'genotype_lookup_allowed':g['genotype_lookup_allowed']}
    elif op=='report' and set(m)=={'op','job_id','offset','limit'}:
        j=m['job_id'];offset=m['offset'];limit=m['limit']
        if not isinstance(j,str) or not ID.fullmatch(j) or type(offset) is not int or not 0<=offset<=1000000 or type(limit) is not int or not 1<=limit<=100:raise ValueError('REQUEST')
        report,h=receipt(g['output_dir'],j,gp);out=projection(report,offset,limit);out.update(job_id=j,report_sha256=h)
        if out['genotype']:
            if not g['genotype_lookup_allowed']:raise PermissionError('GENOTYPE_REVOKED')
            from scripts.rc29_patch7b import validate_db
            validate_db(g['db'])
    else:raise ValueError('REQUEST')
    if context(env)!=(g,p,proof):raise PermissionError('RIGHTS_OR_SOURCE_CHANGED')
    return {'ok':True,'source_proof':proof,**out}

def main():
    try:
        raw=sys.stdin.buffer.read(4097)
        if len(raw)>4096:raise ValueError('REQUEST_LIMIT')
        out=handle(json.loads(raw),os.environ)
        s=json.dumps(out,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()
        if len(s)>4*1024*1024:raise ValueError('RESPONSE_LIMIT')
        sys.stdout.buffer.write(s);return 0
    except PermissionError:return 3
    except Exception:return 1
if __name__=='__main__':raise SystemExit(main())
