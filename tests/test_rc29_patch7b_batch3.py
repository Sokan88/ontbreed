"""Synthetic fixtures only. These tests do not establish a scientific claim."""
import json,os,sqlite3,stat,tempfile,unittest
from pathlib import Path
from contextlib import closing
from resource_manager.manager import sha256_file
from scripts.rc29_patch7 import pinned
from engine.p7b3_linkage import (gene_details,marker_quality,route_overlay,Overlay,CheckBindings,ContextBindings,ReviewedClaims,procedure_plan,execute_action,load,digest,read_pinned,history,PROCS,GRAPH_PIN,TREE_PIN)
from test_rc29_patch7 import own
import test_rc29_patch7b as b1
import test_rc29_patch7b_batch2 as b2

def base_graph():
    # Minimal historical anchor fixture, not a copy of the historical graph.
    return {'nodes':[{'id':'question:acid'}], 'routes':[{'id':'acid','nodes':['question:acid']}]}

class Linkage(unittest.TestCase):
    def setUp(self):
        self.f=b1.P7B();self.f.setUp();self.db=self.f.db;self.db.chmod(stat.S_IREAD|stat.S_IWRITE)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('CREATE TABLE gddh13_mrna(mrna_id TEXT,gene_id TEXT,source_version TEXT,assembly_id TEXT)');c.executemany('INSERT INTO gddh13_mrna VALUES (?,?,?,?)',[('T1','fixtureG','v','asm'),('T2','fixtureG','v','other'),('T3','otherG','v','asm')]);
            # Register as part of the existing exact annotation resource (fixture only).
            from resource_manager.native_cutover import logical_hash
            n,h=logical_hash(c,'gddh13_mrna').values();c.execute('INSERT INTO rm_table VALUES (?,?,?,?,?)',('gddh13_mrna','gddh13_annotation','v',n,h))
            c.execute('CREATE TABLE gene_domain(gene_id TEXT,ipr TEXT,name TEXT,signature TEXT,method TEXT,source_version TEXT,assembly_id TEXT)');c.execute("INSERT INTO gene_domain VALUES ('fixtureG','IPRfixture','fixture','sig','test','v','asm')");own(c,'gddh13_interpro',['gene_domain'])
            c.execute('CREATE TABLE gene_kegg(gene_id TEXT,ko TEXT,pathway_id TEXT,ko_name TEXT,source_version TEXT,assembly_id TEXT)');c.execute("INSERT INTO gene_kegg VALUES ('fixtureG','Kfixture','path','fixture','v','other')");own(c,'gddh13_kegg',['gene_kegg'])
            c.execute("UPDATE rm_resource SET assembly_id='asm',taxon='Malus domestica' WHERE resource_id='gddh13_interpro'");c.execute("UPDATE rm_resource SET assembly_id='other',taxon='Malus domestica' WHERE resource_id='gddh13_kegg'");c.commit()
        self.seal()
    def seal(self):self.db.chmod(stat.S_IREAD if os.name=='nt' else 0o444);self.pin=sha256_file(self.db)
    def tearDown(self):self.f.tearDown()
    def edit(self,sql):
        self.db.chmod(stat.S_IREAD|stat.S_IWRITE)
        with closing(sqlite3.connect(self.db)) as c:c.execute(sql);c.commit()
        self.seal()
    def test_exact_annotation_and_wrong_assembly(self):
        with pinned(self.db,self.pin):
            r=gene_details(self.db,'fixtureG','asm','Malus domestica');self.assertEqual(r['status'],'OK');self.assertEqual({z['key'] for z in r['children']},{'T1','IPRfixture'});self.assertTrue(any(z['table']=='gene_kegg' for z in r['gaps']))
            with self.assertRaises(ValueError):gene_details(self.db,'fixtureG','other','Malus domestica')
            with self.assertRaises(ValueError):gene_details(self.db,'fixtureG','asm','Prunus persica')
    def test_duplicate_transcript_not_joined(self):
        self.edit("INSERT INTO gddh13_mrna VALUES ('T1','otherG','v','asm')")
        with pinned(self.db,self.pin):
            r=gene_details(self.db,'fixtureG','asm','Malus domestica');self.assertNotIn('T1',[c['key'] for c in r['children']]);self.assertTrue(any(z['table']=='gddh13_mrna' for z in r['gaps']))
    def test_overlay_recomputes_real_edges_and_preserves_history(self):
        g=base_graph();old=digest(g)
        with pinned(self.db,self.pin):
            r=route_overlay(self.db,g,'acid');o=r['overlay'];self.assertEqual(r['position_chain_count'],1);self.assertEqual(r['bounded_judgments']['registered_positional_candidate_exists']['state'],'SUPPORTED');self.assertEqual(r['full_application_judgment'],'UNKNOWN');self.assertFalse(r['full_scientific_acceptance'])
            p={e['predicate'] for e in o['links']};self.assertTrue({'research_context_candidate','literal_mention_in','source_reports_trait_label','overlaps_interval','annotation_parent_of_transcript','source_reports_domain_annotation'}<=p);self.assertNotIn('source_reports_pathway_annotation',p)
            self.assertTrue(all(not e['scientific_claim_approved'] and not e['automatic_inference'] for e in o['links']));self.assertEqual(digest(g),old)
            self.assertEqual(digest(r),digest(route_overlay(self.db,g,'acid')))
    def test_reviewed_context_requires_fresh_exact_target_and_anchor(self):
        g=base_graph();t={'nodes':[{'id':'tree-anchor'}]}
        with pinned(self.db,self.pin):
            o=route_overlay(self.db,g,'acid')['overlay'];n=next(n for n in o['nodes'] if n['type']=='GeneAnnotationRecord')
            r={'mapping_id':'fixture','route_id':'acid','graph_kind':'tree','graph_sha256':TREE_PIN,'anchor_id':'tree-anchor','anchor_sha256':digest(t['nodes'][0]),'target_id':n['id'],'target_sha256':digest(n),'snapshot_sha256':self.pin,'scope':{'route_id':'acid','purpose':'research_context_only'},'status':'APPROVED','approved_by':'SYNTHETIC TEST ONLY','approval_ref':'fixture','provenance_ref':'fixture','basis':'fixture'}
            p=self.f.p/'ctx.json'
            def verify(row):
                p.write_text(json.dumps({'schema':'p7b3-context-bindings-v1','bindings':[row]}));return ContextBindings(p,sha256_file(p)).project(g,t,o,self.pin)
            x=verify(r);self.assertEqual(len(x['links']),1);self.assertEqual(x['links'][0]['predicate'],'reviewed_research_context');self.assertFalse(x['links'][0]['scientific_claim_approved'])
            for changes in ({'target_sha256':'0'*64},{'anchor_sha256':'0'*64},{'snapshot_sha256':'0'*64},{'scope':{'route_id':'acid','purpose':'sameAs'}},{'status':'PENDING'}):self.assertEqual(len(verify({**r,**changes})['links']),0)
            self.assertFalse(ContextBindings().project(g,t,o,self.pin)['links'])
    def test_duplicate_qtl_rejected(self):
        self.edit('INSERT INTO apple_qtl SELECT * FROM apple_qtl')
        with pinned(self.db,self.pin):
            r=route_overlay(self.db,base_graph(),'acid');self.assertEqual(r['position_chain_count'],0);self.assertNotIn('overlaps_interval',[e['predicate'] for e in r['overlay']['links']])
    def test_bad_pin_blocks_direct_gene(self):
        with pinned(self.db,'0'*64):
            with self.assertRaises(ValueError):gene_details(self.db,'fixtureG','asm','Malus domestica')
    def test_revoked_annotation_permission(self):
        self.edit("UPDATE rm_resource SET license_json=replace(license_json, 'ALLOW', 'DENY') WHERE resource_id='gddh13_interpro'")
        with pinned(self.db,self.pin):
            r=gene_details(self.db,'fixtureG','asm','Malus domestica');self.assertNotIn('IPRfixture',[c['key'] for c in r['children']])
    def test_overlay_forbids_illegal_predicates(self):
        o=Overlay(base_graph(),'acid');n=o.node('GeneAnnotationRecord','G',{'source':'fixture'})
        with self.assertRaises(ValueError):o.edge('question:acid',n,'causes',{},'not authorized')
        with self.assertRaises(ValueError):o.edge('missing',n,'research_context_candidate',{},'not authorized')

