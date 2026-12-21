"""Versioned genotype install + unified, authenticated local REFPOP task adapter."""
import contextlib,itertools,json,os,shutil,sqlite3,tempfile
from pathlib import Path
from scripts import data_complete as old
from scripts import data_complete_zenodo as ph
from resource_manager import manager
from resource_manager.parsers_refpop_plink import TABLES,SAMPLE,MARKER,STEM,N_SAMPLES,N_MARKERS,iter_rows,inspect_bed
from engine import refpop_research as eng
ROOT=old.ROOT;M=old.load(ROOT/'manifests/dc_refpop_plink.json');check=old.check;sha=old.sha;load=old.load;write=old.write
PERM=ph.PERM.copy()
def verify_source(p):
    check(p.is_dir() and not p.is_symlink() and set(x.name for x in p.iterdir())==set(M['files']),'PLINK_BUNDLE_CONTENT')
    for name,pin in M['files'].items():
        f=p/name;check(f.is_file() and not f.is_symlink() and f.stat().st_size==pin['bytes'] and sha(f)==pin['sha256'] and old.md5(f)==pin['md5'],'PLINK_SOURCE_PIN_MISMATCH:'+name)
    check(manager.sha256_path(p)==M['bundle_sha256'],'PLINK_BUNDLE_HASH_MISMATCH')
def recipe():return {'resource_id':M['resource_id'],'version':M['pack_version'],'source':{'file_name':'source','expected_sha256':M['bundle_sha256']},'parser':'dc_refpop_plink_14191209','tables':list(TABLES),'assembly':{'taxon':'Malus domestica'},'license':{'mode':'verified','permission':PERM},'validation':{'expected_counts':TABLES},'semantic_status':'imputed_plink_calls_source_identity_only; no cross-resource assembly bridge'}
def terms():return {'resource_id':M['resource_id'],'accepted_by':'OntBreeding documented public-source policy','accepted_at':old.now(),'basis':M['attribution']+'; NLM dataset catalog lists imputed PLINK files and CC BY 4.0; archived source ledger matched; no live Zenodo receipt','status':'VERIFIED','terms_url':M['license_url'],'terms_version':M['license'],'reviewed_at':old.now(),'source_sha256':M['bundle_sha256'],'verification':M['verification'],'redistribute':'DENY','service_provision':'DENY','external_model_transfer':'DENY'}
def manifest_sha():return sha(ROOT/'manifests/dc_refpop_plink.json')
def verify(folder,full=False):
    check(folder.is_dir() and not folder.is_symlink(),'GENOTYPE_NOT_INSTALLED');r=load(folder/'receipt.json');check(r.get('schema')=='ontbreed.dc.refpop.plink.receipt/1' and r.get('manifest_sha256')==manifest_sha() and r.get('source_sha256')==M['bundle_sha256'] and r.get('pack_version')==M['pack_version'],'GENOTYPE_RECEIPT_MISMATCH');verify_source(folder/'source')
    for name,key in [('index.sqlite','database_sha256'),('recipe.json','recipe_sha256'),('terms.json','terms_sha256')]:
        p=folder/name;check(p.is_file() and not p.is_symlink() and sha(p)==r.get(key),'GENOTYPE_CONTENT_MISMATCH:'+name)
    db=folder/'index.sqlite';lic=load(folder/'terms.json');check(load(folder/'recipe.json')==recipe() and all(lic.get(k)==v for k,v in terms().items() if k not in ('accepted_at','reviewed_at')),'GENOTYPE_RECIPE_OR_TERMS_MISMATCH')
    with eng.connect(db) as c:
        c.execute('PRAGMA query_only=ON');check(c.execute('PRAGMA quick_check').fetchone()[0]=='ok','GENOTYPE_SQLITE_INTEGRITY')
        active=c.execute('SELECT r.resource_id,r.version,r.source_sha256,r.recipe_sha256,r.license_json,r.status FROM rm_resource r JOIN rm_active a USING(resource_id,version)').fetchall();check(len(active)==1,'GENOTYPE_UNEXPECTED_RESOURCES');rid,ver,src,rp,l,state=active[0];l=json.loads(l);check((rid,ver,src,rp,state)==(M['resource_id'],M['pack_version'],M['bundle_sha256'],r['recipe_sha256'],'ACTIVE') and l['record']==lic and l['effective']==PERM and l['mode']=='verified','GENOTYPE_REGISTRY_MISMATCH')
        lr=c.execute('SELECT record_json,record_sha256,status FROM rm_license WHERE resource_id=? AND version=?',(rid,ver)).fetchone();check(lr and json.loads(lr[0])==lic and lr[1]==manager.sha256_json(lic) and lr[2]=='verified','GENOTYPE_LICENSE_MISMATCH')
        check(manager.verify_active_tables(c,rid,ver)['status']=='OK','GENOTYPE_TABLE_CONTENT_MISMATCH');check({x[0] for x in c.execute('SELECT table_name FROM rm_table WHERE resource_id=? AND version=?',(rid,ver))}==set(TABLES),'GENOTYPE_TABLE_REGISTRY_MISMATCH')
        # Independently bind physical PLINK order to the source, even if the local receipt were regenerated.
        for t,key in ((SAMPLE,'sample_index'),(MARKER,'marker_index')):
            expected=((*x,M['pack_version']) for x in iter_rows(folder/'source',t));actual=c.execute(f'SELECT * FROM {t} ORDER BY {key}');sentinel=object();check(all(a==b for a,b in itertools.zip_longest(expected,actual,fillvalue=sentinel)),'PLINK_INDEX_SOURCE_PARITY_FAILED:'+t)
    bed=folder/'source'/(STEM+'.bed')
    if full:check(inspect_bed(bed)==M['call_counts'],'PLINK_CALL_COUNT_MISMATCH')
    check(sha(db)==r['database_sha256'],'GENOTYPE_DB_CHANGED');return db,bed,r

