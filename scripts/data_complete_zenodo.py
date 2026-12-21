#!/usr/bin/env python3
"""Independent offline REFPOP 14191209 installation, source parity and scoped research.
No publisher API receipt is invented. The original INRAE implementation is retained separately.
"""
import argparse, contextlib, hashlib, itertools, json, math, os, shutil, sqlite3, statistics, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from scripts import data_complete as old
from resource_manager import manager
from resource_manager.parsers_refpop_zenodo import TABLES,COLUMNS,rows,COUNTRIES
M=old.load(ROOT/'manifests/dc_zenodo.json'); T='dc_zenodo_pheno'; check=old.check; sha=old.sha; write=old.write; load=old.load
PERM={'local_research':'ALLOW','local_display':'ALLOW','redistribute':'DENY','service_provision':'DENY','external_model_transfer':'DENY'}
def verify_source(p):
    check(p.is_dir() and not p.is_symlink() and set(x.name for x in p.iterdir())==set(M['files']),'UNEXPECTED_BUNDLE_CONTENT')
    for name,pin in M['files'].items():
        f=p/name;check(f.is_file() and not f.is_symlink() and f.stat().st_size==pin['bytes'] and sha(f)==pin['sha256'] and old.md5(f)==pin['md5'],'SOURCE_PIN_MISMATCH:'+name)
    check(manager.sha256_path(p)==M['bundle_sha256'],'BUNDLE_HASH_MISMATCH')
def recipe():
    return {'resource_id':M['resource_id'],'version':M['pack_version'],'source':{'file_name':'source','expected_sha256':M['bundle_sha256']},'parser':'dc_refpop_zenodo_14191209','tables':list(TABLES),'assembly':{'taxon':'Malus domestica'},'license':{'mode':'verified','permission':PERM},'validation':{'expected_counts':{t:n for t,(_,_,n) in TABLES.items()}},'semantic_status':'source_observations_not_genetic_effect'}
def terms():
    return {'resource_id':M['resource_id'],'accepted_by':'OntBreeding documented public-source policy','accepted_at':old.now(),'basis':M['attribution']+'; NLM dataset catalog corroborates CC BY 4.0; uploaded bytes match archived source ledger; no live Zenodo receipt','status':'VERIFIED','terms_url':M['license_url'],'terms_version':M['license'],'reviewed_at':old.now(),'source_sha256':M['bundle_sha256'],'verification':M['verification'],'redistribute':'DENY','external_model_transfer':'DENY','service_provision':'DENY'}
def manifest_hash():return sha(ROOT/'manifests/dc_zenodo.json')
def install(root=None):
    root=Path(root or old.home()).resolve();check(root!=ROOT and ROOT not in root.parents,'DATA_ROOT_INSIDE_CODE');root.mkdir(parents=True,exist_ok=True);final=root/M['pack_version']
    if final.exists():return status(root)
    stage=Path(tempfile.mkdtemp(prefix='.zenodo-stage-',dir=root))
    try:
        offline=ROOT/'default_data';check(offline.is_dir() and not offline.is_symlink() and set(x.name for x in offline.iterdir())==set(M['files'])|{'ATTRIBUTION.json'},'OFFLINE_PACK_MISSING_OR_UNEXPECTED')
        att=load(offline/'ATTRIBUTION.json');check(all(att.get(k)==M[k] for k in ('doi','attribution','license','license_url','rights_evidence','paper','verification','files','scope')),'ATTRIBUTION_MISMATCH')
        src=stage/'source';src.mkdir()
        for n in M['files']:
            check(not (offline/n).is_symlink(),'LINKED_SOURCE');shutil.copyfile(offline/n,src/n)
        verify_source(src);write(stage/'recipe.json',recipe());write(stage/'terms.json',terms());db=stage/'observations.sqlite'
        r=manager.install(stage/'recipe.json',src,db,stage/'terms.json',log=lambda *_:None);check(r.get('status')=='OK','RESOURCE_INSTALL_FAILED:'+str(r.get('reason','')))
        write(stage/'receipt.json',{'schema':'ontbreed.dc.zenodo.receipt/1','pack_version':M['pack_version'],'manifest_sha256':manifest_hash(),'source_sha256':M['bundle_sha256'],'database_sha256':sha(db),'recipe_sha256':sha(stage/'recipe.json'),'terms_sha256':sha(stage/'terms.json')})
        verify(stage,full=True);stage.rename(final);manager.write_integrity(final/'observations.sqlite');return status(root)
    finally:
        if stage.exists():shutil.rmtree(stage)
