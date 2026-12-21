#!/usr/bin/env python3
"""One-click public-data installation and real scoped research. No private assets auto-approved.
Default source pin is publisher's MD5 (not a publisher SHA256). A locally computed SHA256
binds the installed immutable snapshot. Keep all data outside source and old databases.
"""
import argparse, contextlib, datetime, hashlib, json, math, os, re, shutil, sqlite3, statistics, sys, tempfile, time, zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode, urlsplit
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from resource_manager import manager
from resource_manager.parsers_refpop_dc import read_rows,TABLE
M=json.loads((ROOT/'manifests/data_complete_default.json').read_text(encoding='utf-8'))

def check(ok, msg):
    if not ok:raise ValueError(msg)
def sha(p):return manager.sha256_file(p)
def md5(p):return hashlib.md5(Path(p).read_bytes()).hexdigest()
def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,obj):Path(p).write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n',encoding='utf-8',newline='\n')
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def home():
    base=Path(os.environ.get('LOCALAPPDATA') or Path.home())
    p=(base/'OntBreeding'/'DataComplete').resolve()
    check(p!=ROOT and ROOT not in p.parents,'DATA_DIRECTORY_INSIDE_SOFTWARE')
    return p

def approved_version(doc):
    d=doc['data'];v=d.get('latestVersion',d)
    check(d.get('persistentUrl','').casefold().endswith(M['doi'].casefold()) or str(d.get('persistentId','')).casefold()==('doi:'+M['doi']).casefold() or str(v.get('datasetPersistentId','')).casefold()==('doi:'+M['doi']).casefold(),'DATASET_ID_MISMATCH')
    check(str(v.get('versionNumber'))+'.'+str(v.get('versionMinorNumber'))==M['dataset_version'] and v.get('versionState')=='RELEASED','DATASET_VERSION_NOT_RELEASED_OR_CHANGED')
    lic=v.get('license') or {};lictext=json.dumps(lic,ensure_ascii=False).lower()
    check('etalab' in lictext and '2.0' in lictext,'PUBLISHER_LICENSE_MISMATCH')
    files=[]
    for entry in v.get('files',[]):
        f=entry.get('dataFile') or {}
        if M['filename'] not in (entry.get('label'),f.get('filename'),f.get('originalFileName')):continue
        checksums=[f.get('checksum') or {},f.get('originalFileChecksum') or {}]
        check(entry.get('restricted') is False and f.get('restricted',False) is False,'RESTRICTED_SOURCE')
        check(any(str(c.get('type','')).upper()=='MD5' and str(c.get('value','')).lower()==M['published_md5'] for c in checksums),'PUBLISHER_FILE_CHECKSUM_MISMATCH')
        check(type(f.get('id')) is int and f['id']>0,'INVALID_FILE_ID');files.append(f['id'])
    check(len(files)==1,'PUBLISHED_FILE_NOT_UNIQUE');return files[0]

def fetch(url, max_bytes):
    # Only fixed, publisher-controlled request URLs; no user input or credentials.
    check(url.startswith(M['catalog_origin']+'/api/'),'SOURCE_URL_NOT_ALLOWED')
    last=None
    for attempt in range(3):
        try:
            with urlopen(Request(url,headers={'User-Agent':'OntBreeding-DataComplete/1','Accept':'*/*'}),timeout=45) as r:
                check(urlsplit(r.geturl()).scheme=='https','INSECURE_REDIRECT')
                out=r.read(max_bytes+1);check(len(out)<=max_bytes,'SOURCE_TOO_LARGE');return out
        except Exception as e:last=e
        if attempt<2:time.sleep(2**attempt)
    raise RuntimeError('BLOCKED_NETWORK: '+type(last).__name__)

