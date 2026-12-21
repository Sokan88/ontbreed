"""Software-only tests with explicit synthetic fixtures. No scientific or permission claims."""
import hashlib,json,os,tempfile,unittest,datetime,zipfile,sys,subprocess
from pathlib import Path
from unittest.mock import patch
from scripts import product_live_result as r,product_live_setup as s
from scripts.rc29_patch7b_batch5b_worker import save_private
from engine.p7b5_tasks import screen,stratum
from engine.p7b5b_orchestrator import execute,TASK

class ProductLiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.pin='a'*64;self.job='b'*32;env=patch.dict(os.environ,{'ONTBREED_LIVE_RECEIPTS':'1'});env.start();self.addCleanup(env.stop)
    def real_algorithm_fixture(self,threshold):
        rows=[('TEST_A','Prunus persica','SSC',2,'Brix',2020,'site',None,'observed','P'),('TEST_B','Prunus persica','SSC',4,'Brix',2020,'site',None,'observed','P')]
        task={'task':TASK,'scope':list(stratum(rows[0])),'direction':'at_most','threshold':threshold,'lookup_genotype':False}
        g={'phenotype_source':'TEST','phenotype_license':'TEST','phenotype_pin':self.pin,'genotype_lookup_allowed':False}
        def runner(*args,scope,direction,threshold,db=None):return screen(rows,scope,direction,threshold,{'vanderzande':'V','crump':'C','peach':'P'})
        return dict(execute(task,g,runner),job_id=self.job,dispatch_approval_pin=self.pin)
    def test_actual_screen_projection_data_intervention(self):
        a=r.projection(self.real_algorithm_fixture(3),0,50);b=r.projection(self.real_algorithm_fixture(1),0,50)
        self.assertEqual(a['total_candidates'],1);self.assertEqual(a['candidates'][0]['source_value'],2);self.assertEqual(b['total_candidates'],0);self.assertEqual(b['decision']['state'],'NO_SOURCE_THRESHOLD_CANDIDATES')
    def test_saved_real_result_receipt_and_tamper(self):
        p=save_private(str(self.root),self.job,self.real_algorithm_fixture(3));out,h=r.receipt(self.root,self.job,self.pin);self.assertEqual(out['job_id'],self.job);self.assertEqual(h,hashlib.sha256(p.read_bytes()).hexdigest())
        p.write_bytes(p.read_bytes()+b' ')
        with self.assertRaises(ValueError):r.receipt(self.root,self.job,self.pin)
    def test_wrong_grant_or_not_final(self):
        save_private(str(self.root),self.job,self.real_algorithm_fixture(3))
        with self.assertRaises(ValueError):r.receipt(self.root,self.job,'c'*64)
        with self.assertRaises(ValueError):r.projection({'schema':'ontbreed.b5b2.first/1'},0,50)
    def test_unknown_identity_kept_and_pagination(self):
        a=r.projection(self.real_algorithm_fixture(10),1,1);self.assertEqual(a['total_candidates'],2);self.assertEqual(len(a['candidates']),1);self.assertEqual(a['material_identity'],'UNKNOWN');self.assertFalse(a['effect_estimation_allowed'])
        report=self.real_algorithm_fixture(10);report['result']['candidates'][0]['material_identity']='SUPPORTED'
        with self.assertRaises(ValueError):r.projection(report,0,50)
    def test_display_grant_is_separate_and_expiring(self):
        with self.assertRaises(PermissionError):r.display_policy({},self.pin)
        policy={'schema':'ontbreed.product-live.local-display/1','enabled':True,'local_grant_sha256':self.pin,'destination':'AUTHENTICATED_LOCAL_OPERATOR_UI_ONLY','local_ui_display_rights_reviewed':True,'service_provision':'DENY','redistribute':'DENY','external_model_transfer':'DENY','approved_by':'schema unit test','approval_ref':'schema unit test','source_terms_ref':'schema unit test','expires_at':'2099-01-01T00:00:00Z'}
        # This is an in-memory schema test only, not a valid source rights decision.
        with patch.object(r,'read_pinned',return_value=policy):self.assertEqual(r.display_policy({},self.pin),policy)
        with patch.object(r,'read_pinned',return_value={**policy,'expires_at':'2000-01-01T00:00:00Z'}):
            with self.assertRaises(PermissionError):r.display_policy({},self.pin)
        with patch.object(r,'read_pinned',return_value={**policy,'external_model_transfer':'ALLOW'}):
            with self.assertRaises(PermissionError):r.display_policy({},self.pin)
    def test_real_graph_import_mechanics_test_bytes_only(self):
        b=b'TEST ONLY';h=hashlib.sha256(b).hexdigest();z=self.root/'src.zip';a=self.root/'auth.json';out=self.root/'out'
        with zipfile.ZipFile(z,'w') as f:f.writestr('nested/graph.json',b);f.writestr('../../unused.txt','not extracted')
        a.write_text(json.dumps({'schema':'ontbreed.p7r.local-display/1','local_display_only':True,'external_model_transfer':False,'redistribution':False,'approved_by':'TEST ONLY','approval_ref':'TEST ONLY','assets':{'tree':{'local_display':True,'sha256':h,'basis':'TEST ONLY'}}}))
        with patch.dict(s.PINS,{'tree':('graph.json',len(b),h)},clear=True):
            self.assertEqual(s.import_graphs([z],a,out)['status'],'EXACT_AUTHORIZED_ASSETS_IMPORTED');self.assertEqual((out/'graph.json').read_bytes(),b);self.assertFalse((self.root/'unused.txt').exists());self.assertEqual(s.graph_status(out)['tree'],'EXACT_LOCAL_DISPLAY_READY')
            (out/'graph.json').write_bytes(b'changed');self.assertEqual(s.graph_status(out)['tree'],'BLOCKED_MISSING_OR_UNAPPROVED')
    def test_graph_without_rights_blocks(self):
        with self.assertRaises(ValueError):s.graph_rights({'schema':'ontbreed.p7r.local-display/1'})
    def test_worker_missing_grant_no_stdout(self):
        env={k:v for k,v in os.environ.items() if not k.startswith('ONTBREED_')};p=subprocess.run([sys.executable,'-I',str(Path(r.__file__))],input=b'{"op":"scopes"}',capture_output=True,env=env,timeout=30);self.assertNotEqual(p.returncode,0);self.assertEqual(p.stdout,b'')
    def test_path_inside_repo_refused(self):
        with self.assertRaises(ValueError):s.local(s.ROOT/'package.json')
    def test_request_no_arbitrary_path(self):
        with patch.object(r,'context',return_value=({}, {}, {})):
            with self.assertRaises((KeyError,ValueError)):r.handle({'op':'report','path':'../../secret'}, {'ONTBREED_B5B_LOCAL_CONFIG_SHA256':self.pin})
if __name__=='__main__':unittest.main()
