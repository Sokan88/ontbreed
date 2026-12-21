import unittest,tempfile,sqlite3,json,os,stat,csv
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from resource_manager.manager import sha256_json,sha256_file,install,write_integrity
from resource_manager.actions import _permission
from resource_manager.native_cutover import build,ro
from resource_manager.parsers_qtl_catalog import COLUMNS
from scripts.rc29_patch6 import registry,coverage,license_parity,order_jobs,make_plan,read,genotype_bridge_audit,history_test
from scripts.rc29_local_probes import execute,graph_probe,connection
from scripts.rc29_clone_cutover import compare
from engine.provider import Provider
from network_runtime.dynamic_network import same_assembly,graph
import test_rc29_cutover as cutover_fixture

def typed_fixture(path):
    with closing(sqlite3.connect(path)) as c:
        for rid,ver in c.execute('SELECT resource_id,version FROM rm_active').fetchall():
            rec={'resource_id':rid,'basis':'SYNTHETIC TEST_ONLY','accepted_by':'fixture','accepted_at':'test','local_research':True}
            lic={'record':rec,'mode':'user_attestation','effective':{'local_research':'USER_ATTESTED_LOCAL_RESEARCH','redistribute':'DENY','external_model_transfer':'DENY','service_provision':'DENY'}}
            c.execute('UPDATE rm_resource SET license_json=? WHERE resource_id=? AND version=?',(json.dumps(lic),rid,ver))
            c.execute('INSERT OR REPLACE INTO rm_license VALUES (?,?,?,?,?,?)',(rid,ver,json.dumps(rec),sha256_json(rec),'test','user_attestation'))
        c.commit()
    write_integrity(path)