def verify(folder,full=False):
    check(folder.is_dir() and not folder.is_symlink(),'DEFAULT_DATA_NOT_INSTALLED');r=load(folder/'receipt.json');check(r.get('schema')=='ontbreed.dc.zenodo.receipt/1' and r.get('manifest_sha256')==manifest_hash() and r.get('pack_version')==M['pack_version'] and r.get('source_sha256')==M['bundle_sha256'],'PACK_IDENTITY_MISMATCH');verify_source(folder/'source')
    for name,key in [('observations.sqlite','database_sha256'),('recipe.json','recipe_sha256'),('terms.json','terms_sha256')]:
        p=folder/name;check(p.is_file() and not p.is_symlink() and sha(p)==r.get(key),'PACK_CONTENT_MISMATCH:'+name)
    db=folder/'observations.sqlite';lic=load(folder/'terms.json');check(load(folder/'recipe.json')==recipe() and all(lic.get(k)==v for k,v in terms().items() if k not in ('accepted_at','reviewed_at')),'RECIPE_OR_TERMS_MISMATCH')
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('PRAGMA query_only=ON');check(c.execute('PRAGMA quick_check').fetchone()[0]=='ok','SQLITE_INTEGRITY')
        active=c.execute('SELECT r.resource_id,r.version,r.source_sha256,r.recipe_sha256,r.license_json,r.status FROM rm_resource r JOIN rm_active a USING(resource_id,version)').fetchall();check(len(active)==1,'UNEXPECTED_RESOURCES');rid,ver,src,rp,l,state=active[0];l=json.loads(l);check((rid,ver,src,rp,state)==(M['resource_id'],M['pack_version'],M['bundle_sha256'],r['recipe_sha256'],'ACTIVE') and l['record']==lic and l['effective']==PERM and l['mode']=='verified','REGISTRY_MISMATCH')
        lr=c.execute('SELECT record_json,record_sha256,status FROM rm_license WHERE resource_id=? AND version=?',(rid,ver)).fetchone();check(lr and json.loads(lr[0])==lic and lr[1]==manager.sha256_json(lic) and lr[2]=='verified','LICENSE_REGISTRY_MISMATCH')
        check(manager.verify_active_tables(c,rid,ver)['status']=='OK','TABLE_CONTENT_MISMATCH')
        registered={x[0] for x in c.execute('SELECT table_name FROM rm_table WHERE resource_id=? AND version=?',(rid,ver))};check(registered==set(TABLES),'TABLE_REGISTRY_MISMATCH')
        for t in TABLES if full else [T]:
            expected=((*x,M['pack_version']) for x in rows(folder/'source',t));actual=c.execute(f'SELECT * FROM {t} ORDER BY source_row')
            sentinel=object();check(all(a==b for a,b in itertools.zip_longest(expected,actual,fillvalue=sentinel)),'SOURCE_TO_DB_PARITY_FAILED:'+t)
    check(sha(db)==r['database_sha256'],'DB_CHANGED_DURING_READ');return db,r

