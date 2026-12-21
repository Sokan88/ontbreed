#!/usr/bin/env python3
"""Operator-local setup: import exact authorized graphs, build registered resources,
prepare an explicit runtime environment. No provider credentials or permissions minted.
All private artifacts remain outside the repository; no automatic publication.
"""
import argparse,hashlib,json,os,re,sys,zipfile,shutil,subprocess,datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
PINS={
 'tree':('graph.json',3252313,'a3db1bd4cdc1082ad259d1c254f6c74bbcfcc561743542ea44e2efb5e9986695'),
 'graph':('breeding_graph.json',1022379,'1d6689da3947e10ee474b34e6ba8eb184c6a5acfb6d9118a572ebe4a5edd9d14'),
 'passages':('passages.json',13470463,'61afe67cd85b3502f7e1a777a99b2c39448a7b22c16f8558403580b7649f8ccd')}
SHA=re.compile(r'[a-f0-9]{64}\Z')
def require(ok,msg):
    if not ok:raise ValueError(msg)
def hashfile(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write_new(p,obj):
    with Path(p).open('x',encoding='utf-8',newline='\n') as f:json.dump(obj,f,ensure_ascii=False,indent=2,allow_nan=False);f.write('\n')
def local(p,exists=True):
    p=Path(p).absolute()
    for q in (p,*p.parents):
        require(not q.is_symlink() and not getattr(q,'is_junction',lambda:False)(),'LINKED_PATH')
    p=p.resolve(strict=exists);require(p!=ROOT and ROOT not in p.parents and p not in ROOT.parents,'PRIVATE_PATH_MUST_BE_OUTSIDE_REPO');return p

def graph_rights(a):
    require(a.get('schema')=='ontbreed.p7r.local-display/1' and a.get('local_display_only') is True and a.get('external_model_transfer') is False and a.get('redistribution') is False and all(isinstance(a.get(k),str) and a[k].strip() for k in ('approved_by','approval_ref')),'GRAPH_DISPLAY_REVIEW_REQUIRED')
    require(isinstance(a.get('assets'),dict),'GRAPH_SCOPE_REQUIRED')
    for k,v in a['assets'].items():
        require(k in PINS and v.get('local_display') is True and v.get('sha256')==PINS[k][2] and isinstance(v.get('basis'),str) and v['basis'].strip(),'INVALID_ASSET_RIGHTS')
    require(bool(a['assets']),'NO_APPROVED_ASSET')
    return a

def import_graphs(sources,authorization,out):
    a=graph_rights(load(local(authorization)));out=local(out,False);require(not out.exists(),'OUTPUT_EXISTS')
    # Only exact authorized assets; never extract other ZIP entries or traverse paths.
    found={}
    for source in sources:
        p=local(source)
        if p.is_dir():
            for k in a['assets']:
                name,size,pin=PINS[k];matches=[x for x in p.rglob(name) if x.is_file() and x.stat().st_size==size]
                for x in matches:
                    x=local(x)
                    if hashfile(x)==pin:found[k]=x.read_bytes();break
        elif zipfile.is_zipfile(p):
            with zipfile.ZipFile(p) as z:
                for k in a['assets']:
                    name,size,pin=PINS[k]
                    for i in z.infolist():
                        if not i.is_dir() and i.filename.replace('\\','/').rsplit('/',1)[-1]==name and i.file_size==size:
                            b=z.read(i)
                            if hashlib.sha256(b).hexdigest()==pin:found[k]=b;break
        elif p.is_file():
            for k in a['assets']:
                name,size,pin=PINS[k]
                if p.name==name and p.stat().st_size==size and hashfile(p)==pin:found[k]=p.read_bytes()
    require(set(found)==set(a['assets']),'AUTHORIZED_EXACT_GRAPH_ASSET_MISSING')
    out.mkdir(parents=True)
    for k,b in found.items():
        (out/PINS[k][0]).write_bytes(b)
    write_new(out/'display_authorization.local.json',a)
    return {'status':'EXACT_AUTHORIZED_ASSETS_IMPORTED','imported':sorted(found),'missing':sorted(set(PINS)-set(found)),'complete_historical_view':set(found)==set(PINS),'redistribution':False}

def graph_status(root):
    root=local(root);a=graph_rights(load(local(root/'display_authorization.local.json')));r={}
    for k,(name,size,pin) in PINS.items():
        p=root/name
        r[k]='EXACT_LOCAL_DISPLAY_READY' if k in a['assets'] and p.is_file() and local(p).stat().st_size==size and hashfile(p)==pin else 'BLOCKED_MISSING_OR_UNAPPROVED'
    return r

def fetch_public(raw):
    # Reuse the repository's actual public-source downloader; never claim manual resources were fetched.
    raw=local(raw,False);raw.mkdir(parents=True,exist_ok=True)
    env={k:v for k,v in os.environ.items() if not k.upper().startswith('ONTBREED_')};env['ONTBREED_RAW']=str(raw)
    fetch=subprocess.run([sys.executable,str(ROOT/'scripts/bootstrap.py'),'fetch'],cwd=ROOT,env=env)
    check=subprocess.run([sys.executable,str(ROOT/'scripts/bootstrap.py'),'check'],cwd=ROOT,env=env)
    return {'status':'PUBLIC_FETCH_COMPLETED_MANUAL_AND_LICENSE_CHECKS_STILL_REQUIRED' if fetch.returncode==0 and check.returncode==0 else 'PARTIAL_OR_BLOCKED_PUBLIC_FETCH','fetch_exit':fetch.returncode,'check_exit':check.returncode,'scientific_ready':False}

def collect_bundle(rid,search,out):
    # Exact bundle assembly for the already frozen source recipes. Never rename a different file into a match.
    from engine.p7b4c2_sources import RESOURCES
    from resource_manager import manager
    require(rid in ('phenotype_apple_bundle','expression_apple','gdr_publication_genotype_bundle'),'COLLECT_SCOPE')
    recipe=manager.load_recipe(ROOT/'data_recipes'/(rid+'.json'));search=local(search);out=local(out,False)
    require(search.is_dir() and not out.exists() and search not in out.parents,'NEW_OUTPUT_OUTSIDE_SEARCH_REQUIRED')
    names=RESOURCES[rid]['files'] if rid in RESOURCES else tuple(x['file_name'] for x in recipe['source']['files'])
    found={}
    for name in names:
        hits=[local(p) for p in search.rglob(name) if p.is_file()]
        require(len(hits)==1,'MISSING_OR_AMBIGUOUS_SOURCE:'+name);found[name]=hits[0]
    out.mkdir(parents=True)
    try:
        for name,p in found.items():shutil.copyfile(p,out/name)
        require(manager.sha256_path(out)==recipe['source']['expected_sha256'],'ASSEMBLED_BUNDLE_PIN_MISMATCH_USE_ORIGINAL_DIRECTORY')
    except Exception:shutil.rmtree(out);raise
    return {'status':'EXACT_BUNDLE_COLLECTED_NOT_LICENSE_APPROVAL','resource_id':rid,'files':len(names)}

def build_db(plan,out):
    """Never adopt legacy ETL tables as registered data. Exact recipes, source and actual reviewed license files only."""
    from resource_manager import manager
    from scripts.rc29_patch6 import registry
    from scripts.rc29_patch7b import validate_db
    from resource_manager.native_snapshot import signature
    plan=load(local(plan));out=local(out,False);require(not out.exists(),'NEW_STAGING_DIRECTORY_REQUIRED')
    require(set(plan)=={'schema','resources'} and plan['schema']=='ontbreed.product-live.resource-plan/1' and isinstance(plan['resources'],list) and 1<=len(plan['resources'])<=100,'PLAN_SCHEMA')
    inputs=[];seen=set()
    for r in plan['resources']:
        require(set(r)=={'resource_id','source','license_record','license_sha256'},'PLAN_FIELDS')
        rid=r['resource_id'];require(isinstance(rid,str) and re.fullmatch(r'[a-zA-Z0-9_]+',rid) and rid not in seen,'INVALID_OR_DUPLICATE_RESOURCE');seen.add(rid)
        recipe=ROOT/'data_recipes'/(rid+'.json');rec=manager.load_recipe(recipe);require(rec['resource_id']==rid,'RECIPE_ID_MISMATCH')
        source=local(r['source']);lic=local(r['license_record']);require(lic.is_file() and SHA.fullmatch(r['license_sha256']) and hashfile(lic)==r['license_sha256'],'LICENSE_PIN_MISMATCH')
        require(not source.is_dir() or all(not x.is_symlink() and not getattr(x,'is_junction',lambda:False)() for x in source.rglob('*')),'LINKED_SOURCE')
        require(not (source.is_dir() and (source==out or source in out.parents)),'OUTPUT_INSIDE_SOURCE')
        require(not any(v in json.dumps(load(lic),ensure_ascii=False).upper() for v in ('TEST_ONLY','NOT_LEGAL_CLEARANCE','SYNTHETIC','FIXTURE')),'TEST_LICENSE_FORBIDDEN')
        require(manager.license_check(rec,lic)['status']=='OK','LICENSE_REVIEW_REQUIRED')
        require(manager.sha256_path(source)==rec['source']['expected_sha256'],'SOURCE_PIN_MISMATCH')
        inputs.append((rid,recipe,source,lic,r['license_sha256'],rec['source']['expected_sha256']))
    out.mkdir(parents=True);db=out/'ontbreed.sqlite';results=[]
    try:
        for rid,recipe,source,lic,lpin,spin in inputs:
            require(hashfile(lic)==lpin and manager.sha256_path(source)==spin,'SOURCE_CHANGED_BEFORE_INSTALL')
            x=manager.install(recipe,source,db,lic,log=lambda *a:None)
            require(x.get('status') in ('OK','NOOP_ALREADY_INSTALLED'),'RESOURCE_INSTALL_BLOCKED:'+rid)
            require(hashfile(lic)==lpin and manager.sha256_path(source)==spin,'SOURCE_CHANGED_AFTER_INSTALL')
            results.append({'resource_id':rid,'status':x['status']})
        sig=signature(db);reg=registry(db)
        require(set(reg)==seen and all(v['verified'] and v['record_consistent'] and not v.get('test_only_detected') and v['purpose_status']['local_display']=='OK' for v in reg.values()),'REGISTRY_NOT_VERIFIED')
        for rid,recipe,source,lic,lpin,spin in inputs:
            require(reg[rid]['source_sha256']==spin and reg[rid]['recipe_sha256']==hashfile(recipe) and hashfile(lic)==lpin,'REGISTRY_SOURCE_OR_RECIPE_MISMATCH')
        h=hashfile(db);require(signature(db)==sig,'DB_CHANGED')
        seal={'status':'LOCAL_BUILD_LOCAL_ONLY','sha256':h,'size':db.stat().st_size,'built_by':'ontbreed-build_data','host_cutover_approved':False,'loader_failures':0,'scope':'REGISTERED_RESOURCES_ONLY','resources':sorted(reg)}
        sealpath=Path(str(db)+'.rc29_local_only.json');write_new(sealpath,seal)
        try:validate_db(db)
        except Exception:sealpath.unlink();raise
        r={'status':'REGISTERED_LOCAL_DATABASE_READY','resources':results,'db_sha256':h,'scope':'ONLY_LISTED_RESOURCES_NOT_FULL_RESEARCH_READY','host_mount':False,'scientific_acceptance':0};write_new(out/'product-live-build.json',r);return r
    except Exception:
        # Partial stage remains for local diagnosis, never selected or sealed on failure.
        Path(str(db)+'.rc29_local_only.json').unlink(missing_ok=True);raise

ENV_KEYS={'ONTBREED_PYTHON','ONTBREED_DB','ONTBREED_DATA_DB','ONTBREED_RAW','ONTBREED_P7R_LOCAL_VIEW','ONTBREED_P7R_ASSETS','ONTBREED_B5B_LOCAL_CONFIG','ONTBREED_B5B_LOCAL_CONFIG_SHA256','ONTBREED_LIVE_DISPLAY_CONFIG','ONTBREED_LIVE_DISPLAY_SHA256','ONTBREED_B5B2_SESSION_CONFIG','ONTBREED_B5B2_SESSION_SHA256','ONTBREED_B5B3_PUBLIC_RESEARCH','ONTBREED_FA_DISPLAY_CONFIG','ONTBREED_FA_DISPLAY_SHA256'}
def verify_general(host):
    if not host.exists():return 'NO_DATA'
    from scripts.rc29_patch7b import validate_db
    import sqlite3
    from contextlib import closing
    reg=validate_db(host)
    require(reg and all(v['verified'] and v['record_consistent'] and not v.get('test_only_detected') and v['purpose_status']['model_transfer']=='OK' and v['purpose_status']['local_display']=='OK' for v in reg.values()),'GENERAL_HOST_DB_REQUIRES_ALL_RESOURCES_MODEL_AND_DISPLAY_PERMISSION')
    owned={name for v in reg.values() for name in v['tables']}
    allowed=owned|{'rm_resource','rm_active','rm_table','rm_prev','rm_event','rm_license','sqlite_sequence','sqlite_stat1','sqlite_stat4'}
    with closing(sqlite3.connect(host.as_uri()+'?mode=ro',uri=True)) as c:
        actual={x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view')")}
    require(actual<=allowed and owned<=actual,'GENERAL_HOST_DB_UNREGISTERED_OR_ARCHIVED_TABLES')
    return 'VERIFIED_REGISTERED_MODEL_AND_DISPLAY_ALLOWED'

def prepare(a):
    from scripts.product_live_result import display_policy
    from scripts.rc29_patch7b_batch5b_worker import read_grant
    from engine.p7b4c2_sources import source_gate
    from scripts.rc29_patch7b import validate_db
    env={'ONTBREED_PYTHON':str(Path(a.python).resolve(strict=True))}
    host=local(a.host_db,False);env.update(ONTBREED_DB=str(host),ONTBREED_DATA_DB=str(host),ONTBREED_RAW=str(local(a.raw,False)))
    # A separate empty/authorized general query DB; never expose the restricted task DB to broad model tools.
    status={'general_host_db':verify_general(host),'graphs':{},'local_task':'NOT_CONFIGURED','local_display':'NOT_CONFIGURED','model':'NOT_CONFIGURED'}
    if a.graphs:
        status['graphs']=graph_status(a.graphs);env.update(ONTBREED_P7R_LOCAL_VIEW='1',ONTBREED_P7R_ASSETS=str(local(a.graphs)))
    if a.grant:
        p=local(a.grant);pin=hashfile(p);g=read_grant(str(p),pin)
        source_gate('phenotype_apple_bundle',g['phenotype_source'],g['phenotype_license'],g['phenotype_pin'])
        if g['genotype_lookup_allowed']:
            require(host!=Path(g['db']).resolve(),'PRIVATE_DB_MUST_NOT_BE_GENERAL_HOST_DB');validate_db(g['db'])
        env.update(ONTBREED_B5B_LOCAL_CONFIG=str(p),ONTBREED_B5B_LOCAL_CONFIG_SHA256=pin);status['local_task']='SOURCE_AND_GRANT_VERIFIED_NOT_EXECUTED'
        if a.display:
            dp=local(a.display);env.update(ONTBREED_LIVE_DISPLAY_CONFIG=str(dp),ONTBREED_LIVE_DISPLAY_SHA256=hashfile(dp));display_policy(env,pin);status['local_display']='REVIEW_RECORD_VERIFIED_HOST_NOT_TESTED'
    else:require(not a.display and not a.session,'GRANT_REQUIRED')
    if a.session:
        sp=local(a.session);s=load(sp)
        require(s.get('enabled') is True and s.get('strategy')=='public-first' and s.get('allowed_tools')==['ont_public_literature_search'] and s.get('dedicated_idle_session_reviewed') is True and s.get('public_tool_permissions_reviewed') is True and SHA.fullmatch(s.get('tool_schema_sha256','')),'REVIEWED_PUBLIC_PRESET_REQUIRED')
        env.update(ONTBREED_B5B2_SESSION_CONFIG=str(sp),ONTBREED_B5B2_SESSION_SHA256=hashfile(sp),ONTBREED_B5B3_PUBLIC_RESEARCH='1');status['model']='REVIEW_RECORD_PRESENT_NOT_LIVE_VERIFIED'
    if getattr(a,'full_asset_display',None):
        from scripts.full_asset import grant
        fp=local(a.full_asset_display);fp_pin=hashfile(fp);_,ws,receipt,_=grant(fp,fp_pin)
        require(host!=ws/'historical.sqlite','HISTORICAL_DB_MUST_NOT_BE_GENERAL_HOST_DB')
        env.update(ONTBREED_FA_DISPLAY_CONFIG=str(fp),ONTBREED_FA_DISPLAY_SHA256=fp_pin)
        if receipt['graphs']:
            require(not a.graphs or local(a.graphs)==ws/'graphs','CONFLICTING_GRAPH_PATHS')
            status['graphs']=graph_status(ws/'graphs');env.update(ONTBREED_P7R_LOCAL_VIEW='1',ONTBREED_P7R_ASSETS=str(ws/'graphs'))
        status['full_asset']='REVIEWED_LOCAL_WORKSPACE_NOT_GUI_TESTED'
    write_new(local(a.out,False),{'schema':'ontbreed.product-live.launch/1','env':env});return {'status':'LOCAL_LAUNCH_CONFIGURATION_WRITTEN',**status}

def launch(a):
    c=load(local(a.config));require(set(c)=={'schema','env'} and c['schema']=='ontbreed.product-live.launch/1' and type(c['env']) is dict and set(c['env'])<=ENV_KEYS,'LAUNCH_SCHEMA')
    require(all(isinstance(v,str) and v for v in c['env'].values()),'INVALID_ENV');env={k:v for k,v in os.environ.items() if not k.upper().startswith('ONTBREED_')};env.update(c['env'])
    # Re-derive all configured authorization pins from current bytes; never silently refresh a mismatch.
    for p,h in [('ONTBREED_B5B_LOCAL_CONFIG','ONTBREED_B5B_LOCAL_CONFIG_SHA256'),('ONTBREED_LIVE_DISPLAY_CONFIG','ONTBREED_LIVE_DISPLAY_SHA256'),('ONTBREED_B5B2_SESSION_CONFIG','ONTBREED_B5B2_SESSION_SHA256')]:
        if p in c['env']:require(hashfile(local(c['env'][p]))==c['env'].get(h),'CONFIG_CHANGED_REVIEW_AGAIN')
    require(c['env'].get('ONTBREED_DB')==c['env'].get('ONTBREED_DATA_DB') and c['env'].get('ONTBREED_DB'),'GENERAL_DB_PATH_REQUIRED')
    host=local(c['env']['ONTBREED_DB'],False);verify_general(host)
    if 'ONTBREED_B5B_LOCAL_CONFIG' in c['env']:
        from scripts.rc29_patch7b_batch5b_worker import read_grant
        g=read_grant(c['env']['ONTBREED_B5B_LOCAL_CONFIG'],c['env']['ONTBREED_B5B_LOCAL_CONFIG_SHA256'])
        if g['genotype_lookup_allowed']:require(host!=Path(g['db']).resolve(),'PRIVATE_DB_MUST_NOT_BE_GENERAL_HOST_DB')
    if 'ONTBREED_FA_DISPLAY_CONFIG' in c['env'] or 'ONTBREED_FA_DISPLAY_SHA256' in c['env']:
        from scripts.full_asset import grant
        _,ws,receipt,_=grant(c['env'].get('ONTBREED_FA_DISPLAY_CONFIG',''),c['env'].get('ONTBREED_FA_DISPLAY_SHA256',''))
        require(host!=ws/'historical.sqlite','HISTORICAL_DB_MUST_NOT_BE_GENERAL_HOST_DB')
        if receipt['graphs']:require(c['env'].get('ONTBREED_P7R_ASSETS')==str(ws/'graphs') and c['env'].get('ONTBREED_P7R_LOCAL_VIEW')=='1','GRAPH_LAUNCH_MISMATCH')
    cmd=a.command[1:] if a.command[:1]==['--'] else a.command;require(cmd and Path(cmd[0]).is_absolute() and Path(cmd[0]).is_file(),'ACTUAL_HOST_EXECUTABLE_REQUIRED')
    # User selects the actual isolated DSH launcher and arguments; no new agent or provider.
    if getattr(a,'psas_root',None):
        env['ONTBREED_PSAS_ROOT']=str(local(a.psas_root))
    return subprocess.call(cmd,env=env,shell=False)

def main():
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True)
    q=s.add_parser('import-graphs');q.add_argument('--source',action='append',required=True);q.add_argument('--authorization',required=True);q.add_argument('--out',required=True)
    q=s.add_parser('graph-status');q.add_argument('--root',required=True)
    q=s.add_parser('fetch-public');q.add_argument('--raw',required=True)
    q=s.add_parser('collect-bundle');q.add_argument('--resource',required=True);q.add_argument('--search',required=True);q.add_argument('--out',required=True)
    q=s.add_parser('build-db');q.add_argument('--plan',required=True);q.add_argument('--out',required=True)
    q=s.add_parser('prepare');q.add_argument('--python',required=True);q.add_argument('--host-db',required=True);q.add_argument('--raw',required=True);q.add_argument('--graphs');q.add_argument('--grant');q.add_argument('--display');q.add_argument('--session');q.add_argument('--full-asset-display');q.add_argument('--out',required=True)
    q=s.add_parser('launch');q.add_argument('--config',required=True);q.add_argument('command',nargs=argparse.REMAINDER)
    a=p.parse_args()
    try:
        if a.cmd=='launch':return launch(a)
        r=import_graphs(a.source,a.authorization,a.out) if a.cmd=='import-graphs' else graph_status(a.root) if a.cmd=='graph-status' else fetch_public(a.raw) if a.cmd=='fetch-public' else collect_bundle(a.resource,a.search,a.out) if a.cmd=='collect-bundle' else build_db(a.plan,a.out) if a.cmd=='build-db' else prepare(a)
        print(json.dumps(r,ensure_ascii=False,indent=2));return 2 if r.get('status','').startswith('PARTIAL_OR_BLOCKED') else 0
    except Exception as e:print(json.dumps({'status':'BLOCKED','reason':str(e)[:500]},ensure_ascii=False),file=sys.stderr);return 2
if __name__=='__main__':raise SystemExit(main())
