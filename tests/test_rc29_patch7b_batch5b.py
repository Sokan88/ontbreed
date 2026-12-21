import hashlib,json,tempfile,unittest,subprocess,sys,os
from pathlib import Path
from engine.p7b5b_orchestrator import TASK,validate_task,execute
from engine.p7b5_tasks import screen,stratum
from scripts.rc29_patch7b_batch5b_worker import validate_grant,read_grant,save_private,SCHEMA
L={'vanderzande':'V','crump':'C','peach':'P'}
def row(a,v):return (a,'Prunus persica','SSC',v,'Brix',2020,'site',None,'observed','P')
class HybridTests(unittest.TestCase):
    def setUp(self):
        self.rows=[row('private_A',2),row('private_B',4)]
        self.task={'task':TASK,'scope':list(stratum(self.rows[0])),'direction':'at_most','threshold':3,'lookup_genotype':False}
        self.calls=[];self.grant={'phenotype_source':'src','phenotype_license':'license','phenotype_pin':'pin','db':'db','genotype_lookup_allowed':True}
    def runner(self,*args,scope,direction,threshold,db=None):
        self.calls.append(db);r=screen(self.rows,scope,direction,threshold,L)
        if db:r['genotype_candidate_matching']=[{'dataset':'D','candidate_matches':{'private_A':'EXACT_SOURCE_LABEL_CANDIDATE','private_B':'NO_MATCH'}}]
        return r
    def run_task(self):return execute(self.task,self.grant,self.runner)
    def test_actual_screen_and_private_next_step(self):
        r=self.run_task();self.assertEqual(r['result']['candidates'][0]['accession'],'private_A');self.assertEqual(r['decision']['next_action'],'REQUEST_GENOTYPE_ROSTER_CHECK');self.assertEqual(self.calls,[None]);self.assertFalse(r['boundary']['effect_estimation_allowed'])
    def test_real_data_changes_next_operation(self):
        self.task['lookup_genotype']=True
        r=self.run_task();self.assertEqual(self.calls,[None,'db']);self.assertEqual(r['decision']['state'],'GENOTYPE_LABEL_CANDIDATES_REQUIRE_REVIEW')
        self.rows=[row('private_A',8),row('private_B',9)];self.calls=[];r=self.run_task();self.assertEqual(self.calls,[None]);self.assertEqual(r['decision']['state'],'NO_SOURCE_THRESHOLD_CANDIDATES')
    def test_no_scope_is_not_negative_scientific_claim(self):
        self.task['scope'][2]='different';r=self.run_task();self.assertEqual(r['decision']['next_action'],'VERIFY_SOURCE_SCOPE');self.assertEqual(r['boundary']['scientific_acceptance'],0)
    def test_no_match(self):
        self.task['lookup_genotype']=True;self.task['direction']='at_least';r=self.run_task();self.assertEqual(r['decision']['state'],'NO_EXACT_GENOTYPE_LABEL_FOR_SELECTED_MATERIALS')
    def test_join_permission_precedes_read(self):
        self.grant['genotype_lookup_allowed']=False;self.task['lookup_genotype']=True
        with self.assertRaises(PermissionError):self.run_task()
        self.assertEqual(self.calls,[])
    def test_changed_screen_before_join_rejected(self):
        self.task['lookup_genotype']=True
        def changed(*a,**kw):
            r=self.runner(*a,**kw)
            if kw['db']:r['source_accessions']+=1
            return r
        with self.assertRaises(ValueError):execute(self.task,self.grant,changed)
    def test_exact_scope_and_no_extra_fields(self):
        for invalid in ({**self.task,'db':'secret'},{**self.task,'threshold':True},{**self.task,'threshold':float('inf')},{**self.task,'scope':['Malus domestica']},{**self.task,'lookup_genotype':'yes'}):
            with self.assertRaises((ValueError,TypeError)):validate_task(invalid)
    def test_private_output_atomic_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            job='a'*32;r=self.run_task();p=save_private(d,job,r);self.assertEqual(json.loads(p.read_text())['result']['candidates'][0]['accession'],'private_A')
            with self.assertRaises(FileExistsError):save_private(d,job,{'bad':True})
            self.assertEqual(len(list(Path(d).iterdir())),1)
    def test_no_grant_worker_never_reads_data(self):
        worker=Path(__file__).resolve().parents[1]/'scripts/rc29_patch7b_batch5b_worker.py';env={k:v for k,v in os.environ.items() if not k.startswith('ONTBREED_B5B_')}
        p=subprocess.run([sys.executable,'-I',str(worker)],input=b'{}',capture_output=True,env=env,timeout=15);self.assertEqual(p.returncode,3);self.assertEqual(p.stdout,b'');self.assertEqual(p.stderr,b'')
    def test_rights_grant_not_default(self):
        with self.assertRaises(PermissionError):validate_grant({'schema':SCHEMA,'enabled':False})
    def test_pinned_rights_and_source_path(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d);src=base/'input';out=base/'output';src.mkdir();out.mkdir();lic=base/'license.json';lic.write_text('{}');p=base/'grant.json'
            g=dict(schema=SCHEMA,enabled=True,approved_by='synthetic fixture',approval_ref='TEST ONLY',basis='synthetic test not real approval',local_invocation_rights_reviewed=True,resource='phenotype_apple_bundle',operation=TASK,execution_context='USER_OPERATED_LOCAL_SUBPROCESS',host_database_mount=False,service_provision='DENY',redistribute='DENY',external_model_transfer='DENY',result_destination='OPERATOR_PRIVATE_FILE_ONLY',genotype_lookup_allowed=False,genotype_approval_ref=None,phenotype_source=str(src),phenotype_license=str(lic),phenotype_pin='a'*64,db=None,output_dir=str(out))
            raw=json.dumps(g).encode();p.write_bytes(raw);pin=hashlib.sha256(raw).hexdigest();self.assertEqual(read_grant(str(p),pin)['output_dir'],str(out.resolve()));
            with self.assertRaises(PermissionError):read_grant(str(p),'b'*64)
            with self.assertRaises(PermissionError):validate_grant(dict(g,service_provision='ALLOW'))
            with self.assertRaises(PermissionError):validate_grant(dict(g,external_model_transfer='ALLOW'))
            with self.assertRaises(PermissionError):validate_grant(dict(g,genotype_lookup_allowed=True))
