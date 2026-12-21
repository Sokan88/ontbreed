"""Synthetic tests only; no real scientific evidence or approval generated."""
import copy,json,tempfile,unittest
from pathlib import Path
from collections import Counter
import test_rc29_patch7b_batch3 as b3
from engine.p7b3_linkage import route_overlay,digest,CheckBindings,ReviewedClaims,PROCS
from engine.p7b4_adjudication import audit,check_worklist,bounded_task
from engine.p7b4_resources import PROBES,probe,extend_gene,extend_annotation,lookup_trait,match_bibliographic_ids,inspect_marker_bridge,inspect_ppi_endpoint
from engine.p7b4_procedures import compile_spec
from engine.p7b4_review_contracts import REQUIREMENTS,enrich
from engine.p7b3_linkage import load,SEEDS
from scripts.rc29_patch7b_batch4 import compare_prior
from scripts.rc29_patch7 import pinned
from test_rc29_patch7 import own
from contextlib import closing
import sqlite3,stat

class Audit(unittest.TestCase):
    def setUp(self):self.f=b3.Linkage();self.f.setUp();self.db=self.f.db
    def tearDown(self):self.f.tearDown()
    def overlay(self):return route_overlay(self.db,b3.base_graph(),'acid')['overlay']
    def extend_fixture(self):
        self.db.chmod(stat.S_IREAD|stat.S_IWRITE)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('CREATE TABLE gddh13_genome_sequence(chr TEXT,length INTEGER,assembly_id TEXT)');c.execute("INSERT INTO gddh13_genome_sequence VALUES ('Chr1',100,'asm')");own(c,'gddh13_genome_sequence',['gddh13_genome_sequence']);c.execute("UPDATE rm_resource SET assembly_id='asm',taxon='Malus domestica',coordinate_system='one_based_closed' WHERE resource_id='gddh13_genome_sequence'")
            c.execute('CREATE TABLE ipr_go(ipr TEXT,go_id TEXT)');c.execute("INSERT INTO ipr_go VALUES ('IPRfixture','GOfixture')")
            from resource_manager.native_cutover import logical_hash
            n,h=logical_hash(c,'ipr_go').values();c.execute('INSERT INTO rm_table VALUES (?,?,?,?,?)',('ipr_go','gddh13_interpro','v',n,h));c.commit()
        self.f.seal()
    def test_independent_validation_and_context_boundary(self):
        with pinned(self.db,self.f.pin):
            a=audit(self.db,self.overlay());d={v['predicate']:v for v in a}
            for k in ('source_reports_trait_label','literal_mention_in','overlaps_interval','annotation_parent_of_transcript','source_reports_domain_annotation'):self.assertEqual(d[k]['bounded_verdict'],'SUPPORTED',d[k])
            self.assertEqual(d['research_context_candidate']['bounded_verdict'],'UNKNOWN');self.assertTrue(all(not r['scientific_claim_approved'] for r in a))
    def test_tampered_coordinate_refused(self):
        with pinned(self.db,self.f.pin):
            o=self.overlay();n=next(n for n in o['nodes'] if n['type']=='GeneAnnotationRecord');n['attributes']['start']=21
            self.assertEqual(next(x for x in audit(self.db,o) if x['predicate']=='overlaps_interval')['bounded_verdict'],'UNKNOWN')
    def test_tampered_literal_refused(self):
        with pinned(self.db,self.f.pin):
            o=self.overlay();self.f.f.xml.write_bytes(self.f.f.xml.read_bytes()+b' ')
            self.assertTrue(all(x['bounded_verdict']=='UNKNOWN' for x in audit(self.db,o) if x['predicate']=='literal_mention_in'))
    def test_wrong_source_annotation_refused(self):
        with pinned(self.db,self.f.pin):
            o=self.overlay();n=next(n for n in o['nodes'] if n['type']=='Transcript');n['attributes']['gene_id']='other'
            self.assertEqual(next(x for x in audit(self.db,o) if x['predicate']=='annotation_parent_of_transcript')['bounded_verdict'],'UNKNOWN')
    def test_exact_action_reexecution(self):
        with pinned(self.db,self.f.pin):
            o=self.overlay();a=audit(self.db,o);r=bounded_task(self.db,o,a);self.assertEqual(len(r),1);self.assertEqual(r[0]['bounded_task_status'],'SUPPORTED');self.assertEqual(r[0]['causal_gene'],'UNKNOWN')
    def test_check_worklist_no_fake_review(self):
        with pinned(self.db,self.f.pin):
            o=self.overlay();r=CheckBindings().evaluate(self.db,'acid',ReviewedClaims());c=check_worklist('acid',o,r);self.assertEqual(len(c),3);self.assertTrue(all(x['check_completion']=='NOT_ESTABLISHED' and not x['reviewed_propositions'] for x in c));r[0]['check_sha256']='0'*64
            with self.assertRaises(ValueError):check_worklist('acid',o,r)
    def test_source_probe_and_block_missing(self):
        with pinned(self.db,self.f.pin):
            p=probe(self.db,'gddh13_annotation');self.assertEqual(p['status'],'SOURCE_RECORD_READ');self.assertFalse(p['cross_resource_link']);self.assertEqual(len(PROBES),30)
            with self.assertRaises(ValueError):probe(self.db,'cropontology_co370')
    def test_genome_and_domain_dictionary(self):
        self.extend_fixture()
        with pinned(self.db,self.f.pin):
            o=self.overlay();n=next(n for n in o['nodes'] if n['type']=='GeneAnnotationRecord');v=extend_gene(self.db,n);self.assertEqual(v[0]['status'],'BOUNDED_LINK_SUPPORTED');self.assertTrue(all(x['status']=='BLOCKED' for x in v[1:]));d=next(n for n in o['nodes'] if n['type']=='DomainAnnotation');self.assertEqual(extend_annotation(self.db,d)[0]['status'],'BOUNDED_LINK_SUPPORTED')
    def test_exact_bibliographic_metadata_not_entailment(self):
        self.db.chmod(stat.S_IREAD|stat.S_IWRITE)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute("UPDATE literature_fulltext SET pmid='123'");self.f.f.xml.write_bytes(b'<article><front><article-meta><article-id pub-id-type="pmc">11165477</article-id><article-id pub-id-type="pmid">123</article-id></article-meta></front><body><p>Fixture Ma1.</p></body></article>')
            c.execute('CREATE TABLE literature_doc(pmcid TEXT,pmid TEXT,doi TEXT)');c.execute("INSERT INTO literature_doc VALUES ('PMC11165477','123','fixture-doi')");own(c,'europepmc_abstract_all',['literature_doc']);c.commit()
        self.f.seal()
        with pinned(self.db,self.f.pin):
            r=match_bibliographic_ids(self.db,'PMC11165477#p.1');self.assertEqual(r[0]['status'],'BOUNDED_LINK_SUPPORTED');self.assertFalse(r[0]['scientific_claim_approved']);self.assertEqual(r[1]['status'],'BLOCKED')
    def test_bridge_global_key_and_ppi_candidate(self):
        self.db.chmod(stat.S_IREAD|stat.S_IWRITE)
        with closing(sqlite3.connect(self.db)) as c:
            c.execute('CREATE TABLE marker_bridge_record(marker_id INT,dataset TEXT,status TEXT,assembly_id TEXT,scope TEXT,candidate_chr TEXT,candidate_start INT,candidate_stop INT)');c.execute("INSERT INTO marker_bridge_record VALUES (1,'d','candidate','asm','test','Chr1',10,11)")
            c.execute('CREATE TABLE marker_bridge_evidence(marker_id INT,chromosome TEXT,start INT,stop INT,source_line INT,match_field TEXT,source_sha256 TEXT,match_method TEXT)');c.execute("INSERT INTO marker_bridge_evidence VALUES (1,'Chr1',10,11,1,'label','hash','exact')");own(c,'rc29_marker_bridge',['marker_bridge_record','marker_bridge_evidence'])
            c.execute('CREATE TABLE native_ppi_endpoint(string_protein TEXT,sequence_sha256 TEXT,sequence_length INT,status TEXT)');c.execute("INSERT INTO native_ppi_endpoint VALUES ('P',?,10,'candidate')",('a'*64,));c.execute('CREATE TABLE native_ppi_reference_protein(reference_protein TEXT,sequence_sha256 TEXT,sequence_length INT,annotation_id TEXT,status TEXT)');c.execute("INSERT INTO native_ppi_reference_protein VALUES ('R',?,10,'G','candidate')",('a'*64,));own(c,'rc29_ppi_endpoint',['native_ppi_endpoint','native_ppi_reference_protein']);c.commit()
        self.f.seal()
        with pinned(self.db,self.f.pin):
            self.assertEqual(inspect_marker_bridge(self.db,1,'d')['status'],'SOURCE_BRIDGE_EVIDENCE_READ');self.assertEqual(inspect_marker_bridge(self.db,1,'wrong')['status'],'UNKNOWN');r=inspect_ppi_endpoint(self.db,'P','a'*64);self.assertEqual(r['status'],'STORED_SEQUENCE_HASH_CANDIDATES_READ');self.assertFalse(r['sequence_identity_independently_verified'])
        self.f.edit("INSERT INTO marker_bridge_record VALUES (1,'another','candidate','asm','test','Chr1',10,11)")
        with pinned(self.db,self.f.pin):self.assertEqual(inspect_marker_bridge(self.db,1,'d')['status'],'UNKNOWN')
    def test_unknown_coordinate_convention_not_upgraded(self):
        # The source registry itself can name an assembly rather than a coordinate convention.
        self.f.edit("UPDATE rm_resource SET coordinate_system='GDDH13_v1.1' WHERE resource_id IN ('gddh13_annotation','gdr_qtl_apple')")
        with pinned(self.db,self.f.pin):
            a=audit(self.db,self.overlay());e=next(v for v in a if v['predicate']=='overlaps_interval');self.assertEqual(e['bounded_verdict'],'SUPPORTED');self.assertIn('CONVENTION_UNVERIFIED',e['reason'])
    def test_prior_digest_check(self):
        with pinned(self.db,self.f.pin):
            o=self.overlay();x={'overlay':o}
            with tempfile.TemporaryDirectory() as t:
                p=Path(t)/'private';p.mkdir();f=p/'route_acid.json';f.write_text(json.dumps(x));s={'acid':{'output_sha256':digest(x),'new_links':len(o['links'])}};r=compare_prior(t,s,'acid',o);self.assertEqual(r['unchanged_edges'],len(o['links']));f.write_text('{}')
                with self.assertRaises(ValueError):compare_prior(t,s,'acid',o)
class Other(unittest.TestCase):
    def test_frozen_57_review_prompts(self):
        self.assertEqual(set(REQUIREMENTS),set(SEEDS));self.assertEqual(sum(map(len,REQUIREMENTS.values())),57)
        for rid in SEEDS:self.assertEqual(len(REQUIREMENTS[rid]),len(load('breeding_runtime/route_dossiers.json')[rid]['application_checks']))
    def test_procedure_review_spec(self):
        for pid in PROCS:
            p=compile_spec(pid,{});self.assertTrue(p['steps']);self.assertEqual(p['readiness'],'UNKNOWN');self.assertFalse(p['scientifically_authorized']);self.assertTrue(all(s['checkpoint']['state']=='UNKNOWN' for s in p['steps']))
        with self.assertRaises(ValueError):compile_spec('proc:hybridization',{'compatible_parents':'true'})
if __name__=='__main__':unittest.main()
