#!/usr/bin/env python3
"""One-shot local operator process. No HTTP listener, model client, data stdout or shared result.
An existing rights decision, explicitly covering local host-triggered invocation, is mandatory.
"""
import hashlib,json,os,re,sys,uuid
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine.p7b5b_orchestrator import execute,validate_task

SCHEMA='ontbreed.b5b.local-dispatch/1'
GRANT_FIELDS={'schema','enabled','approved_by','approval_ref','basis','local_invocation_rights_reviewed','resource','operation','execution_context','host_database_mount','service_provision','redistribute','external_model_transfer','result_destination','genotype_lookup_allowed','genotype_approval_ref','phenotype_source','phenotype_license','phenotype_pin','db','output_dir'}

def path_checked(value,kind):
    if not isinstance(value,str) or not value or not Path(value).is_absolute():raise PermissionError('ABSOLUTE_LOCAL_PATH_REQUIRED')
    p=Path(value)
    for x in (p,*p.parents):
        if x.is_symlink() or (hasattr(x,'is_junction') and x.is_junction()):raise PermissionError('LINKED_LOCAL_PATH')
    p=p.resolve(strict=True)
    if p==ROOT or ROOT in p.parents or (kind=='dir' and p in ROOT.parents):raise PermissionError('PRIVATE_PATH_INSIDE_PLUGIN')
    if (kind=='file' and not p.is_file()) or (kind=='dir' and not p.is_dir()):raise PermissionError('WRONG_LOCAL_PATH_KIND')
    return p

def nonempty(v):return isinstance(v,str) and 0<len(v.strip())<=4096

def validate_grant(g):
    if type(g) is not dict or set(g)!=GRANT_FIELDS or g.get('schema')!=SCHEMA or g.get('enabled') is not True or g.get('local_invocation_rights_reviewed') is not True:
        raise PermissionError('DISPATCH_GRANT_MISSING_OR_DISABLED')
    if not all(nonempty(g.get(k)) for k in ('approved_by','approval_ref','basis')):raise PermissionError('REAL_REVIEW_BASIS_REQUIRED')
    fixed={'resource':'phenotype_apple_bundle','operation':'T01_SOURCE_SCOPED_MATERIAL_SCREEN','execution_context':'USER_OPERATED_LOCAL_SUBPROCESS','host_database_mount':False,'service_provision':'DENY','redistribute':'DENY','external_model_transfer':'DENY','result_destination':'OPERATOR_PRIVATE_FILE_ONLY'}
    if any(type(g.get(k)) is not type(v) or g.get(k)!=v for k,v in fixed.items()):raise PermissionError('RIGHTS_SCOPE_MISMATCH')
    if type(g.get('genotype_lookup_allowed')) is not bool:raise PermissionError('INVALID_GENOTYPE_PERMISSION')
    if g['genotype_lookup_allowed']:
        if not nonempty(g.get('genotype_approval_ref')):raise PermissionError('GENOTYPE_LOCAL_INVOCATION_REVIEW_REQUIRED')
    elif g.get('db') is not None or g.get('genotype_approval_ref') is not None:raise PermissionError('GENOTYPE_CONFIG_WITHOUT_PERMISSION')
    if not isinstance(g.get('phenotype_pin'),str) or not re.fullmatch('[0-9a-f]{64}',g['phenotype_pin']):raise PermissionError('LICENSE_PIN_REQUIRED')
    return g

def read_grant(path,pin):
    if not isinstance(pin,str) or not re.fullmatch('[0-9a-f]{64}',pin):raise PermissionError('DISPATCH_PIN_REQUIRED')
    p=path_checked(path,'file')
    if p.stat().st_size>32768:raise PermissionError('DISPATCH_GRANT_TOO_LARGE')
    raw=p.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=pin:raise PermissionError('DISPATCH_GRANT_PIN_MISMATCH')
    g=validate_grant(json.loads(raw.decode('utf-8-sig')))
    src=path_checked(g['phenotype_source'],'dir');lic=path_checked(g['phenotype_license'],'file');out=path_checked(g['output_dir'],'dir')
    if src==out or src in out.parents or out in src.parents:raise PermissionError('OUTPUT_MUST_BE_SEPARATE_FROM_INPUTS')
    if lic==p or src in lic.parents or src in p.parents:raise PermissionError('LICENSE_AND_GRANT_MUST_BE_SEPARATE_FROM_SOURCE')
    g=dict(g,phenotype_source=str(src),phenotype_license=str(lic),output_dir=str(out))
    if g['genotype_lookup_allowed']:
        db=path_checked(g['db'],'file')
        if src in db.parents:raise PermissionError('DB_MUST_BE_SEPARATE_FROM_SOURCE')
        g['db']=str(db)
    return g

def save_private(output,job,report):
    if not re.fullmatch('[0-9a-f]{32}',job):raise ValueError('INVALID_JOB_ID')
    root=path_checked(output,'dir');tmp=root/('.'+job+'.tmp');final=root/(job+'.json')
    flags=os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,'O_NOFOLLOW',0)
    fd=os.open(tmp,flags,0o600)
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as f:
            json.dump(report,f,ensure_ascii=False,allow_nan=False,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
        # Atomic publish, never replace an existing result; NTFS/POSIX hard link required.
        os.link(tmp,final)
    finally:
        tmp.unlink(missing_ok=True)
    if os.environ.get('ONTBREED_LIVE_RECEIPTS')=='1' and report.get('job_id')==job and report.get('schema') in ('ontbreed.b5b.private-task-result/1','ontbreed.b5b2.private-cycle/1') and re.fullmatch('[0-9a-f]{64}',report.get('dispatch_approval_pin',report.get('grant_pin',''))):
        # The checksum detects later file mutation, not a malicious local owner who can rewrite both files.
        # Publish without replacement; failed receipt => no successful worker result.
        rec=root/(job+'.sha256');temp=root/('.'+job+'.sha256.tmp')
        f=os.open(temp,flags,0o600)
        try:
            with os.fdopen(f,'w',encoding='ascii',newline='\n') as w:
                w.write(hashlib.sha256(final.read_bytes()).hexdigest()+'\n');w.flush();os.fsync(w.fileno())
            os.link(temp,rec)
        finally:temp.unlink(missing_ok=True)
    return final

def main():
    # No data or exception text on stdout/stderr. The parent ignores both streams.
    try:
        path=os.environ.get('ONTBREED_B5B_LOCAL_CONFIG','');pin=os.environ.get('ONTBREED_B5B_LOCAL_CONFIG_SHA256','')
        grant=read_grant(path,pin)
    except Exception:return 3
    try:
        raw=sys.stdin.buffer.read(16385)
        if len(raw)>16384:raise ValueError('INPUT_TOO_LARGE')
        msg=json.loads(raw)
        if type(msg) is not dict or set(msg)!={'job_id','task'} or not isinstance(msg['job_id'],str) or not re.fullmatch('[0-9a-f]{32}',msg['job_id']):raise ValueError('INVALID_JOB')
        task=validate_task(msg['task'])
        report=execute(task,grant)
        # Read current grant again before publishing. source_gate and P7 seal are rechecked by run_local.
        if read_grant(path,pin)!=grant:return 3
        report['job_id']=msg['job_id'];report['dispatch_approval_pin']=pin
        save_private(grant['output_dir'],msg['job_id'],report)
        return 0
    except PermissionError:return 3
    except Exception:return 1
if __name__=='__main__':raise SystemExit(main())