def acquire(stage):
    offline=ROOT/'default_data'
    if offline.exists():
        check(offline.is_dir() and not offline.is_symlink(),'INVALID_OFFLINE_PACK')
        metadata=offline/'publisher_metadata.json';source=offline/M['filename']
        check(metadata.is_file() and source.is_file() and not metadata.is_symlink() and not source.is_symlink(),'OFFLINE_PACK_INCOMPLETE')
        approved_version(load(metadata));check(md5(source)==M['published_md5'],'OFFLINE_SOURCE_MD5_MISMATCH')
        if M['expected_sha256']:check(sha(source)==M['expected_sha256'],'OFFLINE_SOURCE_SHA256_MISMATCH')
        raw=stage/M['filename'];shutil.copyfile(source,raw);shutil.copyfile(metadata,stage/'publisher_metadata.json');return raw
    url=M['catalog_origin']+'/api/datasets/:persistentId/versions/'+M['dataset_version']+'?'+urlencode({'persistentId':'doi:'+M['doi']})
    try:
        doc=json.loads(fetch(url,8*1024*1024));fid=approved_version(doc)
    except (RuntimeError,ValueError,KeyError):
        fallback=M['catalog_origin']+'/api/datasets/:persistentId/?'+urlencode({'persistentId':'doi:'+M['doi']})
        doc=json.loads(fetch(fallback,8*1024*1024));fid=approved_version(doc)
    # Dataverse version response may not include datasetPersistentId: use the documented version DOI property, never accept a different DOI.
    raw=stage/M['filename'];raw.write_bytes(fetch(M['catalog_origin']+'/api/access/datafile/'+str(fid)+'?format=original',20*1024*1024))
    check(md5(raw)==M['published_md5'],'SOURCE_MD5_MISMATCH')
    if M['expected_sha256']:check(sha(raw)==M['expected_sha256'],'SOURCE_SHA256_MISMATCH')
    write(stage/'publisher_metadata.json',doc)
    return raw

def recipe_record(raw):
    rows=read_rows(raw)
    recipe={'resource_id':M['resource_id'],'version':M['pack_version'],'source':{'file_name':M['filename'],'expected_sha256':sha(raw)},'parser':'dc_refpop_tree_v2','tables':[TABLE],'assembly':{'taxon':'Malus domestica'},'license':{'mode':'verified','permission':{'local_research':'ALLOW','local_display':'ALLOW','redistribute':'DENY','service_provision':'DENY','external_model_transfer':'DENY'}},'validation':{'expected_counts':{TABLE:len(rows)}},'semantic_status':'observed_tree_year_not_genetic_effect'}
    # This is a publisher-terms receipt, not an invented person's consent or a third-party signature.
    record={'resource_id':M['resource_id'],'accepted_by':'OntBreeding automated public-source policy','accepted_at':now(),'basis':M['attribution']+'; pinned publisher file; Etalab 2.0 terms checked against metadata; local research only','status':'VERIFIED','terms_url':M['license_url'],'terms_version':M['license_name'],'reviewed_at':now(),'source_sha256':sha(raw),'published_md5':M['published_md5'],'publisher_evidence':M['rights_evidence'],'redistribute':'DENY','external_model_transfer':'DENY','service_provision':'DENY'}
    return recipe,record

def install(root=None):
    root=Path(root or home()).resolve();check(ROOT not in root.parents and root!=ROOT,'DATA_ROOT_INSIDE_CODE');root.mkdir(parents=True,exist_ok=True)
    final=root/M['pack_version']
    if final.exists():return status(root)
    stage=Path(tempfile.mkdtemp(prefix='.dc-stage-',dir=root))
    try:
        raw=acquire(stage);rec,lic=recipe_record(raw);write(stage/'recipe.json',rec);write(stage/'publisher_terms.json',lic)
        db=stage/'observations.sqlite';res=manager.install(stage/'recipe.json',raw,db,stage/'publisher_terms.json',log=lambda *_:None)
        check(res.get('status')=='OK','RESOURCE_INSTALL_FAILED:'+str(res.get('reason','')))
        write(stage/'receipt.json',{'schema':'ontbreed.dc.receipt/1','pack_version':M['pack_version'],'manifest_sha256':sha(ROOT/'manifests/data_complete_default.json'),'source_sha256':sha(raw),'database_sha256':sha(db),'recipe_sha256':sha(stage/'recipe.json'),'license_sha256':sha(stage/'publisher_terms.json'),'metadata_sha256':sha(stage/'publisher_metadata.json'),'installed_at':now()})
        verify(stage);stage.rename(final);manager.write_integrity(final/'observations.sqlite')
        return status(root)
    finally:
        if stage.exists():shutil.rmtree(stage)

