#!/usr/bin/env python3
"""Persistent, operator-local scientific assets. No permission is created here.
Immutable workspace/graph identities, atomic selection, explicit reviewed launch bindings.
Existing RC5 default packs stay in their original versioned DataComplete directory.
"""
from __future__ import annotations
import argparse, contextlib, hashlib, json, os, re, shutil, sqlite3, subprocess, sys, tempfile, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import full_asset as fa, product_live_setup as pl, data_complete as dc
from scripts import data_complete_genotype as integrated, data_complete_zenodo as ph
from scripts.rc29_patch7b import validate_db, resolve_db_pin
from resource_manager import manager

SCHEMA = 'ontbreed.psas/1'
ID = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}\Z')
HEX = re.compile(r'[a-f0-9]{64}\Z')
need = fa.need
sha = fa.sha
load = fa.load


def default_root():
    return dc.home().parent / 'AssetStore'


def atomic(p, obj):
    p = Path(p)
    fd, name = tempfile.mkstemp(prefix='.write-', dir=p.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8', newline='\n') as f:
            json.dump(obj, f, ensure_ascii=False, indent=2, allow_nan=False); f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(name, p)
    finally:
        Path(name).unlink(missing_ok=True)


def path(root, *parts, exists=False):
    p = pl.local(root.joinpath(*parts), exists)
    need(root in p.parents, 'STORE_PATH_ESCAPE')
    return p


def init(root):
    root = pl.local(root, False); root.mkdir(parents=True, exist_ok=True)
    for n in ('workspaces', 'graphs', 'profiles', 'projects', 'audit', 'defaults', 'runtime'):
        path(root, n).mkdir(exist_ok=True)
    p = path(root, 'store.json')
    if not p.exists():
        try: pl.write_new(p, {'schema': SCHEMA, 'scope': 'SAME_OPERATOR_LOCAL_ONLY'})
        except FileExistsError: pass
    need(load(p) == {'schema': SCHEMA, 'scope': 'SAME_OPERATOR_LOCAL_ONLY'}, 'STORE_SCHEMA_MISMATCH')
    return root


def open_store(root):
    root = pl.local(root)
    need(load(path(root, 'store.json', exists=True)) == {'schema': SCHEMA, 'scope':'SAME_OPERATOR_LOCAL_ONLY'}, 'STORE_SCHEMA_MISMATCH')
    return root


@contextlib.contextmanager
def lock(root):
    """One local writer; interrupted writer requires explicit operator inspection."""
    p = path(root, '.writer-lock')
    try: p.mkdir()
    except FileExistsError: raise ValueError('STORE_BUSY_OR_INTERRUPTED_WRITER')
    try: yield
    finally: p.rmdir()


def slot(root, category, ident, exists=True):
    need(HEX.fullmatch(ident or ''), 'INVALID_SNAPSHOT_ID')
    return path(root, category, ident, exists=exists)


def pointer(root):
    p = path(root, 'active.json')
    if not p.exists(): return {'schema':SCHEMA, 'history':None, 'graph':None}
    d = load(p); need(set(d)=={'schema','history','graph'} and d['schema']==SCHEMA, 'INVALID_ACTIVE_POINTER')
    for k in ('history','graph'):
        need(d[k] is None or isinstance(d[k],dict) and set(d[k])=={'id','receipt_sha256'} and all(HEX.fullmatch(v or '') for v in d[k].values()), 'INVALID_ACTIVE_POINTER')
    return d


def selection(root, kind, ident):
    if kind == 'history':
        ws = slot(root,'workspaces',ident); rec, reg = fa.verify(ws)
        fingerprint=fa.digest({'resources':sorted([{'id':x['resource_id'],'recipe':x['recipe_sha256'],'source':x['source_sha256'],'license':x['license_sha256']} for x in rec['resources']],key=lambda x:x['id']), 'graph_authorization':fa.digest(load(ws/'graphs'/'display_authorization.local.json')) if rec['graphs'] else None})
        need(fingerprint==ident,'WORKSPACE_IDENTITY_MISMATCH')
        return {'id':ident,'receipt_sha256':sha(ws/'receipt.json')}, ws, rec
    need(kind=='graph','INVALID_KIND')
    ws=slot(root,'graphs',ident); a=path(root,'graphs',ident,'display_authorization.local.json',exists=True)
    need(all(v=='EXACT_LOCAL_DISPLAY_READY' for v in pl.graph_status(ws).values()),'GRAPH_NOT_READY')
    need(fa.digest(pl.graph_rights(load(a)))==ident,'GRAPH_AUTHORIZATION_ID_CHANGED')
    return {'id':ident,'receipt_sha256':sha(a)},ws, None


def activate(root,kind,ident):
    with lock(root):
        p,_,_=selection(root,kind,ident); d=pointer(root); d[kind]=p; atomic(path(root,'active.json'),d)
    return {'status':'ACTIVE_SNAPSHOT_SELECTED','kind':kind,'id':ident,'restart_required':True}


def deactivate(root,kind):
    with lock(root):
        d=pointer(root);d[kind]=None;atomic(path(root,'active.json'),d)
    return {'status':'ACTIVE_SNAPSHOT_CLEARED','kind':kind,'restart_required':True}


def snapshots(root):
    root=open_store(root);out={}
    for k,category in [('history','workspaces'),('graph','graphs')]:
        out[k]=[]
        for p in sorted(path(root,category).iterdir()):
            if not HEX.fullmatch(p.name):continue
            try:selection(root,k,p.name);state='VERIFIED'
            except Exception:state='BLOCKED_OR_INCOMPLETE'
            out[k].append({'id':p.name,'status':state})
    return {'status':'SNAPSHOTS_LISTED','active':pointer(root),'snapshots':out}


def selected(root,kind):
    p=pointer(root)[kind]
    if not p:return None
    check,ws,rec=selection(root,kind,p['id']);need(check==p,'ACTIVE_RECEIPT_CHANGED')
    return ws,rec


def plan_rows(ws):
    rec,_=fa.verify(ws)
    return [{'resource_id':x['resource_id'],'source':str(ws/x['source']),'license_record':str(ws/x['license']),'license_sha256':x['license_sha256'],'recipe_sha256':x['recipe_sha256']} for x in rec['resources']]


def history_identity(inputs,g):
    return fa.digest({'resources':sorted([{'id':rid,'recipe':sha(rp),'source':r['source']['expected_sha256'],'license':lpin} for rid,rp,r,s,l,lpin in inputs],key=lambda x:x['id']), 'graph_authorization':fa.digest(pl.graph_rights(load(pl.local(g['authorization'])))) if g else None})


def build_history(root, plan, extend=False):
    """Add selected reviewed resources; never silently replace a prior resource/version."""
    root=open_store(root)
    with lock(root):
        original=load(pl.local(plan));fa.parse_plan(plan)
        if extend:
            prior=selected(root,'history');need(prior,'NO_ACTIVE_HISTORY_TO_EXTEND')
            rows={x['resource_id']:x for x in plan_rows(prior[0])}
            for x in original['resources']:
                old=rows.get(x['resource_id']);need(not old or all(old[k]==x[k] for k in ('recipe_sha256','license_sha256')),'RESOURCE_REPLACEMENT_REQUIRES_EXPLICIT_NEW_PLAN')
                rows[x['resource_id']]=x
            original['resources']=list(rows.values())
            if prior[1]['graphs'] and not original['graph']:
                original['graph']={'sources':[str(prior[0]/'graphs')],'authorization':str(prior[0]/'graphs'/'display_authorization.local.json')}
        fd,name=tempfile.mkstemp(prefix='.plan-',dir=path(root,'runtime'));os.close(fd);p=Path(name)
        try:
            atomic(p,original);inputs,g=fa.parse_plan(p);ident=history_identity(inputs,g);out=slot(root,'workspaces',ident,False)
            if out.exists():
                rec,_=fa.verify(out);need(history_identity(inputs,g)==ident,'IDENTITY_CHANGED');need({x['resource_id'] for x in rec['resources']}=={x[0] for x in inputs},'WORKSPACE_IDENTITY_MISMATCH')
                for x in rec['resources']:
                    y=next(v for v in inputs if v[0]==x['resource_id']);need(x['recipe_sha256']==sha(y[1]) and x['source_sha256']==y[2]['source']['expected_sha256'] and x['license_sha256']==y[5],'WORKSPACE_IDENTITY_MISMATCH')
                need(rec['graphs']==bool(g),'WORKSPACE_GRAPH_MISMATCH')
                if g:need(fa.digest(load(out/'graphs'/'display_authorization.local.json'))==fa.digest(load(pl.local(g['authorization']))),'WORKSPACE_GRAPH_AUTH_CHANGED')
                reused=True
            else:
                # Build in final path: JATS locators are absolute. Incomplete workspace is not selected.
                fa.build(p,out);fa.verify(out);reused=False
            return {'status':'VERIFIED_HISTORY_REUSED' if reused else 'VERIFIED_HISTORY_BUILT','id':ident,'resources':len(inputs),'activated':False,'full_replica':False}
        finally: p.unlink(missing_ok=True)


def migrate(root, workspace):
    """Rebuild a previously verified FA1 workspace using its original rights and inputs.
    Do not copy a DB with absolute JATS paths, and never re-seal a bare legacy DB.
    """
    ws=pl.local(workspace);rec,_=fa.verify(ws);root=open_store(root)
    plan={'schema':'ontbreed.full-asset.plan/1','resources':plan_rows(ws),'graph':None}
    if rec['graphs']:plan['graph']={'sources':[str(ws/'graphs')],'authorization':str(ws/'graphs'/'display_authorization.local.json')}
    fd,name=tempfile.mkstemp(prefix='.migration-',dir=path(root,'runtime'));os.close(fd);p=Path(name)
    try:atomic(p,plan);return build_history(root,p)
    finally:p.unlink(missing_ok=True)


def import_graph(root,sources,authorization):
    root=open_store(root);a=pl.local(authorization);review=pl.graph_rights(load(a));need(set(review['assets'])==set(pl.PINS),'COMPLETE_GRAPH_REVIEW_REQUIRED');ident=fa.digest(review)
    with lock(root):
        dst=slot(root,'graphs',ident,False)
        reused=dst.exists()
        if not reused:
            r=pl.import_graphs(sources,a,dst);need(r['complete_historical_view'],'INCOMPLETE_GRAPH')
        selection(root,'graph',ident)
    return {'status':'VERIFIED_GRAPH_REUSED' if reused else 'VERIFIED_GRAPH_IMPORTED','id':ident,'activated':False}


def default_record(root):
    """Record actual RC5 default pack acceptance without copying or rebuilding it."""
    root=init(root);d=integrated.accept();need(d.get('integrated_status')=='REFPOP_PHENO_GENOTYPE_ENVIRONMENT_TASK_READY','DEFAULT_TASK_NOT_READY')
    p,pr,g,b,gr=integrated.paths(full=False)
    entry={'schema':'ontbreed.psas.default/1','pack_versions':[ph.M['pack_version'],integrated.M['pack_version']], 'source_sha256':pr['source_sha256'],'genotype_source_sha256':gr['source_sha256'],'result_sha256':d['integrated_result_sha256'],'receipt_pins':[sha(p.parent/'receipt.json'),sha(g.parent/'receipt.json')], 'data_home':str(dc.home())}
    ident=fa.digest(entry)
    with lock(root):
        dest=path(root,'defaults',ident+'.json')
        if dest.exists():need(load(dest)==entry,'DEFAULT_RECORD_CHANGED')
        else:pl.write_new(dest,entry)
        atomic(path(root,'defaults','current.json'),{'id':ident})
    return {**d,'psas_default_id':ident,'psas_status':'DEFAULT_DATA_RECORDED_REUSABLE'}


def default_status(root):
    p=path(root,'defaults','current.json')
    if not p.exists():return {'status':'NOT_RECORDED'}
    ident=load(p)['id'];need(HEX.fullmatch(ident or ''),'DEFAULT_ID_INVALID');e=load(path(root,'defaults',ident+'.json',exists=True));need(fa.digest(e)==ident,'DEFAULT_RECORD_CHANGED')
    need(e['data_home']==str(dc.home()),'DEFAULT_DATA_HOME_CHANGED')
    p,pr,g,b,gr=integrated.paths(full=False)
    need(e['pack_versions']==[ph.M['pack_version'],integrated.M['pack_version']] and e['receipt_pins']==[sha(p.parent/'receipt.json'),sha(g.parent/'receipt.json')],'DEFAULT_RECEIPT_CHANGED')
    need(e['source_sha256']==pr['source_sha256'] and e['genotype_source_sha256']==gr['source_sha256'],'DEFAULT_SOURCE_CHANGED')
    return {'status':'VERIFIED_INSTALLED_PREVIOUS_TASK_RECEIPT','pack_versions':e['pack_versions'],'result_sha256':e['result_sha256']}


def status(root):
    """No absolute path or rights record in this response. No execution claim from registry alone."""
    if not Path(root).exists():return {'status':'STORE_NOT_INITIALIZED','default':{'status':'NOT_RECORDED'},'history':{'status':'NOT_SELECTED'},'graph':{'status':'NOT_SELECTED'}}
    root=open_store(root);out={'status':'STORE_PRESENT','full_replica':False}
    try:out['default']=default_status(root)
    except Exception:out['default']={'status':'BLOCKED_RECHECK_REQUIRED'}
    for k in ('history','graph'):
        try:
            v=selected(root,k)
            if not v:out[k]={'status':'NOT_SELECTED'}
            elif k=='history':out[k]={'status':'VERIFIED_LOCAL_WORKSPACE','id':v[0].name,'resources':[x['resource_id'] for x in v[1]['resources']],'execution':'NOT_ESTABLISHED_BY_REGISTRY'}
            else:out[k]={'status':'VERIFIED_LOCAL_GRAPH','id':v[0].name}
        except Exception:out[k]={'status':'BLOCKED_RECHECK_REQUIRED'}
    return out


def discover(root,roots):
    """Private discovery report; candidate records are not verified approvals or installed assets."""
    root=open_store(root);rr=[pl.local(p) for p in roots];inv=fa.inventory(rr);dbs=[];records=[];workspaces=[];catalog_ids=set(fa.catalog())
    for r in rr:
        for dp,ds,fs in os.walk(r,followlinks=False):
            base=Path(dp);ds[:]=[n for n in ds if n not in ('.git','node_modules','.venv','__pycache__') and not (base/n).is_symlink() and not getattr(base/n,'is_junction',lambda:False)() and (base/n).resolve()!=root]
            for n in fs:
                p=base/n
                if p.is_symlink() or getattr(p,'is_junction',lambda:False)():continue
                if p.suffix.lower() in ('.sqlite','.sqlite3','.db'):
                    try:
                        p=pl.local(p);d={'path':str(p),'bytes':p.stat().st_size,'sealed':Path(str(p)+'.rc29_local_only.json').is_file(),'status':'CANDIDATE_NOT_VERIFIED'}
                        with contextlib.closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True,timeout=1)) as c:
                            c.execute('PRAGMA query_only=ON');d['tables']=[x[0] for x in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name LIMIT 500")]
                            if 'rm_resource' in d['tables']:d['registered_ids']=[x[0] for x in c.execute('SELECT DISTINCT resource_id FROM rm_resource LIMIT 500')]
                        dbs.append(d)
                    except (OSError,ValueError,sqlite3.Error):continue
                elif p.suffix.lower()=='.json' and p.stat().st_size<=262144:
                    if p.stem not in catalog_ids and not any(t in n.lower() for t in ('license','review','authoriz','receipt','grant','display','phenotype','expression')):continue
                    try:
                        j=load(pl.local(p));
                        if not isinstance(j,dict):continue
                        if j.get('schema')=='ontbreed.full-asset.workspace/1':workspaces.append(str(p.parent))
                        elif ('resource_id' in j and ('basis' in j or 'terms_url' in j)) or j.get('schema')=='ontbreed.p7r.local-display/1':records.append({'path':str(p),'sha256':sha(p),'resource_id':j.get('resource_id'),'schema':j.get('schema'),'status':'CANDIDATE_NOT_APPROVED_BY_SCAN'})
                    except (OSError,ValueError):continue
    out={'schema':'ontbreed.psas.discovery/1','inventory':inv,'database_candidates':dbs,'review_candidates':records,'fa_workspace_candidates':sorted(set(workspaces))}
    p=path(root,'audit','discovery-'+uuid.uuid4().hex+'.json');pl.write_new(p,out)
    return {'status':'PRIVATE_DISCOVERY_WRITTEN','report':str(p),'exact_resources':sum(bool(x['matches']) for x in inv['resources']),'database_candidates':len(dbs),'review_candidates':len(records)}


def verify_legacy(db):
    p=pl.local(db);h,mode=resolve_db_pin(p);reg=validate_db(p,h)
    need(sha(p)==h,'LEGACY_DB_CHANGED')
    return {'status':'VERIFIED_LEGACY_READ_ONLY_NOT_MIGRATED','mode':mode,'sha256':h,'resources':sorted(reg),'general_host_mount':False}


def project(root,name):
    need(ID.fullmatch(name or ''),'INVALID_PROJECT_NAME');root=open_store(root);p=path(root,'projects',name)
    with lock(root):
        need(not p.exists(),'PROJECT_EXISTS');p.mkdir();
        for n in ('raw','knowledge','results'): (p/n).mkdir()
        pl.write_new(p/'project.json',{'schema':'ontbreed.psas.project/1','name':name,'state':'USER_WORKSPACE_NOT_SCIENTIFICALLY_REGISTERED'})
    return {'status':'PROJECT_CREATED_IMPORT_REQUIRES_RECIPE_AND_REVIEW','name':name}


def prepare(root,a):
    root=open_store(root);need(ID.fullmatch(a.profile or ''),'INVALID_PROFILE');graph=selected(root,'graph');history=selected(root,'history')
    # Use the original authorization validator and keep restricted resources outside general tools.
    if a.full_asset_display:
        fp=pl.local(a.full_asset_display);_,ws,rec,_=fa.grant(fp,sha(fp));need(history and ws==history[0],'DISPLAY_GRANT_NOT_ACTIVE_WORKSPACE')
    elif history:need(False,'ACTIVE_HISTORY_REQUIRES_REVIEWED_DISPLAY_GRANT')
    if graph and history and history[1]['graphs'] and a.full_asset_display:need(False,'SELECT_EITHER_STANDALONE_OR_WORKSPACE_GRAPH')
    # Keep general query DB separate; the default path in this isolated launcher is intentionally empty.
    host=pl.local(a.host_db,False) if a.host_db else path(root,'runtime','general.sqlite')
    need(not history or host!=history[0]/'historical.sqlite','PRIVATE_DB_MUST_NOT_BE_GENERAL_HOST_DB')
    raw=path(root,'runtime','raw');raw.mkdir(exist_ok=True)
    with lock(root):
        current=pointer(root);need((current['history']['id'] if current['history'] else None)==(history[0].name if history else None) and (current['graph']['id'] if current['graph'] else None)==(graph[0].name if graph else None),'ACTIVE_SELECTION_CHANGED_RETRY')
        fd,name=tempfile.mkstemp(prefix='.launch-',dir=path(root,'profiles'));os.close(fd);p=Path(name);p.unlink()
        try:
            ns=argparse.Namespace(python=sys.executable,host_db=str(host),raw=str(raw),graphs=str(graph[0]) if graph else None,grant=a.grant,display=a.display,session=a.session,full_asset_display=a.full_asset_display,out=str(p))
            pl.prepare(ns);conf=load(p);env=conf['env'];pins={k:sha(pl.local(v)) for k,v in env.items() if k in ('ONTBREED_B5B_LOCAL_CONFIG','ONTBREED_LIVE_DISPLAY_CONFIG','ONTBREED_B5B2_SESSION_CONFIG','ONTBREED_FA_DISPLAY_CONFIG')}
            binding={'schema':'ontbreed.psas.profile/1','selection':pointer(root),'env':env,'review_pins':pins}
            atomic(path(root,'profiles',a.profile+'.json'),binding)
        finally:p.unlink(missing_ok=True)
    return {'status':'PERSISTENT_PROFILE_PREPARED','profile':a.profile,'real_host':'NOT_TESTED'}


def launch(root,a):
    root=open_store(root);need(ID.fullmatch(a.profile or ''),'INVALID_PROFILE');b=load(path(root,'profiles',a.profile+'.json',exists=True))
    need(set(b)=={'schema','selection','env','review_pins'} and b['schema']=='ontbreed.psas.profile/1' and b['selection']==pointer(root),'PROFILE_SELECTION_CHANGED_PREPARE_AGAIN')
    for k in ('graph','history'):selected(root,k)
    env=b['env'];need(isinstance(env,dict) and set(env)<=pl.ENV_KEYS,'PROFILE_ENV_INVALID')
    reviews={'ONTBREED_B5B_LOCAL_CONFIG','ONTBREED_LIVE_DISPLAY_CONFIG','ONTBREED_B5B2_SESSION_CONFIG','ONTBREED_FA_DISPLAY_CONFIG'}
    need(set(b['review_pins'])==set(env)&reviews,'PROFILE_REVIEW_PINS_INVALID')
    hist=selected(root,'history');graph=selected(root,'graph')
    if hist:
        need('ONTBREED_FA_DISPLAY_CONFIG' in env,'HISTORY_DISPLAY_NOT_CONFIGURED')
        _,ws,_,_=fa.grant(env['ONTBREED_FA_DISPLAY_CONFIG'],env['ONTBREED_FA_DISPLAY_SHA256']);need(ws==hist[0],'DISPLAY_GRANT_NOT_ACTIVE_WORKSPACE')
    else:need('ONTBREED_FA_DISPLAY_CONFIG' not in env,'UNSELECTED_HISTORY')
    expected_graph=graph[0] if graph else hist[0]/'graphs' if hist and hist[1]['graphs'] else None
    need((env.get('ONTBREED_P7R_ASSETS'),env.get('ONTBREED_P7R_LOCAL_VIEW'))==(str(expected_graph),'1') if expected_graph else not any(k in env for k in ('ONTBREED_P7R_ASSETS','ONTBREED_P7R_LOCAL_VIEW')),'PROFILE_GRAPH_MISMATCH')
    for k,v in b['review_pins'].items():need(k in env and sha(pl.local(env[k]))==v,'REVIEW_CHANGED_PREPARE_AGAIN')
    # Recompute interpreter from current release environment, never pin an obsolete plugin tree.
    env={**env,'ONTBREED_PYTHON':sys.executable}
    fd,name=tempfile.mkstemp(prefix='.runtime-',dir=path(root,'runtime'));os.close(fd);p=Path(name)
    try:
        atomic(p,{'schema':'ontbreed.product-live.launch/1','env':env})
        # pl.launch clears all ONTBREED_* variables. Pass the store root via a separately validated key.
        return pl.launch(argparse.Namespace(config=str(p),command=a.command,psas_root=str(root)))
    finally:p.unlink(missing_ok=True)


def main():
    p=argparse.ArgumentParser();p.add_argument('--store',default=None);s=p.add_subparsers(dest='cmd',required=True)
    for c in ('init','record-default','status','worker','snapshots'):s.add_parser(c)
    q=s.add_parser('discover');q.add_argument('--root',action='append',required=True)
    q=s.add_parser('build');q.add_argument('--plan',required=True);q.add_argument('--extend',action='store_true')
    q=s.add_parser('migrate-workspace');q.add_argument('--workspace',required=True)
    q=s.add_parser('verify-legacy');q.add_argument('--db',required=True)
    q=s.add_parser('import-graph');q.add_argument('--source',action='append',required=True);q.add_argument('--authorization',required=True)
    q=s.add_parser('activate');q.add_argument('--kind',choices=['history','graph'],required=True);q.add_argument('--id',required=True)
    q=s.add_parser('deactivate');q.add_argument('--kind',choices=['history','graph'],required=True)
    q=s.add_parser('project');q.add_argument('--name',required=True)
    q=s.add_parser('prepare');q.add_argument('--profile',required=True);q.add_argument('--host-db');q.add_argument('--grant');q.add_argument('--display');q.add_argument('--session');q.add_argument('--full-asset-display')
    q=s.add_parser('launch');q.add_argument('--profile',required=True);q.add_argument('command',nargs=argparse.REMAINDER)
    a=p.parse_args();root=a.store or os.environ.get('ONTBREED_PSAS_ROOT') or default_root()
    try:
        if a.cmd=='launch':return launch(root,a)
        if a.cmd=='init':r={'status':'STORE_INITIALIZED','root':str(init(root))}
        elif a.cmd=='record-default':r=default_record(root)
        elif a.cmd in ('status','worker'):r=status(root)
        elif a.cmd=='discover':r=discover(root,a.root)
        elif a.cmd=='build':r=build_history(root,a.plan,a.extend)
        elif a.cmd=='migrate-workspace':r=migrate(root,a.workspace)
        elif a.cmd=='verify-legacy':r=verify_legacy(a.db)
        elif a.cmd=='import-graph':r=import_graph(root,a.source,a.authorization)
        elif a.cmd=='activate':r=activate(open_store(root),a.kind,a.id)
        elif a.cmd=='deactivate':r=deactivate(open_store(root),a.kind)
        elif a.cmd=='snapshots':r=snapshots(root)
        elif a.cmd=='project':r=project(root,a.name)
        else:r=prepare(root,a)
        print(json.dumps(r,ensure_ascii=True,allow_nan=False));return 0
    except Exception as e:print(json.dumps({'status':'BLOCKED','error':str(e)[:350]},ensure_ascii=True));return 2

if __name__=='__main__':raise SystemExit(main())
