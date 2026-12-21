"""Build a new isolated native resource DB from a registered staging snapshot.
No changes to source, no generated permission, no production cutover.
"""
import argparse,json,sys,time,sqlite3
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from resource_manager.manager import install,sha256_file,verify_active_tables
from resource_manager.parsers_native import TABLES,E,M,G,registered
from resource_manager.actions import _open_readonly
from engine.provider import Provider

def storage(c):
    try:return dict(c.execute('SELECT name,sum(pgsize) FROM dbstat GROUP BY name'))
    except sqlite3.DatabaseError:return None

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--staging-db',required=True);p.add_argument('--native-db',required=True);p.add_argument('--license-record',required=True);p.add_argument('--report',required=True);a=p.parse_args()
    src,dst,out=map(lambda x:Path(x).resolve(),(a.staging_db,a.native_db,a.report));recipe=out.with_suffix('.recipe.json')
    if len({src,dst,out,recipe})!=4 or any(x.exists() for x in (dst,out,recipe)):raise ValueError('all outputs must be new, distinct paths')
    if any(Path(str(src)+s).exists() for s in ('-wal','-journal','-shm')):raise ValueError('close source writers/checkpoint staging DB first')
    t=time.monotonic();h=sha256_file(src);c,err=_open_readonly(src)
    if err:raise ValueError(err['reason'])
    with closing(c):
        c.execute('BEGIN');registered(c,'rc29_marker_bridge',[M,E]);registered(c,'gddh13_marker',[G]);before=storage(c)
    rec={'resource_id':'rc29_native_storage','version':'rc29-native-v1-'+h[:12],'source':{'expected_sha256':h,'file_name':src.name,'redistribution':'DENY'},'parser':'rc29_native_storage','tables':TABLES,'license':{'mode':'user_attestation','permission':{'local_research':'ALLOW','redistribute':'DENY','external_model_transfer':'DENY','service_provision':'DENY'}},'indexes':[{'name':'native_mapping_marker','table':TABLES[3],'columns':['marker_id']},{'name':'native_marker_id','table':TABLES[0],'columns':['marker_id']},{'name':'native_gdr_marker_id','table':TABLES[5],'columns':['marker_id']}]}
    out.parent.mkdir(parents=True,exist_ok=True)
    with recipe.open('x',encoding='utf-8') as f:json.dump(rec,f,indent=2)
    result=install(recipe,src,dst,a.license_record)
    report={'status':result['status'],'install':result,'source_unchanged':sha256_file(src)==h,'source_sha256':h,'source_dbstat':{k:before.get(k) for k in (E,M,G)} if before else None,'elapsed_s':time.monotonic()-t,'production_migration':False}
    if result['status']=='OK':
        c,err=_open_readonly(dst)
        if err:raise ValueError(err['reason'])
        with closing(c):
            after=storage(c);report['native_dbstat']=after;report['native_db_bytes']=dst.stat().st_size;report['integrity']=verify_active_tables(c,rec['resource_id'],rec['version']);report['sqlite_integrity']=c.execute('PRAGMA integrity_check').fetchone()[0]
            report['source_records']=c.execute('SELECT count(*) FROM native_source_record').fetchone()[0];report['evidence_rows']=c.execute('SELECT count(*) FROM native_mapping_evidence').fetchone()[0]
        if before and after:
            old=sum(before[k] for k in (E,M,G));new=sum(v for k,v in after.items() if k.startswith('native_') or k.startswith('sqlite_autoindex_native_'));report['storage_comparison']={'old_three_table_bytes_excluding_indexes':old,'native_tables_and_indexes_bytes':new,'fraction_saved':1-new/old}
        pr=Provider(dst);report['provider_tests']={}
        for k,i in [('marker_evidence',1),('marker_candidate',1),('gdr_marker','GDRM:1')]:
            start=time.monotonic();x=pr.native_query(k,i,1);report['provider_tests'][k]={a:x.get(a) for a in ('status','count_total','integrity_verified','scientific_claim_approved','semantic_status')};report['provider_tests'][k]['elapsed_s']=time.monotonic()-start
        report['external_transfer_status']=pr.native_query('marker_evidence',1,purpose='model_transfer')['status']
        if not report['source_unchanged'] or report['integrity']['status']!='OK' or report['sqlite_integrity']!='ok' or report['external_transfer_status']!='BLOCKED' or any(x['status']=='BLOCKED' for x in report['provider_tests'].values()):report['status']='BLOCKED'
    with out.open('x',encoding='utf-8') as f:json.dump(report,f,indent=2,ensure_ascii=False)
    print('Native prototype:',report['status'],'report:',out)
    return 0 if report['status']=='OK' else 1
if __name__=='__main__':raise SystemExit(main())
