import csv,hashlib,json,os,sqlite3,stat,tempfile,unittest
from contextlib import closing
from pathlib import Path
from resource_manager.professional_storage import register,sequence,genotype,slice_sequence,qtl_archive,inflate,pack
from resource_manager.manager import ensure_meta,table_hash,sha256_json,sha256_file,write_integrity
from resource_manager.native_cutover import logical_hash,ro
from resource_manager.native_snapshot import MARK
from resource_manager.parsers_qtl_catalog import COLUMNS,parse_catalog
from scripts.rc29_patch7 import build,pinned
from engine.provider import Provider

# All rights here are synthetic fixture data, never reusable permission records.
def own(c,rid,tables,source='a'*64,record=None):
    record=record or {'basis':'SYNTHETIC_TEST_ONLY'};lic={'mode':'user_attestation','record':record,'effective':{'local_research':'ALLOW','redistribute':'DENY','external_model_transfer':'DENY','service_provision':'DENY'}}
    c.execute('INSERT INTO rm_resource(resource_id,version,status,installed_at,source_sha256,recipe_sha256,tables_json,row_counts_json,content_hash,license_json) VALUES (?,?,?,?,?,?,?,?,?,?)',(rid,'v','ACTIVE','fixture',source,'fixture','[]','{}','fixture',json.dumps(lic)))
    c.execute('INSERT INTO rm_active VALUES (?,?,?)',(rid,'v','fixture'))
    c.execute('INSERT INTO rm_license VALUES (?,?,?,?,?,?)',(rid,'v',json.dumps(record),sha256_json(record),'fixture','user_attestation'))
    for t in tables:
        n,h=logical_hash(c,t).values();c.execute('INSERT INTO rm_table VALUES (?,?,?,?,?)',(t,rid,'v',n,h))

def make_qtl(p):
    with p.open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f,delimiter='\t',lineterminator='\r\n');w.writerow(['',*COLUMNS]);w.writerow(['1',*['first']*len(COLUMNS)]);w.writerow(['citation continuation']);w.writerow(['2',*['second']*len(COLUMNS)])
    return p

def document_fixture(p,xml=None):
    if xml is None:xml=b'<article><front><article-meta><article-id pub-id-type="pmc">123</article-id><article-id pub-id-type="pmid">5</article-id></article-meta></front><body><p>Apple <italic>gene</italic> study.</p><p>Other apple paragraph.</p></body></article>'
    p.write_bytes(xml);return hashlib.sha256(xml).hexdigest()

