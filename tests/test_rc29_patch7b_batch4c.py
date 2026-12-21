"""Batch 4C1 software tests; fixture rights/records are never scientific approvals."""
import copy,json,sqlite3,tempfile,unittest
from pathlib import Path
from contextlib import contextmanager,closing
from unittest.mock import patch
from collections import Counter
from engine.p7b4c_workbench import projection,load_projection,number,countmap,render_client,SEEDS,PROCS,ACTIONS,REQUIREMENTS,CLIENT_PIN
from engine.p7b4c_local_review import annotation_projection_counts,local_queue_for_route
from engine.p7b3_linkage import route_overlay,ContextBindings,load,digest
from engine.p7b4_adjudication import audit,bounded_task
from engine.p7b4b_reasoning import context_review,annotation_diagnostics,chains_and_actions,requirement_results
from scripts.rc29_patch7 import pinned
import test_rc29_patch7b_batch3 as b3

def synthetic_summary():
    s={'schema':'rc29-p7b-batch4b-run-v1','status':'PARTIAL_OR_BLOCKED','public_release':'BLOCKED','external_model_transfer':'BLOCKED','production_migration':False,'authoritative_release':False,'full_scientific_acceptance':0,'host':'NOT_TESTED','frozen96':'NOT_TESTED','history_verified':7,'active_resources_verified':30,'prior_aggregate_replay_complete':True,'source_unchanged':True,'history_unchanged_and_authorized_at_end':True,'check_count':57,'requirement_count':133,'run_completed':True,'routes':[],'actions':[],'procedures':[]}
    g={'routes':[{'id':rid,'title':'SYNTHETIC '+rid} for rid in SEEDS]}
    for rid in SEEDS:
        r={'route_id':rid,'status':'EXECUTED','prior_aggregate_replay':True,'full_application_judgment':'UNKNOWN','check_count':len(REQUIREMENTS[rid]),'requirement_count':sum(map(len,REQUIREMENTS[rid])),'reviewed_context_links':0,'attested_requirement_states':{},'scoped_conjunctions':{},'invalid_context_bindings':0,'rejected_unverified_context_targets':0,'audit_states':{},'positional_tasks':{},'context_states':{},'annotation_failure_reasons':{},'passport_calls':{},'annotation_failures':0,'verified_annotation_children':0,'bounded_source_requirement_count':0}
        if rid=='acid':r.update({'audit_states':{'SUPPORTED':273,'UNKNOWN':218},'positional_tasks':{'SUPPORTED':11},'context_states':{'REVIEW_REQUIRED':210},'annotation_failure_reasons':{'ANNOTATION_ROW_NONUNIQUE':8},'annotation_failures':8,'verified_annotation_children':12,'bounded_source_requirement_count':1})
        s['routes'].append(r)
    for i,aid in enumerate(ACTIONS):s['actions'].append({'action_id':aid,'status':'EXECUTED','judgment':'UNKNOWN' if i else 'SUPPORTED','conditions':{'fixture_condition':'UNKNOWN'},'unresolved':['fixture_condition']})
    for pid,n in zip(PROCS,(9,8,6)):s['procedures'].append({'procedure_id':pid,'step_statuses':{'UNRESOLVED':n},'readiness':'UNKNOWN','execution':'NOT_EXECUTED','mcp_execution_spec_installed':False})
    return s,g