def verify(folder):
    folder=Path(folder);check(folder.is_dir(),'DEFAULT_DATA_NOT_INSTALLED')
    receipt=load(folder/'receipt.json');check(receipt.get('schema')=='ontbreed.dc.receipt/1' and receipt.get('pack_version')==M['pack_version'] and receipt.get('manifest_sha256')==sha(ROOT/'manifests/data_complete_default.json'),'PACK_VERSION_MISMATCH')
    for file,key in [(M['filename'],'source_sha256'),('observations.sqlite','database_sha256'),('recipe.json','recipe_sha256'),('publisher_terms.json','license_sha256'),('publisher_metadata.json','metadata_sha256')]:
        p=folder/file;check(p.is_file() and not p.is_symlink() and sha(p)==receipt.get(key),'PACK_CONTENT_MISMATCH:'+file)
    check(md5(folder/M['filename'])==M['published_md5'],'SOURCE_MD5_MISMATCH');approved_version(load(folder/'publisher_metadata.json'))
    if M['expected_sha256']:check(receipt['source_sha256']==M['expected_sha256'],'SOURCE_SHA256_MISMATCH')
    db=folder/'observations.sqlite';rec=load(folder/'recipe.json');lic=load(folder/'publisher_terms.json');check(rec['source']['expected_sha256']==receipt['source_sha256'] and lic['source_sha256']==receipt['source_sha256'],'SOURCE_RECEIPT_MISMATCH')
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
        check(c.execute('PRAGMA quick_check').fetchone()[0]=='ok','SQLITE_INTEGRITY')
        r=c.execute('SELECT r.source_sha256,r.recipe_sha256,r.license_json,r.status FROM rm_resource r JOIN rm_active a USING(resource_id,version) WHERE r.resource_id=? AND r.version=?',(M['resource_id'],M['pack_version'])).fetchone()
        check(r and r[0]==receipt['source_sha256'] and r[1]==receipt['recipe_sha256'] and r[3]=='ACTIVE','RESOURCE_REGISTRY_MISMATCH')
        l=json.loads(r[2]);check(l['record']==lic and l['mode']=='verified' and l['effective']==rec['license']['permission'],'RESOURCE_PERMISSION_MISMATCH')
        check(manager.verify_active_tables(c,M['resource_id'],M['pack_version'])['status']=='OK','TABLE_CONTENT_MISMATCH')
        lr=c.execute('SELECT record_json,record_sha256,status FROM rm_license WHERE resource_id=? AND version=?',(M['resource_id'],M['pack_version'])).fetchone()
        check(lr and json.loads(lr[0])==lic and lr[1]==manager.sha256_json(lic) and lr[2]=='verified','LICENSE_REGISTRY_MISMATCH')
        # Re-parse pinned publisher source independently, so even a recomputed local receipt cannot legitimize fabricated observations.
        expected=[(*row,M['pack_version']) for row in read_rows(folder/M['filename'])]
        actual=c.execute(f'SELECT source_row,year,country,orchard_row,position,genotype,management,ssc,acidity,source_version FROM {TABLE} ORDER BY source_row').fetchall()
        check(actual==expected,'SOURCE_TO_DB_PARITY_FAILED')
    return db,receipt