class Patch6(unittest.TestCase):
    def test_catalog_preserves_rows_and_denies_transport(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);src=p/'qtl.tsv';db=p/'db.sqlite';r=p/'recipe.json';lic=p/'lic.json'
            vals=['']*len(COLUMNS);vals[COLUMNS.index('Organism')]='Prunus persica';vals[COLUMNS.index('Location')]='unverified:1..2';vals[COLUMNS.index('P value')]='unknown';vals[COLUMNS.index('Citation')]='fixture\tquoted'
            with src.open('w',newline='',encoding='utf8') as f:
                w=csv.writer(f,delimiter='\t');w.writerow(['#',*COLUMNS]);w.writerow(['repeat',*vals]);w.writerow(['repeat',*vals])
            r.write_text(json.dumps({'resource_id':'gdr_qtl_catalog','version':'test','parser':'gdr_qtl_catalog_tsv','source':{'expected_sha256':sha256_file(src)},'tables':['gdr_qtl_catalog'],'license':{'mode':'user_attestation'}}))
            lic.write_text(json.dumps({'resource_id':'gdr_qtl_catalog','basis':'TEST_ONLY','accepted_by':'fixture','accepted_at':'test','local_research':True}))
            self.assertEqual(install(r,src,db,lic)['status'],'OK');a=Provider(db).qtl_catalog_query(1);self.assertEqual(a['record']['Organism'],'Prunus persica');self.assertEqual(a['record']['Location'],'unverified:1..2');self.assertEqual(a['record']['Citation'],'fixture\tquoted');self.assertFalse(a['scientific_claim_approved']);self.assertEqual(Provider(db).qtl_catalog_query(2)['status'],'OK');self.assertEqual(Provider(db).qtl_catalog_query(1,'model_transfer')['status'],'BLOCKED')
            with closing(ro(db)) as c:self.assertEqual(c.execute("SELECT count(*) FROM sqlite_master WHERE name='apple_qtl'").fetchone()[0],0)
            h=sha256_file(db);self.assertEqual(Provider(db).qtl_catalog_query(0)['status'],'BLOCKED');self.assertEqual(sha256_file(db),h)
    def test_registry_and_coverage(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);src=cutover_fixture.Cutover().fixture(p);typed_fixture(src);reg=registry(src)
            self.assertTrue(all(v['record_consistent'] and v['verified'] for v in reg.values()));self.assertTrue(all(v['test_only_detected'] for v in reg.values()))
            cov=coverage(reg);self.assertEqual(cov['feature_count'],151);self.assertEqual(cov['route_count'],19);self.assertTrue(cov['baseline_ids_consistent']);self.assertTrue(all(x['execution']=='NOT_TESTED' for x in cov['features']))
            self.assertEqual(license_parity(reg,reg)['status'],'PASS_RECORDED_LICENSE_INHERITANCE');self.assertEqual(license_parity(reg,reg)['legal_clearance'],'NOT_ESTABLISHED')
            bad=json.loads(json.dumps(reg));bad['gddh13_marker']['effective']['redistribute']='ALLOW';self.assertEqual(license_parity(reg,bad)['status'],'BLOCKED')
            with closing(sqlite3.connect(src)) as c:c.execute("UPDATE rm_license SET record_sha256='wrong' WHERE resource_id='gddh13_marker'");c.commit()
            self.assertFalse(registry(src)['gddh13_marker']['record_consistent'])
    def test_permission_unknown_and_explicit_deny(self):
        for val in ('UNKNOWN','NONSENSE','UNVERIFIED','DENY',''):
            self.assertEqual(_permission(json.dumps({'effective':{'local_research':val}}),'local_display')['status'],'BLOCKED')
        self.assertEqual(_permission(json.dumps({'effective':{'local_research':'ALLOW','local_display':'DENY'}}),'local_display')['status'],'BLOCKED')
        self.assertEqual(_permission(json.dumps({'effective':{'local_research':'USER_ATTESTED_LOCAL_RESEARCH'}}),'local_display')['status'],'OK')
    def test_order_and_plan(self):
        jobs={'a':(None,{'requires':['base']}),'b':(None,{'requires':['a']}),'c':(None,{'requires':['missing']})}
        self.assertEqual(order_jobs(jobs,{'base'}),(['a','b'],['c']))
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);src=cutover_fixture.Cutover().fixture(p);typed_fixture(src);f=p/'plan.json';make_plan(src,f);r=read(f);self.assertEqual(r['source_sha256'],sha256_file(src));self.assertIn('gdr_qtl_apple',[x['resource_id'] for x in r['install']]);self.assertIn('gdr_qtl_catalog',[x['resource_id'] for x in r['install']]);self.assertTrue(all(x['source'] is None and x['license_record'] is None for x in r['install']))
    def test_local_operation_graph_and_history(self):
        with tempfile.TemporaryDirectory() as td,patch.dict(os.environ,{},clear=False):
            p=Path(td);src=cutover_fixture.Cutover().fixture(p);typed_fixture(src);reg=registry(src);d=p/'new.sqlite';old=p/'old.sqlite';r=build(src,d);r0=build(src,old)
            try:
                os.environ.update(ONTBREED_NATIVE_PIN=r['native_sha256'],ONTBREED_NATIVE_PATH=str(d),ONTBREED_NATIVE_LOCAL_TEST='1',ONTBREED_NATIVE_CACHE='1')
                reg_b=registry(d);self.assertEqual(license_parity(reg,reg_b)['status'],'PASS_RECORDED_LICENSE_INHERITANCE')
                x=execute(src,d,reg,reg_b);self.assertEqual(x['checks']['marker']['status'],'PASS_EXECUTED_LOCAL_OPERATION',x);self.assertEqual(x['checks']['expression']['status'],'DATA_GAP_OR_PERMISSION_BLOCKED')
                with closing(connection(d,reg_b)) as c:
                    with self.assertRaises(sqlite3.DatabaseError):c.execute('SELECT * FROM rm_license').fetchall()
                    with self.assertRaises(sqlite3.DatabaseError):c.execute('DROP TABLE native_marker_record')
                g=graph_probe(src,d,reg,reg_b,coverage(reg)['research_routes'] and [x['id'] for x in coverage(reg)['research_routes']]);self.assertEqual(g['status'],'PASS_LOCAL_GRAPH_AND_FRAMEWORK',g)
                r0['parity']=compare(src,old,r0['native_sha256'],['GDRM:1'],[]);rf=p/'prev.json';rf.write_text(json.dumps(r0));w=p/'history';w.mkdir()
                hist=history_test(src,r['source_sha256'],old,rf,d,r['native_sha256'],reg_b,'GDRM:1',w);self.assertEqual(hist['status'],'PASS_LOCAL_THREE_SNAPSHOT_ROLLBACK',hist)
                self.assertEqual(len(hist['transitions']),5);self.assertTrue(hist['restored_original'])
            finally:
                for f in (d,old):f.chmod(stat.S_IREAD|stat.S_IWRITE)
    def test_dynamic_scope(self):
        a={'assembly_id':'a','taxon':'apple','coordinate_system':'x'};self.assertTrue(same_assembly(a,a));self.assertFalse(same_assembly(a,{**a,'assembly_id':'b'}));self.assertFalse(same_assembly(a,{**a,'taxon':'pear'}));self.assertFalse(same_assembly(a,{**a,'coordinate_system':None}))
if __name__=='__main__':unittest.main()
