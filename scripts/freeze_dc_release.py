#!/usr/bin/env python3
"""Freeze the actual offline pack and npm package. No upload, no fabricated data.
Only use on a NEW candidate source tree; changes the manifest and package baselines.
--software-only deliberately cannot claim default data readiness.
"""
import argparse, hashlib, json, os, subprocess, sys, tarfile
from pathlib import Path
TEXT={'.json','.jsonl','.js','.mjs','.py','.yml','.yaml','.html','.css','.md','.txt','.svg','.xml'}
NEW_RELEASE_ENTRIES=['install.ps1','doctor.ps1','README.md','NOTICE','resource_manager/parsers.py','resource_manager/parsers_refpop_dc.py','scripts/data_complete.py','scripts/freeze_dc_release.py','manifests/data_complete_default.json','workbench_runtime/data_complete.mjs','tests/test_data_complete.py','tests/test_data_complete_host.mjs','tests/run_dc_http_real.mjs','docs/DATA_COMPLETE.md','docs/INSTALL_GUIDE.md','docs/PRODUCT_LIVE.md','ci_workflows/data-complete-real.yml']
def fail(msg):raise RuntimeError(msg)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def canon(p):
    data=p.read_bytes()
    if p.suffix.lower() in TEXT:data=data.replace(b'\r\n',b'\n').rstrip(b'\n')
    return hashlib.sha256(data).hexdigest()