class QualityAndReviews(unittest.TestCase):
    def setUp(self):self.f=b2.B2();self.f.setUp();self.db=self.f.db
    def tearDown(self):self.f.tearDown()
    def test_quality_no_effect_inference(self):
        r=marker_quality(self.db,'d',1);self.assertEqual(r['counts']['rows'],3);self.assertEqual(r['counts']['duplicate_nonblank_sample_keys'],1);self.assertEqual(r['marker_utility'],'UNKNOWN');self.assertEqual(r['selection_effect'],'UNKNOWN');self.assertEqual(marker_quality(self.db,'other',1)['status'],'DATA_GAP')
        a=execute_action(self.db,'evaluate_marker_utility',{'dataset':'d','marker_id':1});self.assertEqual(a['judgment'],'UNKNOWN');self.assertEqual(a['operations']['marker_quality']['counts']['rows'],3)
        with self.assertRaises(ValueError):execute_action(self.db,'evaluate_marker_utility',{'dataset':'d','marker_id':1,'marker_utility':'SUPPORTED'})
    def binding(self,prop,scope,**overrides):
        d=load('breeding_runtime/route_dossiers.json')['acid'];r={'binding_id':'fixture-only','route_id':'acid','question_sha256':digest(d['application_question']),'check_index':0,'check_sha256':digest(d['application_checks'][0]),'proposition':prop,'scope':scope,'reviewer':'SYNTHETIC TEST ONLY','approval_ref':'fixture','basis':'fixture','status':'HUMAN_REVIEWED',**overrides}
        p=self.f.root/'binding.json';p.write_text(json.dumps({'schema':'p7b3-check-bindings-v1','bindings':[r]}));return CheckBindings(p,sha256_file(p))
    def test_review_states_bound_to_specific_check(self):
        for ds,s in [(('SUPPORTED',),'SUPPORTED'),(('REFUTED',),'REFUTED'),(('SUPPORTED','REFUTED'),'CONFLICTED')]:
            r,p,scope,_=self.f.review(ds);v=self.binding(p,scope).evaluate(self.db,'acid',r);self.assertEqual(v[0]['proposition_assessments'][0]['status'],s);self.assertEqual(v[0]['check_completion'],'NOT_ESTABLISHED');self.assertFalse(v[1]['proposition_assessments'])
        r,p,s,_=self.f.review();v=self.binding(p,s,check_sha256='0'*64).evaluate(self.db,'acid',r);self.assertEqual(v[0]['proposition_assessments'][0]['reason'],'INVALID_CHECK_BINDING')
        v=self.binding(p,{**s,'taxon':'Prunus persica'}).evaluate(self.db,'acid',r);self.assertEqual(v[0]['proposition_assessments'][0]['reason'],'ROUTE_SCOPE_MISMATCH')
    def test_review_tamper_and_unbound(self):
        r,p,s,_=self.f.review();b=self.binding(p,s);self.f.xml.write_bytes(self.f.xml.read_bytes()+b' ');v=b.evaluate(self.db,'acid',r);self.assertEqual(v[0]['proposition_assessments'][0]['status'],'UNKNOWN');self.assertTrue(all(not c['proposition_assessments'] for c in CheckBindings().evaluate(self.db,'acid',r)))