def install(root):
    root=Path(root).resolve();check(root!=ROOT and ROOT not in root.parents,'DATA_ROOT_INSIDE_CODE');root.mkdir(parents=True,exist_ok=True);final=root/M['pack_version']
    if final.exists():return verify(final,full=True)
    stage=Path(tempfile.mkdtemp(prefix='.plink-stage-',dir=root))
    try:
        offline=ROOT/'default_genotype';check(offline.is_dir() and not offline.is_symlink() and set(x.name for x in offline.iterdir())==set(M['files'])|{'ATTRIBUTION.json'},'GENOTYPE_OFFLINE_PACK_MISSING_OR_UNEXPECTED');att=load(offline/'ATTRIBUTION.json');check(all(att.get(k)==v for k,v in M.items()),'GENOTYPE_ATTRIBUTION_MISMATCH')
        src=stage/'source';src.mkdir()
        for name in M['files']:
            check(not (offline/name).is_symlink(),'LINKED_SOURCE');shutil.copyfile(offline/name,src/name)
        verify_source(src);write(stage/'recipe.json',recipe());write(stage/'terms.json',terms());db=stage/'index.sqlite';r=manager.install(stage/'recipe.json',src,db,stage/'terms.json',log=lambda *_:None);check(r.get('status')=='OK','GENOTYPE_RESOURCE_INSTALL_FAILED:'+str(r.get('reason','')))
        write(stage/'receipt.json',{'schema':'ontbreed.dc.refpop.plink.receipt/1','pack_version':M['pack_version'],'manifest_sha256':manifest_sha(),'source_sha256':M['bundle_sha256'],'database_sha256':sha(db),'recipe_sha256':sha(stage/'recipe.json'),'terms_sha256':sha(stage/'terms.json')});verify(stage,full=True);stage.rename(final);manager.write_integrity(final/'index.sqlite');return verify(final)
    finally:
        if stage.exists():shutil.rmtree(stage)

def paths(root=None,full=False):
    root=Path(root or old.home()).resolve();check(ph.M['doi']==M['doi'] and ph.M['bundle_sha256']==M['phenotype_bundle_sha256'],'CROSS_RESOURCE_SOURCE_MISMATCH');p,pr=ph.verify(root/ph.M['pack_version'],full=full);g,b,gr=verify(root/M['pack_version'],full=full);return p,pr,g,b,gr

def stable(p,pr,g,b,gr):
    check(sha(p)==pr['database_sha256'] and sha(g)==gr['database_sha256'] and sha(b)==M['files'][STEM+'.bed']['sha256'],'SOURCE_OR_DATABASE_CHANGED_DURING_READ')
def decorate(x):
    x.update(doi=M['doi'],source=M['attribution'],source_sha256=ph.M['bundle_sha256'],genotype_source_sha256=M['bundle_sha256'],algorithm_version='refpop-integrated/1',external_model_transfer='DENY',scientific_acceptance=0);x['result_sha256']=eng.digest(x);x['ok']=True;return x

def status(root=None):
    p,pr,g,b,gr=paths(root);s=ph.status(root);s['genotype']={'samples':N_SAMPLES,'markers':N_MARKERS,'imputed':True,'call_counts':M['call_counts'],'source_sha256':M['bundle_sha256'],'source_identity':eng.identity(p,g),'marker_examples':eng.marker_examples(g),'resource_id':M['resource_id']};s['limits']=['source_label_links_not_cross_database_identity','imputed_genotypes_not_raw_assay','marker_effect_and_assembly_bridge_not_established','historical_graph_separate','real_provider_not_tested','scientific_acceptance_not_established'];stable(p,pr,g,b,gr);return s