def status(root=None):
    folder=Path(root or old.home()).resolve()/M['pack_version'];db,r=verify(folder)
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        scopes=[{'year':y,'country':co,'management':m,'trees':n,'ssc_observed':s,'acidity_observed':a,'firmness_observed':f} for y,co,m,n,s,a,f in c.execute(f'SELECT year,country,management,COUNT(*),COUNT(ssc),COUNT(acidity),COUNT(firmness) FROM {T} GROUP BY year,country,management HAVING COUNT(ssc)>0 ORDER BY year,country,management')]
        n,g,s,a,f=c.execute(f'SELECT count(*),count(distinct genotype),count(ssc),count(acidity),count(firmness) FROM {T}').fetchone()
    return {'ok':True,'status':'DEFAULT_DATA_READY','pack_version':M['pack_version'],'source':M['attribution'],'doi':M['doi'],'license':M['license'],'source_sha256':r['source_sha256'],'database_sha256':r['database_sha256'],'rows':n,'source_genotypes':g,'ssc_observed':s,'acidity_observed':a,'firmness_observed':f,'table_rows':{k:v[2] for k,v in TABLES.items()},'scopes':scopes,'verification':M['verification'],'limits':['genotypes_not_installed','environmental_data_registered_not_causal','historical_graph_separate','real_provider_not_tested','scientific_acceptance_not_established']}
def screen(db,body):
    y,c,m,d,t,k=(body[x] for x in ('year','country','management','direction','threshold','min_trees'));check(type(y) is int and 2018<=y<=2022 and c in COUNTRIES and m in ('1','2') and d in ('at_least','at_most') and type(t) in (float,int) and math.isfinite(t) and 0<=t<=100 and type(k) is int and 1<=k<=20,'INVALID_RESEARCH_SCOPE')
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as conn:
        rs=conn.execute(f'SELECT source_row,genotype,orchard_row,position,ssc,acidity,firmness FROM {T} WHERE year=? AND country=? AND management=? ORDER BY genotype,source_row',(y,c,m)).fetchall()
        check(rs and any(r[4] is not None for r in rs),'SSC_NOT_OBSERVED_IN_SCOPE')
        # Context only; dates use workbook calendar, no timezone inference or causality.
        weather=conn.execute('SELECT count(*),count(temperature),avg(temperature),count(humidity),avg(humidity),count(radiation),avg(radiation) FROM dc_zenodo_weather WHERE country=? AND timestamp>=? AND timestamp<?',(c,f'{y}-01-01',f'{y+1}-01-01')).fetchone()
        soil=conn.execute('SELECT source_row,layer,variable,value FROM dc_zenodo_soil WHERE country=? ORDER BY source_row',(c,)).fetchall()
    groups={};cand=[];eligible=[];ex={'insufficient_observed_trees':0,'threshold_not_met':0}
    for r in rs:groups.setdefault(r[1],[]).append(r)
    for gid,rr in groups.items():
        obs=[r for r in rr if r[4] is not None]
        if len(obs)<k:ex['insufficient_observed_trees']+=1;continue
        avg=statistics.mean(r[4] for r in obs);eligible.append(avg)
        if not (avg>=t if d=='at_least' else avg<=t):ex['threshold_not_met']+=1;continue
        a=[r[5] for r in obs if r[5] is not None];f=[r[6] for r in obs if r[6] is not None]
        cand.append({'genotype_source_id':gid,'ssc_mean_brix':avg,'n_ssc_trees':len(obs),'n_scope_trees':len(rr),'acidity_mean_g_l_paired':statistics.mean(a) if a else None,'n_paired_acidity':len(a),'firmness_mean_source_units_paired':statistics.mean(f) if f else None,'n_paired_firmness':len(f),'observations':[{'source_row':r[0],'orchard_row':r[2],'position':r[3],'ssc_brix':r[4],'acidity_g_l':r[5],'firmness_source_units':r[6]} for r in obs]})
    cand.sort(key=lambda x:((-1 if d=='at_least' else 1)*x['ssc_mean_brix'],x['genotype_source_id']))
    return {'task':'REFPOP_ZENODO_SCOPED_SSC_SCREEN','scope':{'year':y,'country':c,'management':m},'direction':d,'threshold_brix':t,'min_observed_trees':k,'source_tree_rows':len(rs),'source_genotypes':len(groups),'eligible_genotypes':len(eligible),'eligible_ssc_median_brix':statistics.median(eligible) if eligible else None,'excluded':ex,'candidates':cand,'total_candidates':len(cand),'rule_states':{'measurement_scope':'SUPPORTED','material_identity':'UNKNOWN_OUTSIDE_SOURCE','marker_genotype_availability':'UNKNOWN_NOT_INSTALLED','parent_suitability':'UNKNOWN','causality':'UNKNOWN','firmness_unit':'SOURCE_UNIT_UNRESOLVED_METHOD_FIGURE_DISCREPANCY'},'scientific_acceptance':0,'semantic_status':'observational_screen_only','method':'Unweighted mean within one country/year/management, no imputation or genetic effect; acidity and firmness paired on SSC-observed trees; firmness units unresolved; weather calendar year and soil country context only.','environment_context':{'weather_file':'Weather_raw.xlsx','weather_calendar_year':dict(zip(('rows','n_temperature','mean_temperature','n_humidity','mean_humidity','n_radiation','mean_radiation'),weather)),'soil_file':'Soil_raw.xlsx','soil_country_context':[dict(zip(('source_row','layer','variable','value'),r)) for r in soil],'interpretation':'descriptive context only; no tree-level soil assignment, no climate effect or timezone correction'}}
