"""Synthetic tests of scoped evidence propagation; never actual scientific approval."""
import copy,json,unittest
from pathlib import Path
from engine.p7b4b_reasoning import (RequirementBindings,verified_view,annotation_diagnostics,chains_and_actions,requirement_results,procedure_frontier,check_defs,context_review)
from engine.p7b3_linkage import route_overlay,digest,load,ReviewedClaims,PROCS,ContextBindings,GRAPH_PIN
from engine.p7b4_adjudication import audit,bounded_task
from engine.p7b4_procedures import compile_spec
from scripts.rc29_patch7b_batch4b import compare
from scripts.rc29_patch7 import pinned
from resource_manager.manager import sha256_file
import test_rc29_patch7b_batch3 as b3
import test_rc29_patch7b_batch2 as b2

class Chain(unittest.TestCase):
    def setUp(self):self.f=b3.Linkage();self.f.setUp();self.db=self.f.db
    def tearDown(self):self.f.tearDown()
    def data(self):
        o=route_overlay(self.db,b3.base_graph(),'acid')['overlay'];return o,audit(self.db,o)
    def test_fresh_chain_actual_action(self):
        with pinned(self.db,self.f.pin):
            o,a=self.data();t=bounded_task(self.db,o,a);c,p=chains_and_actions(self.db,o,a,t)
            self.assertEqual(len(c),1);self.assertEqual(c[0]['position_task_state'],'SUPPORTED');self.assertEqual(len(c[0]['source_annotation_children']),2);self.assertEqual(c[0]['causal_gene'],'UNKNOWN');self.assertEqual(c[0]['route_relevance'],'UNKNOWN');self.assertFalse(p)
    def test_no_action_no_position_task_upgrade(self):
        with pinned(self.db,self.f.pin):
            o,a=self.data();c,_=chains_and_actions(self.db,o,a,[]);self.assertEqual(c[0]['position_task_state'],'UNKNOWN')
    def test_audit_identity_and_coverage(self):
        with pinned(self.db,self.f.pin):
            o,a=self.data()
            for bad in (a[:-1],a+[a[0]],[{**a[0],'route_id':'firm'}]+a[1:],[{**a[0],'edge_sha256':'0'*64}]+a[1:]):
                with self.assertRaises(ValueError):verified_view(o,bad)
    def test_failed_annotation_diagnostics_no_promotion(self):
        with pinned(self.db,self.f.pin):
            o,a=self.data();n=next(n for n in o['nodes'] if n['type']=='Transcript');n['attributes']['gene_id']='wrong';a=audit(self.db,o);d=annotation_diagnostics(self.db,o,a)
            self.assertEqual(len(d),1);self.assertIn('ANNOTATION_ROW_ABSENT',d[0]['reasons']);self.assertIn('ANNOTATION_PARENT_OR_SCOPE_MISMATCH',d[0]['reasons']);self.assertFalse(d[0]['repair_applied'])
            c,_=chains_and_actions(self.db,o,a,bounded_task(self.db,o,a));self.assertEqual(len(c[0]['source_annotation_children']),1)
    def test_literal_not_entailment(self):
        with pinned(self.db,self.f.pin):
            o,a=self.data();r,s=requirement_results(o,a,[]);self.assertTrue(r[0]['unassigned_literal_candidates']);self.assertTrue(all(x['unscoped_scientific_state']=='UNKNOWN' and not x['full_check_completed'] for x in r));self.assertEqual(s,[])
    def test_context_requires_fresh_source_verification(self):
        with pinned(self.db,self.f.pin):
            o,a=self.data();g=b3.base_graph();t={'nodes':[]};n=next(x for x in o['nodes'] if x['type']=='QTLIntervalRecord')
            b={'mapping_id':'fixture','route_id':'acid','graph_kind':'mechanism','graph_sha256':GRAPH_PIN,'anchor_id':'question:acid','anchor_sha256':digest(g['nodes'][0]),'target_id':n['id'],'target_sha256':digest(n),'snapshot_sha256':self.f.pin,'scope':{'route_id':'acid','purpose':'research_context_only'},'status':'APPROVED','approved_by':'SYNTHETIC TEST ONLY','approval_ref':'fixture','provenance_ref':'fixture','basis':'fixture'}
            p=self.f.f.p/'mapping.json';p.write_text(json.dumps({'schema':'p7b3-context-bindings-v1','bindings':[b]}));bindings=ContextBindings(p,sha256_file(p))
            x=context_review(g,t,o,a,bindings,self.f.pin);self.assertEqual(len(x['links']),1);self.assertFalse(x['links'][0]['scientific_claim_approved'])
            bad=copy.deepcopy(a)
            for q in bad:q['bounded_verdict']='UNKNOWN'
            x=context_review(g,t,o,bad,bindings,self.f.pin);self.assertEqual(len(x['links']),0);self.assertEqual(x['rejected_unverified_targets'],1)
    def test_passport_requirement_and_actual_action_scope(self):
        import sqlite3,stat
        from contextlib import closing
        from test_rc29_patch7 import own
        from engine.p7b2_science import passport
        from engine.p7b3_linkage import Overlay
        self.db.chmod(stat.S_IREAD|stat.S_IWRITE)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('CREATE TABLE genesys_fragaria(INSTCODE TEXT,ACCENUMB TEXT,GENUS TEXT,SPECIES TEXT,ACCENAME TEXT,UUID TEXT,ANCEST TEXT)');c.execute("INSERT INTO genesys_fragaria VALUES ('fixture','PI 660777','Fragaria','fixture','fixture','fixture','parent fixture')");own(c,'genesys_fragaria',['genesys_fragaria']);c.commit()
        self.f.seal();g={'nodes':[{'id':'question:chandler'}],'routes':[{'id':'chandler','nodes':['question:chandler']}]}
        with pinned(self.db,self.f.pin):
            key={'INSTCODE':'fixture','ACCENUMB':'PI 660777'};x=passport(self.db,'genesys_fragaria',key);o=Overlay(g,'chandler');n=o.node('PassportSourceRecord',key,x['ref'],x['record']);o.edge(o.anchor,n,'exact_passport_label_candidate',x['ref'],'source label only');o=o.output();a=audit(self.db,o)
            self.assertEqual(a[0]['bounded_verdict'],'SUPPORTED');req,_=requirement_results(o,a,[]);self.assertEqual(sum(bool(z['bounded_source_findings']) for z in req),1)
            _,calls=chains_and_actions(self.db,o,a,[]);self.assertEqual(len(calls),2);self.assertTrue(all(z['exact_source_record']=='SUPPORTED' and z['cross_source_identity']=='UNKNOWN' for z in calls));self.assertTrue(all(z['action']['judgment']=='UNKNOWN' for z in calls))
    def test_wrong_historical_pin_rejected(self):
        with pinned(self.db,self.f.pin):
            o,a=self.data();o['historical_graph_sha256']='0'*64
            with self.assertRaises(ValueError):verified_view(o,a)
    def test_compare_prior_aggregate_drift(self):
        from collections import Counter
        with pinned(self.db,self.f.pin):
            o,a=self.data();t=bounded_task(self.db,o,a);r={'fresh_edges':len(o['links']),'fresh_nodes':len(o['nodes']),'audit_states':dict(Counter(v['bounded_verdict'] for v in a)),'audit_reasons':dict(Counter(v['reason'] for v in a)),'bounded_task_states':dict(Counter(v['bounded_task_status'] for v in t))}
            self.assertTrue(compare(r,o,a,t));self.assertFalse(compare({**r,'fresh_nodes':0},o,a,t));self.assertFalse(compare({**r,'audit_reasons':{}},o,a,t))

