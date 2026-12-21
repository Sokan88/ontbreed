#!/usr/bin/env python3
"""Local worker. stdout is a tiny allowlisted envelope, never an unrestricted result."""
import sys,os,json,hashlib,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts.rc29_patch7b_batch5b_worker import read_grant,path_checked,save_private
from engine.p7b5b2_cycle import initial,continue_cycle,projection,validate_proposal
from engine.p7b5b_orchestrator import validate_task

def digest(b):return hashlib.sha256(b).hexdigest()
def taskpin(t):return digest(json.dumps(t,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode())
def read_policy(grant_pin,task,license_pin):
    # Separate exact derivative rights only; existing local-only raw-data record never modified.
    path=os.environ.get('ONTBREED_B5B2_RELEASE_CONFIG','');pin=os.environ.get('ONTBREED_B5B2_RELEASE_SHA256','')
    if not re.fullmatch('[a-f0-9]{64}',pin):raise PermissionError('DERIVATIVE_RELEASE_NOT_APPROVED')
    p=path_checked(path,'file');raw=p.read_bytes() if p.stat().st_size<=32768 else b''
    if digest(raw)!=pin:raise PermissionError('RELEASE_PIN_MISMATCH')
    g=json.loads(raw.decode('utf-8-sig'))
    keys={'schema','enabled','approved_by','approval_ref','source_terms_ref','derivative_scope_outside_original_deny_reviewed','resource','local_grant_sha256','license_sha256','exact_task','fields','destination_session_policy_sha256','purpose'}
    if type(g) is not dict or set(g)!=keys or g['schema']!='ontbreed.b5b2.derivative-release/1' or g['enabled'] is not True or g['derivative_scope_outside_original_deny_reviewed'] is not True or g['resource']!='phenotype_apple_bundle' or g['local_grant_sha256']!=grant_pin or g['license_sha256']!=license_pin or taskpin(validate_task(g['exact_task']))!=taskpin(task) or g['fields']!=['source_scope_has_records','has_literal_threshold_candidates'] or g['destination_session_policy_sha256']!=os.environ.get('ONTBREED_B5B2_SESSION_SHA256') or g['purpose']!='T01_BOUNDED_METHOD_PLANNING':raise PermissionError('DERIVATIVE_RELEASE_SCOPE_MISMATCH')
    if any(type(g[k]) is not str or not g[k].strip() for k in ('approved_by','approval_ref','source_terms_ref')):raise PermissionError('DERIVATIVE_RIGHTS_BASIS_REQUIRED')
    return pin

def main():
    try:
        path=os.environ.get('ONTBREED_B5B_LOCAL_CONFIG','');pin=os.environ.get('ONTBREED_B5B_LOCAL_CONFIG_SHA256','');g=read_grant(path,pin)
        raw=sys.stdin.buffer.read(131073)
        if len(raw)>131072:raise ValueError('INPUT_LIMIT')
        m=json.loads(raw);op=m.get('op');t=validate_task(m['task']);job=m['job_id']
        if type(job) is not str or not re.fullmatch('[a-f0-9]{32}',job):raise ValueError('JOB_ID')
        if t['lookup_genotype'] and not g['genotype_lookup_allowed']:raise PermissionError('GENOTYPE_SCOPE_NOT_APPROVED')
        if op in ('preflight','release-check') and set(m)=={'op','task','job_id'}:
            if digest(Path(g['phenotype_license']).read_bytes())!=g['phenotype_pin']:raise PermissionError('LICENSE_PIN_MISMATCH')
            if op=='release-check':read_policy(pin,t,g['phenotype_pin'])
            return 0
        if op=='screen' and set(m)=={'op','task','job_id','release'} and type(m['release']) is bool:
            # Fail before reading if release requested without the actual reviewed rights.
            release_pin=read_policy(pin,t,g['phenotype_pin']) if m['release'] else None
            result=initial(t,g)
            if read_grant(path,pin)!=g:return 3
            save_private(g['output_dir'],job,{'schema':'ontbreed.b5b2.first/1','job_id':job,'grant_pin':pin,'task_pin':taskpin(t),'first':result})
            if release_pin:
                if read_policy(pin,t,g['phenotype_pin'])!=release_pin or digest(Path(g['phenotype_license']).read_bytes())!=g['phenotype_pin']:return 3
                print(json.dumps(projection(result),separators=(',',':')),flush=True)
            return 0
        if op=='followup' and set(m) in ({'op','task','job_id','initial_job','proposals'},{'op','task','job_id','initial_job','proposals','public_research'}):
            j=m['initial_job'];proposals=m['proposals']
            if type(proposals) is not list or len(proposals) not in (1,2):raise ValueError('ROUND_BUDGET')
            for q in proposals:validate_proposal(q)
            if len(proposals)==2 and proposals[0]['action']!='RESEARCH_METHOD':raise ValueError('UNNECESSARY_SECOND_ROUND')
            receipts=m.get('public_research')
            if 'public_research' in m:
                if type(receipts) is not list or len(receipts)!=len(proposals):raise ValueError('PUBLIC_RECEIPT_MISSING')
                for receipt,proposal in zip(receipts,proposals):
                    if type(receipt) is not dict or receipt.get('schema')!='ontbreed.b5b3.public-receipt/1' or receipt.get('source')!='Europe PMC' or receipt.get('status')!='METADATA_MATCHED_NOT_SEMANTIC_EVIDENCE':raise ValueError('PUBLIC_RECEIPT_INVALID')
                    citations=receipt.get('citations')
                    if type(citations) is not list or not citations or [x.get('identifier') for x in citations]!=proposal['literature_ids']:raise ValueError('PUBLIC_RECEIPT_MISMATCH')
                    for c in citations:
                        if not re.fullmatch('[a-f0-9]{64}',c.get('response_sha256','')) or c['identifier'].lower() not in [v.lower() for v in c['record']['identifiers']]:raise ValueError('PUBLIC_RECEIPT_INVALID')
            p=proposals[-1]
            if type(j) is not str or not re.fullmatch('[a-f0-9]{32}',j) or j==job:raise ValueError('INITIAL_JOB')
            source=path_checked(str(Path(g['output_dir'])/(j+'.json')),'file')
            if source.stat().st_size>64*1024*1024:raise ValueError('REPORT_LIMIT')
            r=json.loads(source.read_text(encoding='utf-8'))
            if r['schema']!='ontbreed.b5b2.first/1' or r['job_id']!=j or r['grant_pin']!=pin or r['task_pin']!=taskpin(t):raise ValueError('INITIAL_TASK_MISMATCH')
            final=continue_cycle(t,g,r['first'],p)
            if read_grant(path,pin)!=g:return 3
            if receipts is not None:final.update(public_research=receipts,literature_status='PUBLIC_METADATA_MATCHED_NOT_SEMANTIC_EVIDENCE')
            save_private(g['output_dir'],job,dict(final,job_id=job,initial_job=j,grant_pin=pin,task_pin=taskpin(t),model_proposals=proposals))
            return 0
        return 1
    except PermissionError:return 3
    except Exception:return 1
if __name__=='__main__':raise SystemExit(main())