def load(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def write(p,x):p.write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8',newline='\n')
def call(args,cwd,env=None):
    e=dict(os.environ, PYTHONDONTWRITEBYTECODE='1');e.update(env or {})
    # npm.cmd is the actual Windows shim; no shell on POSIX.
    if args[0]=='npm' and os.name=='nt':args=['cmd.exe','/d','/c','npm',*args[1:]]
    r=subprocess.run(args,cwd=cwd,env=e,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=600)
    if r.returncode:fail('command failed: '+str(args[:3])+'\n'+r.stdout[-2500:]+'\n'+r.stderr[-2500:])
    return r.stdout

def extract(tgz,dst):
    dst.mkdir()
    with tarfile.open(tgz,'r:gz') as t:
        for x in t.getmembers():
            p=Path(x.name)
            if p.is_absolute() or '..' in p.parts or not (x.isfile() or x.isdir()) or not p.parts or p.parts[0]!='package':fail('unsafe archive entry')
        t.extractall(dst,filter='data' if sys.version_info>=(3,12) else None)
    return dst/'package'

def packed(source,out,label):
    p=out/label;p.mkdir();call(['npm','pack','--ignore-scripts','--pack-destination',str(p)],source)
    files=list(p.glob('*.tgz'))
    if len(files)!=1:fail('expected one npm archive')
    return files[0],extract(files[0],p/'extract')

def entry(source,path):
    p=source/path;return {'path':path,'sha256':canon(p),'bytes':p.stat().st_size}

def refresh_baselines(source):
    # Do not rebuild frozen action/route/ontology fingerprints or rewrite their contents.
    base=source/'baseline';r=load(base/'release_manifest.json');front=load(base/'frontend_manifest.json')
    allowed=set(NEW_RELEASE_ENTRIES)|{'index.js','client.js','package.json','baseline/frontend_manifest.json'}
    for item in front['files']:
        if item['path'] in {'index.js','client.js'}:item.update(entry(source,item['path']))
        elif canon(source/item['path'])!=item['sha256']:fail('protected frontend baseline mismatch: '+item['path'])
    write(base/'frontend_manifest.json',front)
    for group in ('ontology','rules','frontend'):
        for item in r.get('fingerprints',{}).get(group,[]) or []:
            if item['path'] in allowed:item.update(entry(source,item['path']))
            elif canon(source/item['path'])!=item['sha256']:fail('protected '+group+' hash mismatch: '+item['path'])
    existing={x['path']:x for x in r['files']}
    for path,item in existing.items():
        if path in allowed:item.update(entry(source,path))
        elif canon(source/path)!=item['sha256']:fail('protected release file mismatch: '+path)
    for path in sorted(allowed-set(existing)):
        if (source/path).is_file():r['files'].append(entry(source,path))
    r['version']=load(source/'package.json')['version'];r['git_commit']='DC-candidate-derived-from-Task5-source';r['source_archive_sha256']='da02f0a39161fa46831a6f71cd12a6a9946cdd9f7c740364230f3517fa3edd19'
    r['note']='Data-Complete software candidate; historical scientific baselines retained. Raw publisher bytes gated independently. No host or scientific acceptance implied.'
    write(base/'release_manifest.json',r)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--source',required=True);ap.add_argument('--out',required=True);ap.add_argument('--software-only',action='store_true');a=ap.parse_args();source=Path(a.source).resolve();out=Path(a.out).resolve()
    if out.exists() or source==out or source in out.parents or not (source/'scripts/data_complete.py').is_file():fail('new external evidence directory and candidate source required')
    if (source/'manifests/dc_zenodo.json').exists():fail('RC3 Zenodo uses freeze_zenodo_release.py, not the independent INRAE freezer')
    out.mkdir(parents=True);mfile=source/'manifests/data_complete_default.json';m=load(mfile);offline=source/'default_data';receipts=[]
    if not a.software_only:
        expected={m['filename'],'publisher_metadata.json','ATTRIBUTION.json'}
        if not offline.is_dir() or {p.name for p in offline.iterdir()}!=expected or any(not p.is_file() or p.is_symlink() for p in offline.iterdir()):fail('real exact offline pack required')
        raw=offline/m['filename'];pin=sha(raw);att=load(offline/'ATTRIBUTION.json')
        if att.get('doi')!=m['doi'] or att.get('source_sha256')!=pin or att.get('published_md5')!=m['published_md5'] or att.get('license')!=m['license_name'] or hashlib.md5(raw.read_bytes()).hexdigest()!=m['published_md5']:fail('offline source or attribution mismatch')
        if m['expected_sha256'] not in (None,pin):fail('existing immutable source SHA256 differs')
        m['expected_sha256']=pin;m['pack_version']='refpop-2.0-dc1-'+pin[:12];write(mfile,m);att['pack_version']=m['pack_version'];write(offline/'ATTRIBUTION.json',att)
    elif offline.exists():fail('software-only candidate cannot contain offline raw data')
    # LF checkout equivalence for Windows-built legacy baseline JSONs. Canonical scientific hashes unchanged.
    for p in (source/'baseline').glob('*.json'):
        b=p.read_bytes();p.write_bytes(b.replace(b'\r\n',b'\n'))
    refresh_baselines(source)
    # No caches in release tree. Remove only Python bytecode inside this new source candidate.
    for p in source.rglob('*.pyc'):p.unlink()
    for p in sorted(source.rglob('__pycache__'),reverse=True):
        if p.is_dir() and not any(p.iterdir()):p.rmdir()
    first,firstroot=packed(source,out,'first')
    call([sys.executable,'-B','scripts/build_package_manifest.py','--package',str(firstroot)],source)
    (source/'baseline/package_file_manifest.json').write_bytes((firstroot/'baseline/package_file_manifest.json').read_bytes().replace(b'\r\n',b'\n'))
    second,secondroot=packed(source,out,'final')
    log=call([sys.executable,'-B','scripts/release_validate.py','--package',str(secondroot)],source);print(log.strip())
    # Test final archive bytes, not the developer working tree.
    log2=call([sys.executable,'-B','-m','unittest','discover','-s','tests','-p','test_data_complete.py','-v'],secondroot);print(log2)
    print(call(['node','--test','tests/test_data_complete_host.mjs'],secondroot))
    if not a.software_only:
        for n in ('a','b'):
            u=out/('fresh-'+n);u.mkdir();env={'LOCALAPPDATA':str(u)}
            install=json.loads(call([sys.executable,'-B','scripts/data_complete.py','install'],secondroot,env));r=json.loads(call([sys.executable,'-B','scripts/data_complete.py','accept'],secondroot,env));write(out/('accept-'+n+'.json'),r);receipts.append(r)
        if receipts[0]['source_sha256']!=receipts[1]['source_sha256'] or receipts[0]['result_sha256']!=receipts[1]['result_sha256']:fail('independent real source/task parity mismatch')
    result={'status':'SOFTWARE_CANDIDATE_DATA_NOT_VERIFIED' if a.software_only else 'OFFLINE_DEFAULT_DATA_AND_TASK_VERIFIED_HOST_NOT_TESTED','npm_sha256':sha(second),'pack_version':m['pack_version'],'default_source_sha256':m['expected_sha256'],'real_data_gate':not a.software_only,'scientific_acceptance':0,'real_host_gui':False,'real_provider':False,'public_release':'OWNER_REVIEW_REQUIRED'}
    write(out/'RESULT.json',result);print(json.dumps(result));return 0
if __name__=='__main__':raise SystemExit(main())