def status(root=None):
    folder=Path(root or home()).resolve()/M['pack_version'];db,r=verify(folder)
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        scopes=[{'year':y,'country':co,'management':m,'trees':n,'ssc_observed':s,'acidity_observed':a} for y,co,m,n,s,a in c.execute(f'SELECT year,country,management,COUNT(*),COUNT(ssc),COUNT(acidity) FROM {TABLE} GROUP BY year,country,management HAVING COUNT(ssc)>0 ORDER BY year,country,management')]
        check(bool(scopes),'NO_RESEARCH_SCOPE')
        n=c.execute(f'SELECT COUNT(*) FROM {TABLE}').fetchone()[0]
    check(sha(db)==r['database_sha256'],'DB_CHANGED_DURING_READ')
    return {'ok':True,'status':'DEFAULT_DATA_READY','pack_version':M['pack_version'],'source':M['attribution'],'doi':M['doi'],'license':M['license_name'],'source_sha256':r['source_sha256'],'database_sha256':r['database_sha256'],'rows':n,'scopes':scopes,'limits':['historical_graph_separate','genotype_marker_calls_not_installed','real_provider_not_tested','scientific_acceptance_not_established']}

def screen(db,year,country,management,direction,threshold,min_trees):
    check(type(year) is int and type(country) is str and management=='M1' and direction in ('at_most','at_least') and type(threshold) in (int,float) and math.isfinite(threshold) and 0<=threshold<=100 and type(min_trees) is int and 1<=min_trees<=20,'INVALID_RESEARCH_SCOPE')
    with contextlib.closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True)) as c:
        c.execute('PRAGMA query_only=ON');rows=c.execute(f'SELECT source_row,genotype,orchard_row,position,ssc,acidity FROM {TABLE} WHERE year=? AND country=? AND management=? ORDER BY genotype,source_row',(year,country,management)).fetchall()
    check(bool(rows),'SCOPE_NOT_PRESENT');groups={}
    for row in rows:groups.setdefault(row[1],[]).append(row)
    candidates=[];excluded={'insufficient_observed_trees':0,'threshold_not_met':0};eligible=[]
    for gid,rs in groups.items():
        observed=[x for x in rs if x[4] is not None]
        if len(observed)<min_trees:excluded['insufficient_observed_trees']+=1;continue
        avg=statistics.mean(x[4] for x in observed);eligible.append(avg)
        if not (avg>=threshold if direction=='at_least' else avg<=threshold):excluded['threshold_not_met']+=1;continue
        paired=[x[5] for x in observed if x[5] is not None]
        candidates.append({'genotype_source_id':gid,'ssc_mean_brix':avg,'n_ssc_trees':len(observed),'n_scope_trees':len(rs),'acidity_mean_g_l_paired':statistics.mean(paired) if paired else None,'n_paired_acidity':len(paired),'observations':[{'source_row':x[0],'orchard_row':x[2],'position':x[3],'ssc_brix':x[4],'acidity_g_l':x[5]} for x in observed]})
    candidates.sort(key=lambda x:((-1 if direction=='at_least' else 1)*x['ssc_mean_brix'],x['genotype_source_id']))
    return {'task':M['task'],'scope':{'year':year,'country':country,'management':management},'direction':direction,'threshold_brix':threshold,'min_observed_trees':min_trees,'source_tree_rows':len(rows),'source_genotypes':len(groups),'eligible_genotypes':len(eligible),'eligible_ssc_median_brix':statistics.median(eligible) if eligible else None,'excluded':excluded,'candidates':candidates,'total_candidates':len(candidates),'rule_states':{'measurement_scope':'SUPPORTED','material_identity':'UNKNOWN_OUTSIDE_SOURCE','marker_genotype_availability':'UNKNOWN_NOT_INSTALLED','parent_suitability':'UNKNOWN','causality':'UNKNOWN'},'scientific_acceptance':0,'semantic_status':'observational_screen_only','method':'unweighted mean of observed tree-year SSC per source genotype in one country/year/management; no missing-value imputation; acidity descriptive only on SSC-paired trees'}

