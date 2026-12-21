import json,sqlite3,tempfile,unittest
from pathlib import Path
from resource_manager.manager import install,sha256_path
from resource_manager.parsers_recovery import LIT_TABLES,DIRS
from engine.provider import Provider

class Recovery(unittest.TestCase):
    def test_install_and_query_synthetic(self):
        # Synthetic fixture only, no real resource permission inferred.
        with tempfile.TemporaryDirectory() as d:
            p=Path(d); root=p/'inputs'; legacy=root/'2A_literature_snapshot';legacy.mkdir(parents=True)
            db=legacy/'legacy_literature.sqlite'
            c=sqlite3.connect(db)
            c.execute('CREATE TABLE literature_source(pmid,title,abstract,journal,pub_year,doi,source,is_open_access,fetched_at)')
            c.execute('CREATE TABLE literature_edge(gene_id,trait_term,pmid,sentence,method,score,source_version)')
            c.execute('INSERT INTO literature_source VALUES (?,?,?,?,?,?,?,?,?)',('1','MdMYB1 and anthocyanin',None,None,None,None,'MED',None,None))
            c.execute('INSERT INTO literature_edge VALUES (?,?,?,?,?,?,?)',('MdMYB1','anthocyanin','1','MdMYB1 and anthocyanin','abstract_cooccurrence',0,'fixture'))
            c.commit();c.close()
            base=root/'2C_literature_cache/literature'
            for name in DIRS:
                folder=base/name;folder.mkdir(parents=True)
                rec={'source':'MED','id':'1','pmid':'1','title':'MdMYB1 and anthocyanin'}
                query='TITLE_ABS:"MdMYB1" AND "anthocyanin"' if name=='europepmc_cache' else 'TITLE_ABS:"anthocyanin"'
                (folder/'x.json').write_text(json.dumps({'request':{'queryString':query},'resultList':{'result':[rec]}}))
            recipe={'resource_id':'rc29_literature_recovery','version':'fixture_v1','parser':'literature_recovery_bundle','source':{'expected_sha256':sha256_path(root)},'tables':LIT_TABLES,'license':{'mode':'user_attestation'}}
            r=p/'recipe.json';r.write_text(json.dumps(recipe));dest=p/'test.sqlite'
            self.assertEqual(install(r,root,dest,None)['status'],'BLOCKED');self.assertFalse(dest.exists())
            lic=p/'fixture_permission.json';lic.write_text(json.dumps({'resource_id':recipe['resource_id'],'accepted_by':'SYNTHETIC_TEST_FIXTURE','accepted_at':'2026-12-14','basis':'generated synthetic fixture only','local_research':True,'redistribute':'DENY'}))
            result=install(r,root,dest,lic);self.assertEqual(result['status'],'OK',result)
            provider=Provider(dest)
            q=provider.recovery_query('rebuilt_literature','MdMYB1');self.assertEqual(q['count_total'],1);self.assertFalse(q['scientific_claim_approved'])
            dual=provider.native_query('literature_dual','MdMYB1');self.assertEqual(dual['legacy']['count_total'],1);self.assertEqual(dual['rebuilt']['count_total'],1);self.assertFalse(dual['scientific_claim_approved'])
            self.assertEqual(provider.recovery_query('literature_identity','1')['status'],'BLOCKED')
            self.assertEqual(provider.recovery_query('literature_identity','1',source='MED')['count_total'],1)
            self.assertEqual(provider.recovery_query('legacy_literature','MdMYB1',purpose='model_transfer')['status'],'BLOCKED')
            c=sqlite3.connect(dest);c.execute('UPDATE literature_edge_rebuilt SET evidence_text="changed"');c.commit();c.close()
            self.assertEqual(provider.recovery_query('rebuilt_literature','MdMYB1')['status'],'BLOCKED')

if __name__=='__main__':unittest.main()