def validate_page(body,extra=()):
    check(set(body)=={'op','year','country','management','direction','threshold','min_trees','offset','limit',*extra},'INVALID_REQUEST');off,lim=body['offset'],body['limit'];check(type(off) is int and 0<=off<=10000 and type(lim) is int and 1<=lim<=100,'INVALID_PAGE');return off,lim

def run(body,root=None):
    check(isinstance(body,dict),'INVALID_REQUEST');op=body.get('op')
    if op=='status':check(set(body)=={'op'},'INVALID_REQUEST');return status(root)
    if op in ('screen','marker'):off,lim=validate_page(body,('marker_id',) if op=='marker' else ())
    elif op=='material':check(set(body)=={'op','source_label','marker_id'},'INVALID_REQUEST')
    else:raise ValueError('INVALID_REQUEST')
    p,pr,g,b,gr=paths(root,full=True)
    if op=='screen':
        x=eng.annotate(ph.screen(p,body),g);decorate(x);x['database_sha256']=pr['database_sha256'];x['genotype_database_sha256']=gr['database_sha256'];x['pack_version']=M['pack_version'];x['candidates']=x['candidates'][off:off+lim];x.update(offset=off,limit=lim)
    elif op=='marker':
        x=eng.marker_profile(ph.screen(p,body),g,b,body['marker_id']);decorate(x);x['calls']=x['calls'][off:off+lim];x.update(offset=off,limit=lim)
    else:
        x=eng.material_history(p,g,body['source_label']);marker=call=None
        if body['marker_id'] is not None:
            marker=eng.lookup_marker(g,body['marker_id']);call=eng.genotype_evidence({'genotype_source_id':x['source_label']},marker,eng.marker_block(b,marker['marker_index']),eng.sample_ids(g));x.update(marker=marker,marker_call=call)
        x['object_graph']=eng.object_graph(x,marker,call);decorate(x)
    stable(p,pr,g,b,gr);return x

def accept(root=None):
    p,pr,g,b,gr=paths(root,full=True);s=ph.accept(root);ident=eng.identity(p,g);check(ident['exact_source_label_matches']==N_SAMPLES and ident['phenotype_source_labels']==538 and ident['phenotype_only_labels']==['1106.1','7828','Modi','NOVADI_0830'] and not ident['fam_only_labels'],'REFPOP_SOURCE_LINK_MISMATCH');scope=s['scope'];base={'year':scope['year'],'country':scope['country'],'management':scope['management'],'direction':'at_least','min_trees':1};marker=eng.marker_examples(g)[0]['marker_id']
    a,x,z=[eng.marker_profile(ph.screen(p,{**base,'threshold':t}),g,b,marker) for t in (0,14,100)];check(a['total_candidates']>x['total_candidates']>z['total_candidates'] and sum(v['n_source_labels'] for v in a['genotype_groups'].values())==a['total_candidates'] and a==eng.marker_profile(ph.screen(p,{**base,'threshold':0}),g,b,marker),'INTEGRATED_INTERVENTION_FAILED')
    sample=next(v for v in x['calls'] if v['call'] is not None);history=eng.material_history(p,g,sample['source_label']);graph=eng.object_graph(history,x['marker'],sample);check(any(e['predicate']=='has_imputed_call_at_marker' for e in graph['links']),'OBJECT_LINK_NOT_EXECUTED');stable(p,pr,g,b,gr)
    s.update(genotype_source_sha256=M['bundle_sha256'],genotype_samples=N_SAMPLES,genotype_markers=N_MARKERS,imputed_call_counts=M['call_counts'],identity=ident,marker_test_id=marker,marker_threshold_0_groups=a['genotype_groups'],marker_threshold_14_groups=x['genotype_groups'],marker_threshold_100_groups=z['genotype_groups'],marker_result_sha256=eng.digest(x),object_graph_sha256=eng.digest(graph),integrated_result_sha256=eng.digest({'phenotype_result_sha256':s['result_sha256'],'marker':x,'graph':graph,'identity':ident}),integrated_status='REFPOP_PHENO_GENOTYPE_ENVIRONMENT_TASK_READY');return s

def main():
    import argparse,sys
    p=argparse.ArgumentParser();p.add_argument('cmd',choices=['install','status','accept','worker']);a=p.parse_args();root=old.home()
    try:
        if a.cmd=='install':ph.install(root);install(root);r=status(root)
        elif a.cmd=='accept':r=accept(root)
        elif a.cmd=='status':r=status(root)
        else:r=run(json.loads(sys.stdin.read(16000)),root)
        print(json.dumps(r,ensure_ascii=True,allow_nan=False));return 0
    except Exception as e:print(json.dumps({'ok':False,'status':'BLOCKED','error':str(e)[:350]},ensure_ascii=True));return 2