def run(body,root=None):
    root=Path(root or home()).resolve();folder=root/M['pack_version'];db,r=verify(folder)
    check(set(body)=={'op','year','country','management','direction','threshold','min_trees','offset','limit'} and body['op']=='screen','INVALID_REQUEST')
    offset,limit=body['offset'],body['limit'];check(type(offset) is int and 0<=offset<=10000 and type(limit) is int and 1<=limit<=100,'INVALID_PAGE')
    result=screen(db,body['year'],body['country'],body['management'],body['direction'],body['threshold'],body['min_trees']);check(sha(db)==r['database_sha256'],'DB_CHANGED_DURING_READ')
    # A deterministic reproducibility receipt covers the FULL result, not just one page.
    result.update(source=M['attribution'],doi=M['doi'],source_sha256=r['source_sha256'],pack_version=M['pack_version'],algorithm_version='dc-screen/1',database_sha256=r['database_sha256'])
    result['result_sha256']=hashlib.sha256(json.dumps({k:v for k,v in result.items() if k!='database_sha256'},sort_keys=True,ensure_ascii=False,allow_nan=False).encode()).hexdigest()
    result['candidates']=result['candidates'][offset:offset+limit];result['offset']=offset;result['limit']=limit
    return {'ok':True,**result}

def accept(root=None):
    d=status(root);scope=max(d['scopes'],key=lambda x:x['ssc_observed']);base={'op':'screen','year':scope['year'],'country':scope['country'],'management':scope['management'],'direction':'at_least','min_trees':1,'offset':0,'limit':25}
    # Data-derived threshold range; not a biological recommendation.
    a=run({**base,'threshold':0},root);b=run({**base,'threshold':100},root);again=run({**base,'threshold':0},root)
    check(a['total_candidates']>0 and b['total_candidates']<a['total_candidates'] and a['result_sha256']==again['result_sha256'],'REAL_DATA_INTERVENTION_GATE_FAILED')
    return {'ok':True,'status':'DEFAULT_RESEARCH_DATA_AND_TASK_READY','rows':d['rows'],'scope':scope,'threshold_0_candidates':a['total_candidates'],'threshold_100_candidates':b['total_candidates'],'result_sha256':a['result_sha256'],'source_sha256':d['source_sha256'],'model':'NOT_TESTED','host_gui':'NOT_TESTED','scientific_acceptance':0}

def export_pack(out,review):
    # A maintainer may assemble the independently verified, versioned public-source pack.
    # Explicit documented review is required to publish it; no private graph/data are copied.
    decision=load(review);check(decision.get('schema')=='ontbreed.dc.publication-review/1' and decision.get('resource_id')==M['resource_id'] and decision.get('pack_version')==M['pack_version'] and decision.get('redistribution_approved') is True and all(isinstance(decision.get(k),str) and decision[k].strip() for k in ('reviewed_by','approval_ref','terms_ref')),'PUBLICATION_REVIEW_REQUIRED')
    folder=home()/M['pack_version'];db,r=verify(folder);accept();check(decision.get('source_sha256')==r['source_sha256'],'PUBLICATION_SOURCE_PIN_MISMATCH')
    out=Path(out).resolve();check(out.name=='default_data' and not out.exists() and ROOT not in out.parents,'NEW_EXTERNAL_DEFAULT_DATA_DIRECTORY_REQUIRED');out.mkdir(parents=True)
    for name in (M['filename'],'publisher_metadata.json'):shutil.copyfile(folder/name,out/name)
    write(out/'ATTRIBUTION.json',{'source':M['attribution'],'doi':M['doi'],'license':M['license_name'],'license_url':M['license_url'],'source_sha256':r['source_sha256'],'published_md5':M['published_md5'],'transformation':'none; original publisher file','pack_version':M['pack_version']})
    return {'ok':True,'status':'OFFLINE_PUBLIC_SOURCE_PACK_ASSEMBLED_NOT_PUBLISHED','source_sha256':r['source_sha256'],'files':3}

