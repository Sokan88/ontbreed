import hashlib,json,os,sqlite3,stat,tempfile,unittest
from pathlib import Path
from contextlib import closing
from resource_manager.manager import ensure_meta,sha256_file
from resource_manager.native_snapshot import MARK
from scripts.rc29_patch7 import pinned
from engine.p7b2_science import (passport,pedigree,study_sample,marker_in_dataset,measurement_availability,execute,aggregate,state,ReviewedClaims,run_route,digest,assess_method,evaluate_rules,accession_discovery,registered)
from test_rc29_patch7 import own
import test_rc29_patch7b

class B2(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.db=self.root/'test.sqlite';self.xml=self.root/'PMC11165477.xml'
        self.xml.write_bytes(b'<article><front><article-meta><article-id pub-id-type="pmc">11165477</article-id></article-meta></front><body><p>Fixture observation only, not biological evidence.</p></body></article>')
        with closing(sqlite3.connect(self.db)) as c:
            ensure_meta(c);c.execute('CREATE TABLE '+MARK+' (logical_table TEXT PRIMARY KEY,rows INTEGER,content_hash TEXT)')
            c.execute('CREATE TABLE gdr_germplasm("Name" TEXT,"Unique Name" TEXT,"Type" TEXT,"Organism" TEXT,"Accession" TEXT,"Institutional Name" TEXT,"Cultivar" TEXT,"Dataset" TEXT,"Maternal Parent" TEXT,"Paternal Parent" TEXT,"Pedigree" TEXT,"Citation" TEXT)')
            c.executemany('INSERT INTO gdr_germplasm VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',[
                ('same','a','Accession','Malus domestica','PI 1','I','same','d','parent A',None,None,None),
                ('same','b','Accession','Prunus persica','PI 1','J','same','d',None,None,None,None),
                ('same','dup','Accession','Malus domestica','PI 2','I','same','d',None,None,None,None),
                ('same','dup','Accession','Malus domestica','PI 2','J','same','d',None,None,None,None)])
            own(c,'gdr_germplasm',['gdr_germplasm'])
            c.execute('CREATE TABLE genotype_source(dataset TEXT PRIMARY KEY,species TEXT,n_samples INT,n_markers INT,n_calls INT,source_version TEXT)');c.execute("INSERT INTO genotype_source VALUES ('d','Malus domestica',2,1,2,'v')")
            c.execute('CREATE TABLE genotype_marker(marker_id INT,dataset TEXT,marker_name TEXT,gdr_name TEXT,landmark TEXT,pos_start INT,pos_stop INT,resolved INT)');c.execute("INSERT INTO genotype_marker VALUES (1,'d','m','m','chr1',1,2,1)")
            c.execute('CREATE TABLE genotype_call(dataset TEXT,marker_id INT,sample TEXT,genotype TEXT,dosage INT)');c.executemany('INSERT INTO genotype_call VALUES (?,?,?,?,?)',[('d',1,'s','AA',0),('d',1,'dup','AA',0),('d',1,'dup','BB',2)])
            own(c,'gdr_publication_genotype_bundle',['genotype_source','genotype_marker','genotype_call'])
            c.execute('CREATE TABLE phenotype(value REAL)');c.execute('INSERT INTO phenotype VALUES (42)') # unregistered, must never read
            c.execute('CREATE TABLE literature_fulltext(pmid TEXT,pmcid TEXT PRIMARY KEY,jats_path TEXT,sha256 TEXT,n_bytes INT,fetched_at TEXT,source_version TEXT)')
            h=sha256_file(self.xml);c.execute('INSERT INTO literature_fulltext VALUES (?,?,?,?,?,?,?)',(None,'PMC11165477',str(self.xml),h,self.xml.stat().st_size,'fixture','v'))
            own(c,'literature_fulltext',['literature_fulltext'],record={'basis':'SYNTHETIC_TEST_ONLY','article_decisions':[{'file':self.xml.name,'sha256':h,'article_rights_confirmed':True,'third_party_reviewed':True,'basis':'fixture','status':'CC_BY_CANDIDATE_REVIEW_REQUIRED'}]});c.commit()
        self.db.chmod(stat.S_IREAD if os.name=='nt' else 0o444);self.pin=sha256_file(self.db);self.ctx=pinned(self.db,self.pin);self.ctx.__enter__()
        self.key={'Unique Name':'a','Dataset':'d'}
    def tearDown(self):self.ctx.__exit__(None,None,None);self.db.chmod(stat.S_IREAD|stat.S_IWRITE);self.tmp.cleanup()
    def test_exact_source_not_same_name_join(self):
        p=passport(self.db,'gdr_germplasm',self.key);q=passport(self.db,'gdr_germplasm',{'Unique Name':'b','Dataset':'d'})
        self.assertEqual(p['status'],'OK');self.assertNotEqual(p['material']['id'],q['material']['id']);self.assertEqual(p['cross_source_identity'],'UNKNOWN');self.assertEqual(accession_discovery(self.db,'gdr_germplasm','PI 1')['match_count'],2)
    def test_duplicate_and_missing(self):
        self.assertEqual(passport(self.db,'gdr_germplasm',{'Unique Name':'dup','Dataset':'d'})['status'],'AMBIGUOUS')
        self.assertEqual(passport(self.db,'gdr_germplasm',{'Unique Name':"' OR 1=1 --",'Dataset':'d'})['status'],'DATA_GAP')
    def test_pedigree_label_not_parentage(self):
        p=pedigree(self.db,'gdr_germplasm',self.key);self.assertEqual(p['status'],'OK');self.assertFalse(p['biological_parentage_validated']);self.assertEqual(p['parent_identity'],'UNKNOWN')
        self.assertEqual(pedigree(self.db,'gdr_germplasm',{'Unique Name':'b','Dataset':'d'})['status'],'DATA_GAP')
    def test_study_sample_duplicate_and_scope(self):
        p=study_sample(self.db,'d',1,'s');self.assertEqual(p['status'],'OK');self.assertEqual(p['external_identity'],'UNKNOWN');self.assertEqual(study_sample(self.db,'d',1,'dup')['status'],'AMBIGUOUS');self.assertEqual(study_sample(self.db,'other',1,'s')['status'],'DATA_GAP')
        r=execute(self.db,'resolve_study_material',{'dataset':'d','marker_id':1,'sample':'s'});self.assertEqual(r['judgment'],'SUPPORTED');self.assertFalse(r['scientific_claim_approved'])
    def test_marker_utility_not_position(self):
        self.assertEqual(marker_in_dataset(self.db,'d',1)['marker_utility']['state'],'UNKNOWN')
        r=execute(self.db,'evaluate_marker_utility',{'dataset':'d','marker_id':1});self.assertEqual(r['judgment'],'UNKNOWN')
        with self.assertRaises(ValueError):execute(self.db,'evaluate_marker_utility',{'dataset':'d','marker_id':1,'marker_utility':'SUPPORTED'})
    def test_unregistered_phenotype_not_read(self):
        self.assertEqual(measurement_availability(self.db)['status'],'DATA_GAP');r=execute(self.db,'retrieve_trait_records',{});self.assertEqual(r['judgment'],'UNKNOWN');self.assertNotIn('42',json.dumps(r))
    def test_aggregate_four_states(self):
        for s in ('SUPPORTED','REFUTED','CONFLICTED','UNKNOWN'):self.assertEqual(aggregate([state(s)]),s)
        self.assertEqual(aggregate([state('SUPPORTED'),state('UNKNOWN')]),'UNKNOWN');self.assertEqual(aggregate([]),'UNKNOWN')
    def review(self,decisions=('SUPPORTED',),wrong_hash=False):
        scope={'taxon':'Malus domestica','population':'fixture P','trait':'fixture trait','method':'fixture method','assembly':'fixture assembly'};prop='Synthetic statement, not a scientific result.'
        rows=[{'review_id':'fixture'+str(i),'route_id':'acid','proposition':prop,'scope':scope,'review_status':'HUMAN_REVIEWED','decision':d,'reviewer':'SYNTHETIC TEST ONLY','approval_ref':'fixture','review_basis':'fixture only','quote':'Fixture observation only','pmcid':'PMC11165477','locator':'PMC11165477#p.1','source_version':'v','source_sha256':sha256_file(self.xml),'paragraph_sha256':'0'*64 if wrong_hash else hashlib.sha256(b'Fixture observation only, not biological evidence.').hexdigest()} for i,d in enumerate(decisions)]
        path=self.root/'review.json';path.write_text(json.dumps({'schema':'p7b2-local-review-v1','reviews':rows}));return ReviewedClaims(path,sha256_file(path)),prop,scope,path
    def test_review_support_refute_conflict_and_pin(self):
        for ds,expected in [(('SUPPORTED',),'SUPPORTED'),(('REFUTED',),'REFUTED'),(('SUPPORTED','REFUTED'),'CONFLICTED')]:
            r,p,s,path=self.review(ds);self.assertEqual(r.assess(self.db,'acid',p,s,['PMC11165477'])['state'],expected)
            with self.assertRaises(ValueError):ReviewedClaims(path,'0'*64)
            self.assertEqual(r.assess(self.db,'acid',p,{**s,'taxon':'Prunus persica'},['PMC11165477'])['state'],'UNKNOWN')
            self.assertEqual(r.assess(self.db,'acid',p,s,['PMC999'])['state'],'UNKNOWN')
    def test_review_bad_hash_and_tampered_article(self):
        r,p,s,_=self.review(wrong_hash=True);self.assertEqual(r.assess(self.db,'acid',p,s,['PMC11165477'])['state'],'UNKNOWN')
        r,p,s,_=self.review();self.xml.write_bytes(self.xml.read_bytes()+b' ');self.assertEqual(r.assess(self.db,'acid',p,s,['PMC11165477'])['state'],'UNKNOWN')
    def test_network_recovery_rejects_wrong_bytes(self):
        from scripts.rc29_p7b2_network_recover import find,SIZE
        import zipfile
        p=self.root/'wrong.html';p.write_bytes(b'x'*SIZE)
        z=self.root/'wrong.zip'
        with zipfile.ZipFile(z,'w') as f:f.write(p,'network_runtime/index_decoupled.html')
        self.assertIsNone(find([z],[p]))
    def test_permission_revocation(self):
        self.db.chmod(stat.S_IREAD|stat.S_IWRITE)
        with closing(sqlite3.connect(self.db)) as c:
            lic=json.loads(c.execute("SELECT license_json FROM rm_resource WHERE resource_id='gdr_germplasm'").fetchone()[0]);lic['effective']['local_research']='DENY';c.execute("UPDATE rm_resource SET license_json=? WHERE resource_id='gdr_germplasm'",(json.dumps(lic),));c.commit()
        self.db.chmod(stat.S_IREAD if os.name=='nt' else 0o444)
        with pinned(self.db,sha256_file(self.db)):
            x=execute(self.db,'investigate_identity',{'resource':'gdr_germplasm','key':self.key});self.assertEqual(x['operations']['passport']['status'],'BLOCKED')
    def test_method_and_rule_scope_not_empirical_claim(self):
        self.assertEqual(assess_method('method:ph-meter','titratable_acidity')['judgment'],'REFUTED');self.assertEqual(assess_method('method:ph-meter','ph')['judgment'],'UNKNOWN')
        r=evaluate_rules({'crop':'peach','task':'cultivar-development'});self.assertEqual(r['rules_count'],27);self.assertEqual(r['baseline_manifest_count'],36);self.assertFalse(r['scientific_recommendation_released'])
        with self.assertRaises(ValueError):evaluate_rules({'bud_sport_observed':True})

class RoutePosition(unittest.TestCase):
    # Reuse actual Batch1 synthetic fixture without importing it into discovery.
    def test_position_action_and_route_bounded(self):
        f=test_rc29_patch7b.P7B();f.setUp()
        try:
            with pinned(f.db,f.pin):
                x=execute(f.db,'locate_candidates',{'record_id':'fixtureQ','kind':'qtl','assembly':'asm'});self.assertEqual(x['judgment'],'SUPPORTED');self.assertFalse(x['scientific_claim_approved']);self.assertEqual(execute(f.db,'locate_candidates',{'record_id':'fixtureQ','kind':'qtl','assembly':'wrong'})['judgment'],'REFUTED')
                x=run_route(f.db,'acid');self.assertEqual(x['target_judgment'],'UNKNOWN');self.assertEqual(x['full_application_judgment'],'UNKNOWN')
                # A reviewed local proposition can change the scoped state, but not full route completion.
                scope={'taxon':'Malus domestica','population':'fixture','trait':'fixture','method':'fixture','assembly':'asm'}
                prop='Synthetic fixture statement only.';text='Fixture Ma1 and malate, not a scientific claim.'
                rev={'review_id':'r1','route_id':'acid','proposition':prop,'scope':scope,'review_status':'HUMAN_REVIEWED','decision':'SUPPORTED','reviewer':'SYNTHETIC TEST ONLY','approval_ref':'fixture','review_basis':'fixture','quote':'Fixture Ma1 and malate','pmcid':'PMC11165477','locator':'PMC11165477#p.1','source_version':'v','source_sha256':sha256_file(f.xml),'paragraph_sha256':hashlib.sha256(text.encode()).hexdigest()}
                path=f.p/'review.json';path.write_text(json.dumps({'schema':'p7b2-local-review-v1','reviews':[rev]}));r=ReviewedClaims(path,sha256_file(path))
                target={'proposition':prop,'scope':scope,'question_sha256':digest(x['question'])}
                y=run_route(f.db,'acid',r,target);self.assertEqual(y['target_judgment'],'SUPPORTED');self.assertEqual(y['full_application_judgment'],'UNKNOWN');self.assertFalse(y['scientific_claim_approved'])
                self.assertEqual(run_route(f.db,'acid',r,{**target,'scope':{**scope,'taxon':'Prunus persica'}})['target_judgment'],'UNKNOWN')
        finally:f.tearDown()
if __name__=='__main__':unittest.main()