class Procedures(unittest.TestCase):
    def test_all_procedures_are_real_frozen_dags(self):
        for p in PROCS:
            r=procedure_plan(p,{});self.assertTrue(r['steps']);self.assertFalse(r['scientifically_authorized']);self.assertTrue(all(s['execution_status']=='NOT_EXECUTED' for s in r['steps']));self.assertTrue(all(x['state']=='UNKNOWN' for x in r['preconditions']))
    def test_clonal_and_sexual_branches(self):
        r=procedure_plan('proc:hybridization',{'propagation':'clonal','generation_advance':'none','release':'direct-or-clonal-release'});s={x['step_id']:x['branch_status'] for x in r['steps']};self.assertEqual(s['h4f1'],'SELECTED');self.assertEqual(s['h4f2'],'EXCLUDED');self.assertEqual(s['h6rel'],'SELECTED')
        r=procedure_plan('proc:hybridization-backcross',{'crop_reproduction':'sexual'});s={x['step_id']:x['branch_status'] for x in r['steps']};self.assertEqual(s['s7a'],'SELECTED');self.assertEqual(s['s7b'],'EXCLUDED')
        with self.assertRaises(ValueError):procedure_plan('proc:hybridization',{'propagation':'clonal','generation_advance':'sexual'})
        with self.assertRaises(ValueError):procedure_plan('proc:hybridization',{'compatible_parents':'true'})
    def test_historical_asset_pin_and_missing_auth(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'example.json';p.write_text('{}');self.assertEqual(read_pinned(p,sha256_file(p)),{});p.write_text('[]')
            with self.assertRaises(ValueError):read_pinned(p,'0'*64)
            with self.assertRaises((ValueError,OSError)):history(d)
if __name__=='__main__':unittest.main()