def run(body,root=None):
    check(set(body)=={'op','year','country','management','direction','threshold','min_trees','offset','limit'} and body['op']=='screen','INVALID_REQUEST');off,lim=body['offset'],body['limit'];check(type(off) is int and 0<=off<=10000 and type(lim) is int and 1<=lim<=100,'INVALID_PAGE');db,r=verify(Path(root or old.home()).resolve()/M['pack_version'],full=True);x=screen(db,body);check(sha(db)==r['database_sha256'],'DB_CHANGED_DURING_READ');x.update(source=M['attribution'],doi=M['doi'],source_sha256=M['bundle_sha256'],database_sha256=r['database_sha256'],pack_version=M['pack_version'],algorithm_version='zenodo-screen/1');x['result_sha256']=hashlib.sha256(json.dumps({k:v for k,v in x.items() if k!='database_sha256'},sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest();x['candidates']=x['candidates'][off:off+lim];x.update(offset=off,limit=lim,ok=True);return x
def accept(root=None):
    root=Path(root or old.home()).resolve();db,r=verify(root/M['pack_version'],full=True)
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        y,co,m,n,k=c.execute(f'SELECT year,country,management,count(*),count(ssc) FROM {T} GROUP BY year,country,management ORDER BY count(ssc) DESC,year,country,management LIMIT 1').fetchone()
    scope={'year':y,'country':co,'management':m,'trees':n,'ssc_observed':k};base={'year':y,'country':co,'management':m,'direction':'at_least','min_trees':1}
    a,z,x,again=[screen(db,{**base,'threshold':t}) for t in (0,100,14,14)]
    check(a['total_candidates']>x['total_candidates']>z['total_candidates'] and x==again and sha(db)==r['database_sha256'],'REAL_DATA_INTERVENTION_GATE_FAILED')
    x.update(source=M['attribution'],doi=M['doi'],source_sha256=M['bundle_sha256'],pack_version=M['pack_version'],algorithm_version='zenodo-screen/1')
    digest=hashlib.sha256(json.dumps(x,sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
    return {'ok':True,'status':'DEFAULT_RESEARCH_DATA_AND_TASK_READY','rows':TABLES[T][2],'table_rows':{k:v[2] for k,v in TABLES.items()},'scope':scope,'threshold_0_candidates':a['total_candidates'],'threshold_14_candidates':x['total_candidates'],'threshold_100_candidates':z['total_candidates'],'result_sha256':digest,'source_sha256':M['bundle_sha256'],'verification':M['verification'],'model':'NOT_TESTED','host_gui':'NOT_TESTED','scientific_acceptance':0}

def main():
    p=argparse.ArgumentParser();p.add_argument('cmd',choices=['install','status','accept','worker']);a=p.parse_args()
    try:
        if a.cmd=='worker':b=json.loads(sys.stdin.read(16000));r=status() if b=={'op':'status'} else run(b)
        else:r={'install':install,'status':status,'accept':accept}[a.cmd]()
        print(json.dumps(r,ensure_ascii=True,allow_nan=False));return 0
    except Exception as e:print(json.dumps({'ok':False,'status':'BLOCKED','error':str(e)[:350]},ensure_ascii=True));return 2
if __name__=='__main__':raise SystemExit(main())
