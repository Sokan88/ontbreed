import hashlib,json,os,sqlite3,stat,tempfile,unittest
from pathlib import Path
from contextlib import closing
from resource_manager.manager import ensure_meta,sha256_file
from resource_manager.native_snapshot import MARK
from resource_manager.actions import qtl_interval_genes
from scripts.rc29_patch7 import pinned
from engine.p7b_research import action,route,query_catalog,SEEDS
from engine.scope_gate import ResearchContext,evaluate
from engine.action_registry import ACTIONS
from test_rc29_patch7 import own

class P7B(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name);self.db=self.p/'fixture.sqlite';self.xml=self.p/'PMC11165477.xml'
        self.xml.write_bytes(b'<article><front><article-meta><article-id pub-id-type="pmc">11165477</article-id></article-meta></front><body><p>Fixture Ma1 and malate, not a scientific claim.</p></body></article>')
        sha=sha256_file(self.xml)
        with closing(sqlite3.connect(self.db)) as c:
            ensure_meta(c);c.execute('CREATE TABLE '+MARK+' (logical_table TEXT PRIMARY KEY, rows INTEGER, content_hash TEXT)')
            c.execute('CREATE TABLE gdr_qtl_catalog(source_row INTEGER PRIMARY KEY,source_record_id TEXT,"Organism" TEXT,"Trait Name" TEXT,"Dataset" TEXT,"Genome" TEXT)')
            c.executemany('INSERT INTO gdr_qtl_catalog VALUES (?,?,?,?,?,?)',[(1,'fixture1','Malus domestica','acidity','popA','asm'),(2,'fixture2','Prunus persica','acidity','popB','asm'),(3,'fixture3','Malus domestica','fruit weight','popA','asm')]);own(c,'gdr_qtl_catalog',['gdr_qtl_catalog'])
            c.execute('CREATE TABLE apple_qtl(qtl_id TEXT,label TEXT,type TEXT,trait TEXT,trait_category TEXT,dataset TEXT,genome TEXT,chr TEXT,start INT,end INT,location TEXT,p_value REAL,lod REAL,r2 REAL,assembly_id TEXT)')
            c.execute('INSERT INTO apple_qtl VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',('fixtureQ','fixture','QTL','acidity','fruit','popA','asm','Chr1',10,30,'fixture',None,None,None,'asm'));own(c,'gdr_qtl_apple',['apple_qtl'])
            c.execute('CREATE TABLE gddh13_gene(gene_id TEXT,name TEXT,chr TEXT,start INT,end INT,strand TEXT,assembly_id TEXT)')
            c.execute("INSERT INTO gddh13_gene VALUES ('fixtureG','fixture','Chr1',20,40,'+','asm')");own(c,'gddh13_annotation',['gddh13_gene'])
            c.execute("UPDATE rm_resource SET assembly_id='asm',coordinate_system='one_based_closed',taxon='Malus domestica' WHERE resource_id IN ('gddh13_annotation','gdr_qtl_apple')")
            c.execute('CREATE TABLE literature_fulltext(pmid TEXT,pmcid TEXT PRIMARY KEY,jats_path TEXT,sha256 TEXT,n_bytes INTEGER,fetched_at TEXT,source_version TEXT)')
            c.execute('INSERT INTO literature_fulltext VALUES (?,?,?,?,?,?,?)',(None,'PMC11165477',str(self.xml),sha,self.xml.stat().st_size,'fixture','v'))
            own(c,'literature_fulltext',['literature_fulltext'],record={'basis':'SYNTHETIC_TEST_ONLY','article_decisions':[{'file':self.xml.name,'sha256':sha,'article_rights_confirmed':True,'third_party_reviewed':True,'basis':'fixture','status':'CC_BY_CANDIDATE_REVIEW_REQUIRED'}]});c.commit()
        self.db.chmod(stat.S_IREAD if os.name=='nt' else 0o444);self.pin=sha256_file(self.db)
    def tearDown(self):
        self.db.chmod(stat.S_IREAD|stat.S_IWRITE);self.tmp.cleanup()
    def test_all_14_conditions(self):
        for aid,contract in ACTIONS.items():
            x=evaluate(ResearchContext('fixture',aid),{})
            self.assertEqual(x['required_conditions'],contract['required_conditions']);self.assertEqual(x['rule_decision'],'NEEDS_INFO')
            self.assertTrue(all(k in x['conditions'] for k in contract['required_conditions']))
    def test_source_route_with_position_and_passage(self):
        with pinned(self.db,self.pin):
            x=route(str(self.db),'acid');self.assertEqual(x['bounded_result'],'POSITIONAL_CANDIDATES_ONLY');self.assertEqual(x['target_judgment'],'UNKNOWN');self.assertEqual(x['catalogue']['total'],1)
            self.assertEqual(len(x['private_passages']),1);self.assertTrue(any(r['predicate']=='overlaps_interval' for r in x['relations']));self.assertTrue(any(r['predicate']=='literal_mention_in' for r in x['relations']));self.assertFalse(any(r['scientific_claim_approved'] for r in x['relations']))
            self.assertEqual(x['actions'][0]['gate']['rule_decision'],'ELIGIBLE')
    def test_wrong_assembly_and_missing_id(self):
        with pinned(self.db,self.pin):
            x=action(str(self.db),'locate_candidates',record_id='fixtureQ',assembly='wrong');self.assertEqual(x['gate']['rule_decision'],'NOT_ELIGIBLE')
            x=action(str(self.db),'locate_candidates',record_id='missing');self.assertEqual(x['gate']['rule_decision'],'NEEDS_INFO')
    def test_tampered_article_and_wrong_pin(self):
        with pinned(self.db,self.pin):
            self.xml.write_bytes(self.xml.read_bytes()+b' ');x=route(str(self.db),'acid');self.assertFalse(x['private_passages']);self.assertFalse(any(r['predicate']=='literal_mention_in' for r in x['relations']))
        with pinned(self.db,'0'*64):self.assertEqual(query_catalog(str(self.db),'Malus',('acidity',))['status'],'BLOCKED')
    def test_no_model_transfer(self):
        with pinned(self.db,self.pin):self.assertEqual(qtl_interval_genes(str(self.db),'fixtureQ',purpose='model_transfer')['status'],'BLOCKED')
    def test_seed_all_routes_and_missing_routes(self):
        with pinned(self.db,self.pin):
            self.assertEqual(len(SEEDS),19)
            for rid in SEEDS:
                x=route(str(self.db),rid);self.assertFalse(x['scientific_claim_approved']);self.assertEqual(x['target_judgment'],'UNKNOWN')
            with self.assertRaises(ValueError):route(str(self.db),'not_registered')
    def test_revoked_permission_in_independent_fixture(self):
        self.db.chmod(stat.S_IREAD|stat.S_IWRITE)
        with closing(sqlite3.connect(self.db)) as c:
            lic=json.loads(c.execute("SELECT license_json FROM rm_resource WHERE resource_id='gdr_qtl_catalog'").fetchone()[0]);lic['effective']['local_research']='DENY';c.execute("UPDATE rm_resource SET license_json=? WHERE resource_id='gdr_qtl_catalog'",(json.dumps(lic),));c.commit()
        self.db.chmod(stat.S_IREAD if os.name=='nt' else 0o444)
        with pinned(self.db,sha256_file(self.db)):self.assertEqual(query_catalog(str(self.db),'Malus',('acidity',))['status'],'BLOCKED')
if __name__=='__main__':unittest.main()
