import gzip,json,sqlite3,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from resource_manager.parsers_ppi import _direct_bridge, parse_ppi_combined, validate_ppi_combined, DIRECT_FILES
from resource_manager.parsers_literature import parse_literature_sources,validate_literature_sources,CACHE_DIRS
class Integration(unittest.TestCase):
    def test_ppi(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            def gz(n,s):
                with gzip.open(p/n,'wt') as f:f.write(s)
            gz('GDDH13_v1.1_gene_models_20170612.gff3.gz',''.join(f'Chr01\tx\tgene\t1\t10\t.\t+\t.\tID=gene:{x}\n' for x in 'ABCD'))
            gz(DIRECT_FILES[3],'>A\nAAA\n>B\nBBB\n>C\nCCC\n>D\nCCC\n')
            gz(DIRECT_FILES[1],'>3750.x\nAAA\n>3750.y\nBBB\n>3750.z\nCCC\n')
            gz(DIRECT_FILES[0],'protein1 protein2 combined_score\n3750.x 3750.y 285\n3750.y 3750.x 285\n3750.x 3750.z 900\n')
            gz(DIRECT_FILES[2],'unused\n')
            mapping,stats=_direct_bridge(p);self.assertEqual(mapping,{'3750.x':'A','3750.y':'B'})
            c=sqlite3.connect(':memory:')
            def transfer(con,source,prefix,version):
                con.execute(f'CREATE TABLE {prefix}protein_interaction(gene_a TEXT,gene_b TEXT,experimental REAL,database_annot REAL,textmining REAL,coexpression REAL,neighborhood REAL,fusion REAL,combined_score REAL,source_version TEXT,UNIQUE(gene_a,gene_b))')
                con.execute(f'INSERT INTO {prefix}protein_interaction VALUES (?,?,?,?,?,?,?,?,?,?)',('A','B',700,None,None,None,None,None,800,'transferred fixture'))
                return {'counts':{'protein_interaction':1}}
            with patch('resource_manager.parsers_ppi.parse_ppi_bundle',transfer):parse_ppi_combined(c,p,'s_','test')
            self.assertEqual(c.execute('SELECT combined_score FROM s_protein_interaction').fetchone()[0],285)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM s_protein_association_evidence').fetchone()[0],2)
            self.assertEqual(c.execute("SELECT experimental FROM s_protein_association_evidence WHERE source_version='transferred fixture'").fetchone()[0],700)
            self.assertEqual(validate_ppi_combined(c,'s_',{})['status'],'OK')
    def test_literature(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for n in CACHE_DIRS:(p/n).mkdir()
            def put(folder,rec): (p/folder/'a.json').write_text(json.dumps({'resultList':{'result':[rec]}}))
            put(CACHE_DIRS[0],{'source':'MED','id':'1','pmid':'1','title':'a'})
            put(CACHE_DIRS[1],{'source':'PPR','id':'PPR1','title':'b'})
            put(CACHE_DIRS[2],{'source':'MED','id':'1','pmid':'1','abstractText':'c'})
            c=sqlite3.connect(':memory:');r=parse_literature_sources(c,p,'s_','test');self.assertEqual(r['counts']['literature_source'],2)
            self.assertEqual(validate_literature_sources(c,'s_',{})['status'],'OK')
            self.assertEqual(c.execute("SELECT abstract FROM s_literature_source WHERE pmid='1'").fetchone()[0],'c')
            put(CACHE_DIRS[2],{'source':'AGR','id':'1'})
            with self.assertRaises(ValueError):parse_literature_sources(sqlite3.connect(':memory:'),p,'s_','test')
if __name__=='__main__':unittest.main()