class Review(unittest.TestCase):
    def setUp(self):self.f=b2.B2();self.f.setUp();self.db=self.f.db
    def tearDown(self):self.f.tearDown()
    def row(self,prop,scope,i=0,j=0,**kw):
        d=load('breeding_runtime/route_dossiers.json')['acid'];_,ch,_,rh,_=next(x for x in check_defs('acid') if x[0]==i and x[2]==j)
        return {'binding_id':f'fixture-{i}-{j}','route_id':'acid','question_sha256':digest(d['application_question']),'check_index':i,'check_sha256':ch,'requirement_index':j,'requirement_sha256':rh,'proposition':prop,'scope':scope,'reviewer':'SYNTHETIC TEST ONLY','approval_ref':'fixture','basis':'fixture','status':'HUMAN_REVIEWED',**kw}
    def binding(self,rows,pin=None):
        p=self.f.root/'requirement.json';p.write_text(json.dumps({'schema':'p7b4b-requirement-bindings-v1','bindings':rows}));return RequirementBindings(p,pin or sha256_file(p))
    def test_supported_refuted_conflicted(self):
        for ds,expected in [(('SUPPORTED',),'SUPPORTED'),(('REFUTED',),'REFUTED'),(('SUPPORTED','REFUTED'),'CONFLICTED')]:
            r,p,s,_=self.f.review(ds);a=self.binding([self.row(p,s)]).evaluate(self.db,'acid',r);self.assertEqual(a[0]['assessment']['state'],expected);self.assertFalse(a[0]['authoritative_release'])
    def test_no_review_or_wrong_scope(self):
        r,p,s,_=self.f.review();self.assertEqual(self.binding([self.row(p,s)]).evaluate(self.db,'acid',ReviewedClaims())[0]['assessment']['state'],'UNKNOWN');self.assertEqual(self.binding([self.row(p,{**s,'population':'other'})]).evaluate(self.db,'acid',r)[0]['assessment']['state'],'UNKNOWN')
    def test_reject_wrong_pin_target_taxon_approval(self):
        r,p,s,_=self.f.review()
        for kw in ({'requirement_sha256':'0'*64},{'scope':{**s,'taxon':'Prunus persica'}},{'status':'PENDING'},{'check_index':True}):
            with self.assertRaises(ValueError):self.binding([{**self.row(p,s),**kw}])
        with self.assertRaises(ValueError):self.binding([self.row(p,s)],'0'*64)
    def test_distinct_propositions_not_conflict(self):
        r,p,s,_=self.f.review();a=self.binding([self.row(p,s),self.row('different',s,binding_id='other')]).evaluate(self.db,'acid',r);self.assertEqual(a[0]['assessment']['reason_code'],'AMBIGUOUS_PROPOSITION_BINDING')
    def test_invalid_article_stays_unknown(self):
        r,p,s,_=self.f.review();b=self.binding([self.row(p,s)]);self.f.xml.write_bytes(self.f.xml.read_bytes()+b' ');self.assertEqual(b.evaluate(self.db,'acid',r)[0]['assessment']['state'],'UNKNOWN')
    def test_scope_conjunction_cannot_merge_different_populations(self):
        from engine.p7b3_linkage import GRAPH_PIN
        o={'route_id':'acid','nodes':[],'links':[],'anchor_id':'question:acid','historical_graph_sha256':GRAPH_PIN};scope={'taxon':'Malus domestica','population':'fixture P','trait':'fixture trait','method':'fixture method','assembly':'fixture assembly'}
        a=[]
        for j,pop in enumerate(('A','B','C')):
            s={**scope,'population':pop};a.append({'check_index':0,'requirement_index':j,'scope':s,'scope_sha256':digest(s),'assessment':{'state':'SUPPORTED'}})
        r,c=requirement_results(o,[],a);self.assertEqual(len(c),3);self.assertTrue(all(x['attested_requirement_conjunction']=='UNKNOWN' and not x['full_check_completed'] for x in c))
    def test_full_attested_conjunction_still_not_check_completion(self):
        o={'route_id':'acid','nodes':[],'links':[],'anchor_id':'question:acid','historical_graph_sha256':GRAPH_PIN};scope={'taxon':'Malus domestica','population':'P','trait':'T','method':'M','assembly':'A'};a=[{'check_index':0,'requirement_index':j,'scope':scope,'scope_sha256':digest(scope),'assessment':{'state':'SUPPORTED'}} for j in range(3)]
        r,c=requirement_results(o,[],a);self.assertEqual(c[0]['attested_requirement_conjunction'],'SUPPORTED');self.assertFalse(c[0]['full_check_completed'])
class Procedure(unittest.TestCase):
    def test_frontier_preserves_all_dependencies(self):
        for pid in PROCS:
            p=compile_spec(pid,{});f=procedure_frontier(p);self.assertEqual(len(f),len(p['steps']));self.assertTrue(all(x['execution_status']=='NOT_EXECUTED' and not x['scientifically_authorized'] for x in f));self.assertTrue(all('EMPIRICAL_CHECKPOINT_UNVERIFIED' in x['blockers'] for x in f if x['status']=='REVIEW_FRONTIER'))
    def test_dependency_waiting_and_excluded(self):
        p=compile_spec('proc:hybridization',{'propagation':'clonal','generation_advance':'none','release':'direct-or-clonal-release'});f={x['step_id']:x for x in procedure_frontier(p)};self.assertEqual(f['h1']['status'],'REVIEW_FRONTIER');self.assertEqual(f['h2']['status'],'WAITING_ON_DEPENDENCIES');self.assertEqual(f['h4f2']['status'],'EXCLUDED')
if __name__=='__main__':unittest.main()
