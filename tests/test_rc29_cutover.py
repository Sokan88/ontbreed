import unittest,sqlite3,tempfile,os,json,stat
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
from resource_manager.manager import ensure_meta,write_integrity,sha256_file,verify_active_tables,rollback,install,sha256_json
from resource_manager.parsers_native import E,M,G,EC,GC
from resource_manager.native_cutover import build,ro,logical_hash,ENDPOINT_DDL
from resource_manager.native_snapshot import check
from engine.provider import Provider
from engine.action_registry import execute_local_native
from scripts.rc29_clone_cutover import compare,select,exercise
from test_rc29_native import fixture_register

class Cutover(unittest.TestCase):
 def fixture(self,p):
    src=p/'legacy.db'
    with closing(sqlite3.connect(src)) as c:
        ensure_meta(c)
        c.execute('CREATE TABLE '+M+' (marker_id INTEGER,legacy_start,status TEXT)');c.executemany('INSERT INTO '+M+' VALUES (?,?,?)',[(1,'','UNRESOLVED'),(2,None,'CONFLICTED')])
        c.execute('CREATE TABLE '+E+' ('+','.join(EC)+')');r=(1,'Chr01',1,1,'file',1,'ID','id','hash','属性'*200,'EXACT');c.executemany('INSERT INTO '+E+' VALUES ('+','.join('?'*11)+')',[r,r,(2,*r[1:])]);c.execute('CREATE TABLE '+G+' ('+','.join(GC)+')')
        base=['GDRM:1',1,'u','name','apple','apple','SNP','map','LG',None,2.5,'genome','Chr01',1,2,'array','','rs','publication'*100,'v','asm'];c.executemany('INSERT INTO '+G+' VALUES ('+','.join('?'*21)+')',[base,['GDRM:2',*base[1:18],None,*base[19:]]]);fixture_register(c,'rc29_marker_bridge',[M,E]);fixture_register(c,'gddh13_marker',[G])
        c.execute('CREATE TABLE gddh13_gene(gene_id TEXT,name TEXT,chr TEXT,start INTEGER,end INTEGER,strand TEXT,assembly_id TEXT)');c.execute("INSERT INTO gddh13_gene VALUES ('gene1','name','Chr01',1,3,'+','asm')");fixture_register(c,'gddh13_annotation',['gddh13_gene'])
        c.execute("UPDATE rm_resource SET assembly_id='asm',taxon='apple',coordinate_system='one_based_closed'")
        c.execute('CREATE TABLE genotype_call(dataset TEXT,marker_id INTEGER,sample TEXT,genotype TEXT,dosage INTEGER)');c.executemany('INSERT INTO genotype_call VALUES (?,?,?,?,?)',[('dataset'*80,1,'sample'*80,'AB',1),('dataset'*80,1,'sample'*80,'BA',1),('dataset'*80,2,'sample'*80,None,None),('dataset'*80,2,'sample'*80,'',None),('dataset'*80,1,'sample'*80,'AB',1)]*200);fixture_register(c,'genotype_fixture',['genotype_call']);c.commit()
    write_integrity(src);return src
 def test_clone_parity_and_rollback(self):
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);s=self.fixture(p);d=p/'native.db';h=sha256_file(s);r=build(s,d)
        try:
            self.assertEqual(r['status'],'PASS_CLONE_STORAGE');self.assertEqual(sha256_file(s),h);self.assertEqual(r['tables']['genotype_call']['status'],'CONVERTED')
            with patch.dict(os.environ,{'ONTBREED_NATIVE_PIN':r['native_sha256'],'ONTBREED_NATIVE_PATH':str(d),'ONTBREED_NATIVE_CACHE':'1','ONTBREED_NATIVE_LOCAL_TEST':'1'}):
                with closing(ro(d)) as c:
                    self.assertEqual(logical_hash(c,'genotype_call')['rows'],1000);self.assertEqual(verify_active_tables(c,'gddh13_marker','fixture')['status'],'OK');self.assertTrue(check(c)['cache_hit'])
                self.assertEqual(Provider(d).native_query('marker_evidence',1)['count_total'],2)
                self.assertEqual(Provider(d).query('Marker','u')['state'],'AMBIGUOUS');self.assertEqual(Provider(s).query('Marker','u')['state'],'AMBIGUOUS')
                x=execute_local_native('marker_interval_genes',d,'GDRM:1');self.assertEqual(x['status'],'OK',x);self.assertEqual(x['relations'][0]['object_id'],'gene1');self.assertFalse(x['scientific_claim_approved'])
                self.assertEqual(execute_local_native('marker_interval_genes',d,'GDRM:1',purpose='model_transfer')['status'],'BLOCKED')
                self.assertEqual(rollback(d,'gddh13_marker')['status'],'BLOCKED');self.assertEqual(install('absent','absent',d,'absent')['status'],'BLOCKED')
                r['parity']=compare(s,d,r['native_sha256'],['GDRM:1'],[]);self.assertEqual(r['parity']['status'],'PASS_LOCAL_CLONE_PARITY',r['parity'])
                ptr=p/'pointer.json';self.assertEqual(select(ptr,s,d,r,'activate')['active_path'],str(d));self.assertEqual(select(ptr,s,d,r,'rollback')['active_path'],str(s));self.assertEqual(sha256_file(s),h)
        finally:d.chmod(stat.S_IREAD|stat.S_IWRITE)
 def test_pin_tamper_and_denial(self):
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);s=self.fixture(p);d=p/'native.db';r=build(s,d)
        try:
            with patch.dict(os.environ,{'ONTBREED_NATIVE_PIN':'0'*64,'ONTBREED_NATIVE_PATH':str(d),'ONTBREED_NATIVE_LOCAL_TEST':'1'}):self.assertEqual(Provider(d).native_query('marker_evidence',1)['status'],'BLOCKED')
            with patch.dict(os.environ,{'ONTBREED_NATIVE_PIN':r['native_sha256'],'ONTBREED_NATIVE_PATH':str(d),'ONTBREED_NATIVE_LOCAL_TEST':'1','ONTBREED_NATIVE_CACHE':'1'}):
                self.assertEqual(Provider(d).native_query('marker_evidence',1)['status'],'OK');d.chmod(stat.S_IREAD|stat.S_IWRITE)
                with closing(sqlite3.connect(d)) as c:c.execute("UPDATE native_source_record SET source_attributes='tamper'");c.commit()
                self.assertEqual(Provider(d).native_query('marker_evidence',1)['status'],'BLOCKED')
        finally:d.chmod(stat.S_IREAD|stat.S_IWRITE)
 def test_endpoint_merge_and_pointer_exercise(self):
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);s=self.fixture(p);e=p/'endpoint.db';d=p/'native.db'
        with closing(sqlite3.connect(s)) as c:
            c.execute('CREATE TABLE protein_interaction(gene_a TEXT,gene_b TEXT,source_version TEXT,combined_score REAL)');c.execute("INSERT INTO protein_interaction VALUES ('gene1','gene2','v',500)");fixture_register(c,'arabidopsis_string_ppi_bundle',['protein_interaction']);c.execute("UPDATE rm_resource SET source_sha256=? WHERE resource_id='arabidopsis_string_ppi_bundle'",('a'*64,));c.execute("UPDATE rm_resource SET source_sha256=? WHERE resource_id='gddh13_annotation'",('b'*64,));c.commit()
        write_integrity(s)
        with closing(sqlite3.connect(e)) as c:
            ensure_meta(c)
            for t,ddl in ENDPOINT_DDL.items():c.execute('CREATE TABLE '+t+'('+ddl+')')
            c.execute("INSERT INTO native_ppi_endpoint VALUES ('3750.p','seq',3,'UNIQUE_GENE_SEQUENCE_CANDIDATE','gene1')");c.execute("INSERT INTO native_ppi_reference_protein VALUES ('ref','seq',3,'tx','ANNOTATION_CANDIDATE')");c.execute("INSERT INTO native_ppi_reference_gene VALUES ('ref','seq','gene1','GFF_PARENT',1)");c.execute("INSERT INTO native_ppi_input VALUES ('GDDH13_v1.1_gene_models_20170612.gff3.gz',?)",('b'*64,));fixture_register(c,'rc29_ppi_endpoint',list(ENDPOINT_DDL));c.execute("UPDATE rm_resource SET source_sha256=?",('a'*64,));rec={'test_only':True};c.execute('INSERT INTO rm_license VALUES (?,?,?,?,?,?)',('rc29_ppi_endpoint','fixture',json.dumps(rec),sha256_json(rec),'test','synthetic'));c.commit()
        h=sha256_file(e);r=build(s,d,endpoint=e)
        try:
            self.assertEqual(sha256_file(e),h);self.assertEqual(r['endpoint_import']['resource_id'],'rc29_ppi_endpoint')
            with patch.dict(os.environ,{}):
                r['parity']=compare(s,d,r['native_sha256'],['GDRM:1'],[],e);self.assertEqual(r['parity']['status'],'PASS_LOCAL_CLONE_PARITY',r['parity']);self.assertTrue(r['parity']['endpoint_query']['equal'])
                self.assertEqual(exercise(p/'pointer.json',s,d,r,['GDRM:1'],[])['status'],'PASS_LOCAL_POINTER_ROLLBACK')
                ptr=p/'failure_pointer.json';select(ptr,s,d,r,'activate');d.chmod(stat.S_IREAD|stat.S_IWRITE)
                with closing(sqlite3.connect(d)) as c:c.execute("UPDATE native_ppi_endpoint SET status='tamper'");c.commit()
                self.assertEqual(select(ptr,s,d,r,'rollback')['active_path'],str(s))
        finally:d.chmod(stat.S_IREAD|stat.S_IWRITE)
 def test_qtl_action_parity(self):
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);s=self.fixture(p);d=p/'native.db'
        with closing(sqlite3.connect(s)) as c:
            c.execute('CREATE TABLE apple_qtl(qtl_id TEXT,label TEXT,type TEXT,trait TEXT,trait_category TEXT,dataset TEXT,genome TEXT,chr TEXT,start INTEGER,end INTEGER,location TEXT,p_value REAL,lod REAL,r2 REAL,assembly_id TEXT)')
            c.execute("INSERT INTO apple_qtl VALUES ('GDR:1','q','QTL','trait','category','study','genome','Chr01',1,3,'Chr01:1..3',0.01,2,0.1,'asm')");fixture_register(c,'gdr_qtl_apple',['apple_qtl']);c.execute("UPDATE rm_resource SET assembly_id='asm',taxon='apple',coordinate_system='one_based_closed' WHERE resource_id='gdr_qtl_apple'");c.commit()
        write_integrity(s);r=build(s,d)
        try:
            with patch.dict(os.environ,{}):
                parity=compare(s,d,r['native_sha256'],['GDRM:1'],['GDR:1']);self.assertEqual(parity['status'],'PASS_LOCAL_CLONE_PARITY',parity)
        finally:d.chmod(stat.S_IREAD|stat.S_IWRITE)
 def test_denied_source(self):
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);s=self.fixture(p);d=p/'native.db'
        with closing(sqlite3.connect(s)) as c:c.execute("UPDATE rm_resource SET license_json=? WHERE resource_id='gddh13_annotation'",(json.dumps({'effective':{'local_research':'DENY'}}),));c.commit()
        h=sha256_file(s)
        with self.assertRaisesRegex(ValueError,'local-use not attested'):build(s,d)
        self.assertEqual(sha256_file(s),h)
if __name__=='__main__':unittest.main()
