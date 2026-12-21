import unittest,tempfile,json,hashlib,os,subprocess,sys
from pathlib import Path
from unittest.mock import patch
from engine.p7b5_tasks import screen,stratum
from engine.p7b5b_orchestrator import execute,TASK
from engine.p7b5b2_cycle import initial,continue_cycle,projection,validate_proposal
from scripts.rc29_patch7b_batch5b2_worker import read_policy,taskpin

class HybridCycleTests(unittest.TestCase):
    def setUp(self):
        self.rows=[('PRIVATE_A','Prunus persica','SSC',2,'Brix',2020,'site',None,'observed','P'),('PRIVATE_B','Prunus persica','SSC',4,'Brix',2020,'site',None,'observed','P')]
        self.task={'task':TASK,'scope':list(stratum(self.rows[0])),'direction':'at_most','threshold':3,'lookup_genotype':True}
        self.g={'phenotype_source':'S','phenotype_license':'L','phenotype_pin':'a'*64,'db':'D','genotype_lookup_allowed':True}
        self.calls=[]
        self.proposal={'action':'CHECK_GENOTYPE','literature_ids':['PMID:12345']}
    def runner(self,t,g):
        def f(*a,scope,direction,threshold,db=None):
            self.calls.append(db);r=screen(self.rows,scope,direction,threshold,{'vanderzande':'V','crump':'C','peach':'P'})
            if db:r['genotype_candidate_matching']=[{'dataset':'D','candidate_matches':{'PRIVATE_A':'EXACT_SOURCE_LABEL_CANDIDATE'}}]
            return r
        return execute(t,g,f)
    def test_real_followup_and_projection(self):
        first=initial(self.task,self.g,self.runner)
        self.assertEqual(projection(first),{'source_scope_has_records':True,'has_literal_threshold_candidates':True});self.assertEqual(self.calls,[None])
        r=continue_cycle(self.task,self.g,first,self.proposal,self.runner)
        self.assertEqual(r['followup'],'GENOTYPE_LOOKUP_EXECUTED');self.assertIn('D',self.calls);self.assertEqual(r['final']['decision']['state'],'GENOTYPE_LABEL_CANDIDATES_REQUIRE_REVIEW');self.assertFalse(r['identity_asserted']);self.assertFalse(r['effect_estimated']);self.assertEqual(r['literature_status'],'UNVERIFIED_PUBLIC_LEADS_NOT_EVIDENCE')
    def test_data_intervention_no_candidates_skips_scan(self):
        self.task['threshold']=1;first=initial(self.task,self.g,self.runner);r=continue_cycle(self.task,self.g,first,self.proposal,self.runner)
        self.assertEqual(r['followup'],'NO_CANDIDATES');self.assertNotIn('D',self.calls);self.assertFalse(projection(first)['has_literal_threshold_candidates'])
    def test_no_scope_distinct_from_empty(self):
        self.task['scope'][2]='ABSENT';self.assertEqual(projection(initial(self.task,self.g,self.runner)),{'source_scope_has_records':False,'has_literal_threshold_candidates':False})
    def test_model_cannot_broaden_user_scope(self):
        self.task['lookup_genotype']=False;first=initial(self.task,self.g,self.runner);r=continue_cycle(self.task,self.g,first,self.proposal,self.runner);self.assertEqual(r['followup'],'OUTSIDE_USER_SCOPE');self.assertNotIn('D',self.calls)
    def test_permission_before_data(self):
        self.g['genotype_lookup_allowed']=False
        with self.assertRaises(PermissionError):initial(self.task,self.g,self.runner)
        self.assertEqual(self.calls,[])
    def test_changed_evidence_blocks_followup(self):
        first=initial(self.task,self.g,self.runner);self.rows.pop(0)
        with self.assertRaisesRegex(ValueError,'INITIAL_EVIDENCE_CHANGED'):continue_cycle(self.task,self.g,first,self.proposal,self.runner)
        self.assertNotIn('D',self.calls)
    def test_keep_screen_or_research_lead_not_fact(self):
        first=initial(self.task,self.g,self.runner);r=continue_cycle(self.task,self.g,first,{'action':'RESEARCH_METHOD','literature_ids':['10.1234/test']},self.runner);self.assertEqual(r['scientific_acceptance'],0);self.assertNotIn('D',self.calls)
    def test_invalid_model_proposals(self):
        for p in ({**self.proposal,'threshold':1},{**self.proposal,'action':'ASSOC_SCAN'},{**self.proposal,'literature_ids':['https://evil.invalid/private']},{**self.proposal,'literature_ids':['PMID:1','PMID:1']}):
            with self.assertRaises(ValueError):validate_proposal(p)
    def test_release_policy_exact_task_and_destination(self):
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/'release.json';session='b'*64;local='c'*64
            g={'schema':'ontbreed.b5b2.derivative-release/1','enabled':True,'approved_by':'synthetic only','approval_ref':'TEST ONLY','source_terms_ref':'TEST ONLY','derivative_scope_outside_original_deny_reviewed':True,'resource':'phenotype_apple_bundle','local_grant_sha256':local,'license_sha256':'a'*64,'exact_task':self.task,'fields':['source_scope_has_records','has_literal_threshold_candidates'],'destination_session_policy_sha256':session,'purpose':'T01_BOUNDED_METHOD_PLANNING'}
            f.write_text(json.dumps(g));pin=hashlib.sha256(f.read_bytes()).hexdigest()
            with patch.dict(os.environ,{'ONTBREED_B5B2_RELEASE_CONFIG':str(f),'ONTBREED_B5B2_RELEASE_SHA256':pin,'ONTBREED_B5B2_SESSION_SHA256':session}):
                self.assertEqual(read_policy(local,self.task,'a'*64),pin)
                with self.assertRaises(PermissionError):read_policy(local,{**self.task,'threshold':1},'a'*64)
                with self.assertRaises(PermissionError):read_policy(local,self.task,'d'*64)
                f.write_text('{}')
                with self.assertRaises(PermissionError):read_policy(local,self.task,'a'*64)
    def test_release_default_deny(self):
        with patch.dict(os.environ,{'ONTBREED_B5B2_RELEASE_SHA256':''}):
            with self.assertRaises(PermissionError):read_policy('a'*64,self.task,'b'*64)
    def test_worker_no_grant_no_output(self):
        script=Path(__file__).resolve().parents[1]/'scripts/rc29_patch7b_batch5b2_worker.py';env={k:v for k,v in os.environ.items() if not k.startswith('ONTBREED_B5B')};r=subprocess.run([sys.executable,'-I',str(script)],input=b'{}',capture_output=True,env=env,timeout=15);self.assertEqual(r.returncode,3);self.assertEqual(r.stdout,b'')
