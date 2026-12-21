"""Software-only fixtures. No fixture is bundled as a default dataset or accepted by real source pin."""
import hashlib,json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from scripts import data_complete as dc
from resource_manager.parsers_refpop_dc import read_rows,TABLE
DATA=('Year\tCountry\tRow\tPosition\tGenotype\tManagement\tSugar\tAcidity\n'
      '2018\tFRA\t1\t1\tTEST_A\tM1\t12\t3\n'
      '2018\tFRA\t1\t2\tTEST_A\tM1\t16\t5\n'
      '2018\tFRA\t1\t3\tTEST_B\tM1\t10\tNA\n'
      '2018\tFRA\t1\t4\tTEST_B\tM1\t14\t4\n'
      '2018\tFRA\t1\t5\tTEST_C\tM1\tNA\t4\n'
      '2019\tFRA\t1\t1\tTEST_A\tM1\t22\t4\n').encode()
class DC(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.root=self.p/'data';self.m=dict(dc.M);self.m['published_md5']=hashlib.md5(DATA).hexdigest();self.m['expected_sha256']=hashlib.sha256(DATA).hexdigest();self.meta={'data':{'datasetPersistentId':'doi:'+self.m['doi'],'versionNumber':2,'versionMinorNumber':0,'versionState':'RELEASED','license':{'name':'Etalab Open License 2.0'},'files':[{'label':self.m['filename'],'restricted':False,'dataFile':{'id':1,'checksum':{'type':'MD5','value':self.m['published_md5']}}}]}}
        self.mp=patch.object(dc,'M',self.m);self.mp.start();self.orig_acquire=dc.acquire;self.acquire=patch.object(dc,'acquire',side_effect=self.acquire_fixture);self.acquire.start();self.fetch=patch.object(dc,'fetch',side_effect=lambda url,max_bytes:json.dumps(self.meta).encode() if '/datasets/' in url else DATA);self.fetch.start()
    def acquire_fixture(self,stage):
        # Exercise the real metadata + download logic but never consume bundled real data.
        from unittest.mock import patch
        original=Path.exists
        with patch.object(Path,'exists',lambda p:False if p==dc.ROOT/'default_data' else original(p)):
            return self.orig_acquire(stage)
    def tearDown(self):self.fetch.stop();self.acquire.stop();self.mp.stop();self.tmp.cleanup()
    def install(self):return dc.install(self.root)
    def req(self,**k):return {'op':'screen','year':2018,'country':'FRA','management':'M1','direction':'at_least','threshold':13,'min_trees':2,'offset':0,'limit':25,**k}
    def test_real_parser_manager_roundtrip_fixture(self):
        d=self.install();self.assertEqual(d['rows'],6);r=dc.run(self.req(),self.root);self.assertEqual(r['total_candidates'],1);c=r['candidates'][0];self.assertEqual(c['ssc_mean_brix'],14);self.assertEqual(c['acidity_mean_g_l_paired'],4);self.assertEqual(len(c['observations']),2);self.assertEqual(r['excluded'],{'insufficient_observed_trees':1,'threshold_not_met':1});self.assertEqual(r['rule_states']['parent_suitability'],'UNKNOWN')
    def test_threshold_intervention(self):
        self.install();a=dc.run(self.req(threshold=11),self.root);b=dc.run(self.req(threshold=15),self.root);self.assertEqual((a['total_candidates'],b['total_candidates']),(2,0));self.assertNotEqual(a['result_sha256'],b['result_sha256']);self.assertTrue(dc.accept(self.root)['ok'])
    def test_independent_db_same_scientific_digest(self):
        self.install();dc.install(self.p/'second');a=dc.run(self.req(),self.root);b=dc.run(self.req(),self.p/'second');self.assertEqual(a['result_sha256'],b['result_sha256'])
    def test_idempotent_install(self):
        a=self.install();b=self.install();self.assertEqual(a['database_sha256'],b['database_sha256'])
    def test_missing_pack(self):
        with self.assertRaises(ValueError):dc.status(self.root)
    def test_tampered_db(self):
        self.install();db=self.root/self.m['pack_version']/'observations.sqlite';c=sqlite3.connect(db);c.execute(f'UPDATE {TABLE} SET ssc=99');c.commit();c.close()
        with self.assertRaisesRegex(ValueError,'PACK_CONTENT_MISMATCH'):dc.run(self.req(),self.root)
    def test_wrong_licence(self):
        self.meta['data']['license']='Not open'
        with self.assertRaisesRegex(ValueError,'PUBLISHER_LICENSE_MISMATCH'):self.install()
    def test_wrong_checksum(self):
        self.meta['data']['files'][0]['dataFile']['checksum']['value']='0'*32
        with self.assertRaisesRegex(ValueError,'CHECKSUM_MISMATCH'):self.install()
    def test_network_fail_closed(self):
        with patch.object(dc,'fetch',side_effect=RuntimeError('BLOCKED_NETWORK')):
            with self.assertRaises(RuntimeError):self.install()
        self.assertFalse((self.root/self.m['pack_version']).exists())
    def test_invalid_request(self):
        self.install()
        with self.assertRaises(ValueError):dc.run(self.req(path='private'),self.root)
        with self.assertRaises(ValueError):dc.run(self.req(country='ABSENT'),self.root)
    def test_duplicate_tree_year(self):
        p=self.p/'bad.tsv';p.write_bytes(DATA+DATA.splitlines(keepends=True)[1]);self.assertRaises(ValueError,read_rows,p)
    def test_no_release_rights_from_inventory(self):
        r=dc.inventory([self.p]);self.assertTrue(all(x['redistribution']=='REVIEW_REQUIRED' for x in r['resources']))
    def test_production_pin_does_not_accept_fixture(self):
        with patch.object(dc,'M',dict(self.m,published_md5='2d4fbcf6790204e4daf5daa7017900c5',expected_sha256=None)):
            with self.assertRaises(ValueError):self.install()
if __name__=='__main__':unittest.main()
