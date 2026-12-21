import unittest,sqlite3,tempfile,json,hashlib,gzip
from pathlib import Path
from contextlib import closing
from resource_manager.manager import ensure_meta,table_hash,install,sha256_file,verify_active_tables,rollback
from resource_manager.parsers_native import EC,GC,M,E,G,TABLES,parse_native_storage,validate_native_storage
from engine.provider import Provider

def fixture_register(c,rid,tables):
    # Fixture metadata only; never use for actual resources.
    c.execute("INSERT INTO rm_resource(resource_id,version,status,license_json,source_sha256,installed_at,recipe_sha256,tables_json,row_counts_json,content_hash) VALUES (?,?,?,?,?,?,?,?,?,?)",(rid,'fixture','ACTIVE',json.dumps({'effective':{'local_research':'ALLOW'}}),'fixture','fixture','fixture','{}','{}','fixture'))
    c.execute('INSERT INTO rm_active VALUES (?,?,?)',(rid,'fixture','fixture'))
    for t in tables:c.execute('INSERT INTO rm_table VALUES (?,?,?,?,?)',(t,rid,'fixture',c.execute('SELECT count(*) FROM '+t).fetchone()[0],table_hash(c,t)))
    c.commit()
class Native(unittest.TestCase):
 def test_roundtrip_and_tamper(self):
    with tempfile.TemporaryDirectory() as td:
        p=Path(td);src=p/'source.db';dest=p/'native.db'
        with closing(sqlite3.connect(src)) as c:
            ensure_meta(c)
            c.execute('CREATE TABLE '+M+' (marker_id INTEGER,legacy_start,status TEXT)');c.executemany('INSERT INTO '+M+' VALUES (?,?,?)',[(1,'','UNRESOLVED'),(2,None,'CONFLICTED')])
            c.execute('CREATE TABLE '+E+' ('+','.join(EC)+')');r=(1,'Chr01',1,1,'file',1,'ID','id','hash','属性'*200,'EXACT');c.executemany('INSERT INTO '+E+' VALUES ('+','.join('?'*11)+')',[r,r,(2,*r[1:])]);c.execute('CREATE TABLE '+G+' ('+','.join(GC)+')')
            base=['GDRM:1',1,'u','name','apple','apple','SNP','map','LG',None,2.5,'genome','Chr01',1,2,'array','','rs','publication'*100,'v','asm'];c.executemany('INSERT INTO '+G+' VALUES ('+','.join('?'*21)+')',[base,['GDRM:2',*base[1:18],None,*base[19:]]]);fixture_register(c,'rc29_marker_bridge',[M,E]);fixture_register(c,'gddh13_marker',[G])
        h=sha256_file(src);recipe=p/'recipe.json';lic=p/'license.json';recipe.write_text(json.dumps({'resource_id':'rc29_native_storage','version':'v1','source':{'expected_sha256':h},'parser':'rc29_native_storage','tables':TABLES,'license':{'mode':'user_attestation'}}));lic.write_text(json.dumps({'resource_id':'rc29_native_storage','accepted_by':'SYNTHETIC_FIXTURE','accepted_at':'test','basis':'synthetic','local_research':True}))
        result=install(recipe,src,dest,lic);self.assertEqual(result['status'],'OK',result);self.assertEqual(sha256_file(src),h)
        pr=Provider(dest);x=pr.native_query('marker_evidence',1);self.assertEqual(x['count_total'],2);self.assertEqual(x['rows'][0]['source_attributes'],r[9]);self.assertEqual(pr.native_query('gdr_marker','GDRM:2')['rows'][0]['publication'],None);self.assertEqual(pr.native_query('marker_evidence',1,purpose='model_transfer')['status'],'BLOCKED')
        rec=json.loads(recipe.read_text());rec['version']='v2';recipe.write_text(json.dumps(rec));self.assertEqual(install(recipe,src,dest,lic)['status'],'OK');rb=rollback(dest,'rc29_native_storage','v1');self.assertEqual(rb['status'],'OK',rb);self.assertEqual(pr.native_query('marker_evidence',1)['count_total'],2)
        with closing(sqlite3.connect(dest)) as c:c.execute('UPDATE native_source_record SET source_attributes="tampered"');c.commit()
        self.assertEqual(pr.native_query('marker_evidence',1)['status'],'BLOCKED')
 def test_endpoint_ambiguity(self):
    from resource_manager.parsers_endpoint import parse_endpoint
    from resource_manager.parsers_ppi import DIRECT_FILES
    with tempfile.TemporaryDirectory() as td,closing(sqlite3.connect(':memory:')) as c:
        p=Path(td)
        for name,text in [(DIRECT_FILES[1],'>3750.a\nAAA\n>3750.b\nBBB\n'),(DIRECT_FILES[3],'>t1\nAAA\n>t2\nAAA\n'),('GDDH13_v1.1_gene_models_20170612.gff3.gz','Chr01\tx\tgene\t1\t2\t.\t+\t.\tID=g1\nChr01\tx\tgene\t3\t4\t.\t+\t.\tID=g2\nChr01\tx\tmRNA\t1\t2\t.\t+\t.\tID=t1;Parent=g1\nChr01\tx\tmRNA\t3\t4\t.\t+\t.\tID=t2;Parent=g2\n')]:
            with gzip.open(p/name,'wt') as f:f.write(text)
        parse_endpoint(c,p,'','v');self.assertEqual(c.execute('SELECT status FROM native_ppi_endpoint ORDER BY string_protein').fetchall(),[('AMBIGUOUS_OR_UNRESOLVED_REFERENCE',),('NO_EXACT_SEQUENCE_MATCH',)])
if __name__=='__main__':unittest.main()