class P7(unittest.TestCase):
    def test_sequence_cross_chunk(self):
        with closing(register(sqlite3.connect(':memory:'))) as c:
            c.execute('CREATE TABLE gddh13_genome_sequence(chr TEXT PRIMARY KEY,length INTEGER,sequence TEXT,source_version TEXT,assembly_id TEXT)')
            s=('AaCGTNRY-🙂'*20000);c.execute('INSERT INTO gddh13_genome_sequence VALUES (?,?,?,?,?)',('Chr1',len(s),s,'v','asm'))
            h=logical_hash(c,'gddh13_genome_sequence');sql=sequence(c,'gddh13_genome_sequence');c.execute('DROP TABLE gddh13_genome_sequence');c.execute('CREATE VIEW gddh13_genome_sequence AS '+sql)
            self.assertEqual(logical_hash(c,'gddh13_genome_sequence'),h);self.assertEqual(slice_sequence(c,'gddh13_genome_sequence','Chr1',65530,65560),s[65530:65560]);self.assertEqual(slice_sequence(c,'gddh13_genome_sequence','missing',0,1),None)
            with self.assertRaises(ValueError):slice_sequence(c,'gddh13_genome_sequence','Chr1',0,len(s)+1)
    def test_genotype_duplicates_null_and_blocks(self):
        with closing(register(sqlite3.connect(':memory:'))) as c:
            c.execute('CREATE TABLE genotype_call(dataset TEXT,marker_id INTEGER,sample TEXT,genotype TEXT,dosage INTEGER)')
            rows=[('d',1,'s','',None),('d',1,'s',None,None),('d',1,'s','BA',1),('d',1,'样本','A|T',None),('d',2,'x','AA',0),('other',1,'z','BB',2)]*300;c.executemany('INSERT INTO genotype_call VALUES (?,?,?,?,?)',rows)
            h=logical_hash(c,'genotype_call');sql=genotype(c);c.execute('DROP TABLE genotype_call');c.execute('CREATE VIEW genotype_call AS '+sql)
            self.assertEqual(logical_hash(c,'genotype_call'),h);self.assertEqual(c.execute('SELECT count(*) FROM genotype_call WHERE marker_id=1 AND dataset="d"').fetchone()[0],1200)
    def test_corrupt_block(self):
        for b in (b'bad',pack('text')+b'x'):
            with self.assertRaises((ValueError,Exception)):inflate(b)
    def test_qtl_raw_roundtrip_and_events(self):
        with tempfile.TemporaryDirectory() as td,closing(sqlite3.connect(':memory:')) as c:
            p=make_qtl(Path(td)/'q.tsv');parse_catalog(c,p,'','v');h=sha256_file(p);r=qtl_archive(c,p,h);self.assertEqual(r['retained_unassigned_events'],1);self.assertEqual(r['structured_rows'],2);self.assertEqual(c.execute('SELECT source_row,preceding_record_source_row,raw_field FROM p7_qtl_source_event').fetchone(),(2,1,'citation continuation'))
            with self.assertRaises(ValueError):qtl_archive(c,p,'0'*64)
    def test_clone_and_provider(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td);s=p/'source.sqlite';d=p/'new.sqlite';q=make_qtl(p/'q.tsv');xml=p/'PMC123.xml';sha=document_fixture(xml)
            with closing(sqlite3.connect(s)) as c:
                ensure_meta(c);c.execute('CREATE TABLE '+MARK+' (logical_table TEXT PRIMARY KEY,rows INTEGER,content_hash TEXT)')
                seq='ACGTN'*400000;c.execute('CREATE TABLE gddh13_genome_sequence(chr TEXT PRIMARY KEY,length INTEGER,sequence TEXT,source_version TEXT,assembly_id TEXT)');c.execute('INSERT INTO gddh13_genome_sequence VALUES (?,?,?,?,?)',('Chr1',len(seq),seq,'v','asm'));own(c,'gddh13_genome_sequence',['gddh13_genome_sequence'])
                c.execute('CREATE TABLE genotype_call(dataset TEXT,marker_id INTEGER,sample TEXT,genotype TEXT,dosage INTEGER)');c.executemany('INSERT INTO genotype_call VALUES (?,?,?,?,?)',[('dataset'*30,i//100,'sample'+str(i%100),'AB' if i%2 else None,i%3 if i%2 else None) for i in range(10000)]);own(c,'gdr_publication_genotype_bundle',['genotype_call'])
                parse_catalog(c,q,'','v');own(c,'gdr_qtl_catalog',['gdr_qtl_catalog'],sha256_file(q))
                c.execute('CREATE TABLE literature_fulltext(pmid TEXT,pmcid TEXT PRIMARY KEY,jats_path TEXT,sha256 TEXT,n_bytes INTEGER,fetched_at TEXT,source_version TEXT)');c.execute('INSERT INTO literature_fulltext VALUES (?,?,?,?,?,?,?)',('5','PMC123',str(xml),sha,xml.stat().st_size,'fixture','v'))
                own(c,'literature_fulltext',['literature_fulltext'],record={'basis':'SYNTHETIC_TEST_ONLY','article_decisions':[{'file':xml.name,'sha256':sha,'article_rights_confirmed':True,'third_party_reviewed':True,'basis':'fixture','status':'CC_BY_CANDIDATE_REVIEW_REQUIRED'}]});c.execute("UPDATE rm_resource SET assembly_id='asm',coordinate_system='one_based_closed',taxon='fixture' WHERE resource_id='gddh13_genome_sequence'");c.commit()
            h=sha256_file(s);s.chmod(stat.S_IREAD if os.name=='nt' else 0o444)
            try:
                r,old,new=build(s,h,d,q);self.assertEqual(r['status'],'PASS_P7_LOCAL_STORAGE');self.assertEqual(r['tables']['genotype_call']['status'],'CONVERTED');self.assertEqual(r['tables']['gddh13_genome_sequence']['status'],'CONVERTED');self.assertEqual(old,new);self.assertLess(r['native_bytes'],r['source_bytes']);self.assertEqual(sha256_file(s),h)
                with pinned(d,r['native_sha256']):
                    x=Provider(d).sequence_slice('gddh13_genome_sequence','Chr1',65530,65560);self.assertEqual(x['sequence'],seq[65530:65560]);self.assertEqual(Provider(d).sequence_slice('gddh13_genome_sequence','Chr1',0,2,purpose='model_transfer')['status'],'BLOCKED')
                    x=Provider(d).fulltext_local_search('apple');self.assertEqual(x['status'],'OK');self.assertEqual(x['count_total'],2);self.assertEqual(x['rows'][0]['locator'],'PMC123#p.1');self.assertFalse(x['scientific_claim_approved']);self.assertEqual(Provider(d).fulltext_local_search('apple',purpose='model_transfer')['status'],'BLOCKED')
                    from resource_manager.actions import genome_region
                    region=genome_region(d,'Chr1',65531,65560);self.assertEqual(region['status'],'OK',region);self.assertEqual(region['sequence'],seq[65530:65560])
                    from engine.action_registry import execute_local_evidence
                    ev=execute_local_evidence('search_registered_fulltext',d,{'query':'apple'});self.assertEqual(len(ev['relations']),2);self.assertEqual(ev['judgment'],'UNKNOWN');self.assertFalse(ev['relations'][0]['scientific_claim_approved']);self.assertEqual(Provider(d).qtl_source_events()['count_total'],1)
                    from scripts.rc29_local_probes import connection
                    with closing(connection(d,new)) as c:self.assertEqual(c.execute('SELECT count(*) FROM genotype_call WHERE marker_id=1').fetchone()[0],100)
                from scripts.rc29_patch7 import probe
                report=probe(s,h,d,r['native_sha256'],old,new,None,None);self.assertEqual(report['feature_coverage']['feature_count'],151);self.assertEqual(len(report['route_source_coverage']),19);self.assertEqual(report['full_route_execution'],'NOT_TESTED');self.assertEqual(report['fulltext_local_probe']['retrieval_relations'],2);self.assertEqual(report['local_graph_probe']['routes'],19)
                with pinned(d,r['native_sha256']):
                    xml.write_bytes(xml.read_bytes()+b' ');self.assertEqual(Provider(d).fulltext_local_search('apple')['status'],'PARTIAL_OR_BLOCKED')
                with pinned(d,'0'*64):self.assertEqual(Provider(d).fulltext_local_search('apple')['status'],'BLOCKED')
            finally:
                s.chmod(stat.S_IREAD|stat.S_IWRITE)
                if d.exists():d.chmod(stat.S_IREAD|stat.S_IWRITE)
if __name__=='__main__':unittest.main()