def inventory(roots):
    # No content or permission changes. Report exact recipe matches, never infer public rights.
    recipes=[]
    for p in sorted((ROOT/'data_recipes').glob('*.json')):
        try:r=load(p);s=r.get('source') or {};rid=r.get('resource_id');name=s.get('file_name');pin=s.get('expected_sha256')
        except Exception:continue
        if rid and name and pin:recipes.append((rid,name,pin))
    names={x[1] for x in recipes};found={n:[] for n in names}
    for root in roots:
        p=Path(root).resolve();check(p.is_dir(),'INVENTORY_ROOT_INVALID')
        for child in p.rglob('*'):
            if child.name in names and not child.is_symlink() and not getattr(child,'is_junction',lambda:False)():found[child.name].append(child)
    out=[]
    for rid,n,pin in recipes:
        hits=[]
        for p in found[n]:
            try:
                if p.is_dir():check(not any(x.is_symlink() or getattr(x,'is_junction',lambda:False)() for x in p.rglob('*')),'LINKED_BUNDLE')
                if manager.sha256_path(p)==pin:hits.append(str(p))
            except (OSError,ValueError):pass
        out.append({'resource_id':rid,'identity':'EXACT_SOURCE_FOUND' if hits else 'MISSING_OR_DIFFERENT_VERSION','matches':hits,'redistribution':'REVIEW_REQUIRED','license':'REVIEW_REQUIRED'})
    from scripts.product_live_setup import PINS
    graph_hits={k:[] for k in PINS}
    for root in roots:
        for p in Path(root).resolve().rglob('*'):
            if not p.is_file() or p.is_symlink():continue
            for key,(name,size,pin) in PINS.items():
                try:
                    if p.name==name and p.stat().st_size==size and sha(p)==pin:graph_hits[key].append(str(p))
                except OSError:pass
            if p.suffix.lower()=='.zip':
                try:
                    with zipfile.ZipFile(p) as z:
                        for info in z.infolist():
                            for key,(name,size,pin) in PINS.items():
                                if info.filename.replace('\\','/').rsplit('/',1)[-1]==name and info.file_size==size and hashlib.sha256(z.read(info)).hexdigest()==pin:graph_hits[key].append(str(p)+'!'+info.filename)
                except (OSError,ValueError,RuntimeError,zipfile.BadZipFile):pass
    graphs=[{'asset':k,'identity':'EXACT_SOURCE_FOUND' if hits else 'MISSING_OR_DIFFERENT_VERSION','matches':hits,'display_rights':'REVIEW_REQUIRED','redistribution':'REVIEW_REQUIRED'} for k,hits in graph_hits.items()]
    return {'status':'INVENTORY_ONLY_NOT_PERMISSION','resources':out,'historical_graph_assets':graphs}

def main():
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True)
    s.add_parser('install');s.add_parser('status');s.add_parser('accept');s.add_parser('worker');q=s.add_parser('inventory');q.add_argument('--root',action='append',required=True);q.add_argument('--out',required=True);q=s.add_parser('export-pack');q.add_argument('--out',required=True);q.add_argument('--rights-review',required=True)
    a=p.parse_args()
    try:
        if a.cmd=='inventory':
            out=Path(a.out).resolve();check(not out.exists() and ROOT not in out.parents,'INVENTORY_OUTPUT_MUST_BE_NEW_AND_EXTERNAL');write(out,inventory(a.root));r={'ok':True,'status':'INVENTORY_WRITTEN_PRIVATE'}
        elif a.cmd=='export-pack':r=export_pack(a.out,a.rights_review)
        elif a.cmd=='worker':
            b=json.loads(sys.stdin.read(16000));r=status() if b=={'op':'status'} else run(b)
        else:r=install() if a.cmd=='install' else accept() if a.cmd=='accept' else status()
        print(json.dumps(r,ensure_ascii=True,allow_nan=False));return 0
    except Exception as e:
        print(json.dumps({'ok':False,'status':'BLOCKED','error':str(e)[:350]},ensure_ascii=True));return 2
if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1] in ('install','status','accept','worker'):
        from scripts.data_complete_genotype import main as zenodo_main
        raise SystemExit(zenodo_main())
    if len(sys.argv)>1 and sys.argv[1]=='--inrae':sys.argv.pop(1)
    elif len(sys.argv)>1 and sys.argv[1]=='export-pack':raise SystemExit('Zenodo offline source already bundled; legacy export requires --inrae')
    raise SystemExit(main())