class Projection(unittest.TestCase):
    def setUp(self):self.s,self.g=synthetic_summary()
    def test_exact_coverage_and_not_live(self):
        p=projection(self.s,self.g);self.assertEqual((len(p['routes']),len(p['actions']),len(p['procedures'])),(19,14,3));self.assertEqual(p['totals']['supported'],273);self.assertFalse(p['live_execution']);self.assertFalse(p['private_overlay_mounted']);self.assertEqual(p['scientific_acceptance'],0)
    def test_extra_fields_not_projected(self):
        self.s['routes'][0]['private_evidence']='<PRIVATE FIXTURE>';self.s['private_overlay']={'nodes':[1]};self.g['routes'][0]['private_nodes']=['fixture'];p=projection(self.s,self.g);self.assertNotIn('PRIVATE FIXTURE',json.dumps(p));self.assertNotIn('private_nodes',json.dumps(p));self.assertNotIn('private_evidence',json.dumps(p))
    def test_duplicate_route_blocked(self):
        self.s['routes'][-1]=self.s['routes'][0]
        with self.assertRaises(ValueError):projection(self.s,self.g)
    def test_duplicate_historical_titles_blocked(self):
        self.g['routes'][-1]['title']=self.g['routes'][0]['title']
        with self.assertRaises(ValueError):projection(self.s,self.g)
    def test_counts_and_types(self):
        for value in (True,-1,1.0,'1',10001):
            with self.assertRaises(ValueError):number(value)
        with self.assertRaises(ValueError):countmap({'CAUSAL':1},('SUPPORTED','UNKNOWN'))
    def test_arithmetic_mismatch(self):
        self.s['routes'][0]['audit_states']['UNKNOWN']+=1
        with self.assertRaises(ValueError):projection(self.s,self.g)
    def test_review_promotion_blocked(self):
        self.s['routes'][0]['reviewed_context_links']=1
        with self.assertRaises(ValueError):projection(self.s,self.g)
    def test_full_scientific_claim_blocked(self):
        self.s['full_scientific_acceptance']=1
        with self.assertRaises(ValueError):projection(self.s,self.g)
    def test_procedure_execution_not_inferred(self):
        self.s['procedures'][0]['execution']='EXECUTED'
        with self.assertRaises(ValueError):projection(self.s,self.g)
    def test_action_missing_blocked(self):
        self.s['actions'].pop()
        with self.assertRaises(ValueError):projection(self.s,self.g)
    def test_wrong_summary_pin(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'bad.json';p.write_text(json.dumps(self.s))
            with self.assertRaises(ValueError):load_projection(p,p)
    def test_client_drift_blocked(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'client.js';p.write_text('not exact client')
            with self.assertRaises(ValueError):render_client(p,p,projection(self.s,self.g))

class Annotation(unittest.TestCase):
    def setUp(self):
        self.c=sqlite3.connect(':memory:');self.c.execute('CREATE TABLE gene_domain(gene_id TEXT,ipr TEXT,name TEXT,signature TEXT,method TEXT,source_version TEXT,assembly_id TEXT)');self.cols=['gene_id','ipr','name','signature','method','source_version','assembly_id'];self.row=('G','IPR','name','sig','method','v','asm');self.node={'type':'DomainAnnotation','source':{'resource_id':'gddh13_interpro'},'attributes':dict(zip(self.cols,self.row))}
        self.c.executemany('INSERT INTO gene_domain VALUES (?,?,?,?,?,?,?)',[self.row,self.row]);self.c.commit()
    def tearDown(self):self.c.close()
    @contextmanager
    def registered(self,db,r,t):
        self.assertEqual((r,t),('gddh13_interpro','gene_domain'));yield self.c,{}
    def calculate(self):
        with patch('engine.p7b4c_local_review.registered',self.registered):return annotation_projection_counts('fixture',self.node)
    def test_duplicate_projection_not_whole_row_identity(self):
        v=self.calculate();self.assertEqual(v['classification'],'REPEATED_SELECTED_FIELD_TUPLE_ONLY');self.assertEqual(v['exact_projection_occurrences'],2);self.assertEqual(v['distinct_projected_variants'],1);self.assertTrue(v['not_whole_row_identity']);self.assertFalse(v['repair_applied']);self.assertEqual(v['state'],'UNKNOWN')
    def test_variants_same_key_gene_assembly(self):
        self.c.execute('INSERT INTO gene_domain VALUES (?,?,?,?,?,?,?)',('G','IPR','other','sig','method','v','asm'));v=self.calculate();self.assertEqual(v['classification'],'DISTINCT_PROJECTED_VARIANTS_PRESENT');self.assertEqual(v['same_key_gene_assembly_occurrences'],3);self.assertEqual(v['distinct_projected_variants'],2)
    def test_other_assembly_not_counted(self):
        self.c.execute('INSERT INTO gene_domain VALUES (?,?,?,?,?,?,?)',('G','IPR','other','sig','method','v','other'));self.assertEqual(self.calculate()['same_key_gene_assembly_occurrences'],2)
    def test_no_duplicate_blocked(self):
        self.c.execute('DELETE FROM gene_domain WHERE rowid=1')
        with self.assertRaises(ValueError):self.calculate()
    def test_arbitrary_table_and_fields_rejected(self):
        self.node['source']['resource_id']='arbitrary'
        with self.assertRaises(ValueError):self.calculate()

class LocalQueue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.f=b3.Linkage();cls.f.setUp();cls.db=cls.f.db;cls.g=b3.base_graph();cls.g['dossiers']=load('breeding_runtime/route_dossiers.json');cls.t={'nodes':[]}
        with pinned(cls.db,cls.f.pin):
            o=route_overlay(str(cls.db),cls.g,'acid')['overlay'];a=audit(str(cls.db),o);t=bounded_task(str(cls.db),o,a);ch,calls=chains_and_actions(str(cls.db),o,a,t);cm=context_review(cls.g,cls.t,o,a,ContextBindings(),cls.f.pin);d=annotation_diagnostics(str(cls.db),o,a);req,sc=requirement_results(o,a,[])
        cls.payload={'route_id':'acid','full_application_judgment':'UNKNOWN','fresh_overlay':o,'fresh_audit':a,'positional_actions':t,'bounded_chains':ch,'passport_actions':calls,'context_review':cm,'annotation_diagnostics':d,'requirements':req,'scoped_check_assessments':sc};v=Counter(x['bounded_verdict'] for x in a);cls.row={'id':'acid','supported':v['SUPPORTED'],'unknown':v['UNKNOWN'],'requirements':len(req),'context_review_required':len(cm['pending']),'nonunique_annotations':len(d),'position_supported':len(ch),'annotation_children_occurrences':sum(len(x['source_annotation_children']) for x in ch)}
    @classmethod
    def tearDownClass(cls):cls.f.tearDown()
    def call(self,p):
        with pinned(self.db,self.f.pin):return local_queue_for_route(self.db,self.g,self.t,'acid',p,self.row)
    def test_actual_registered_synthetic_queue(self):
        q=self.call(copy.deepcopy(self.payload));self.assertEqual(len(q['context_jobs']),self.row['context_review_required']);self.assertEqual(len(q['chain_index']),1);self.assertTrue(all(x['status']=='REVIEW_REQUIRED' and x['scientific_claim_approved'] is False for x in q['context_jobs']));self.assertTrue(any(x['object_type']=='EvidenceLocator' and x['resource_id']=='literature_fulltext' for x in q['context_jobs']));self.assertTrue(q['chain_index'][0]['action_not_reexecuted_here'])
    def test_tampered_private_audit(self):
        p=copy.deepcopy(self.payload);p['fresh_audit'][0]['edge_sha256']='0'*64
        with self.assertRaises(ValueError):self.call(p)
    def test_tampered_action_trace(self):
        p=copy.deepcopy(self.payload);p['bounded_chains'][0]['action_output_sha256']='0'*64
        with self.assertRaises(ValueError):self.call(p)
    def test_tampered_requirement(self):
        p=copy.deepcopy(self.payload);p['requirements'][0]['requirement_sha256']='0'*64
        with self.assertRaises(ValueError):self.call(p)
    def test_missing_annotation_child(self):
        p=copy.deepcopy(self.payload);p['bounded_chains'][0]['source_annotation_children'].pop()
        with self.assertRaises(ValueError):self.call(p)
    def test_context_promotion_blocked(self):
        p=copy.deepcopy(self.payload);p['context_review']['pending'][0]['status']='REVIEWED_CONTEXT_ONLY'
        with self.assertRaises(ValueError):self.call(p)

if __name__=='__main__':unittest.main()
