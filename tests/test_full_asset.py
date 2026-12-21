"""Full Asset software tests; actual RC4 public input used for one positive build.
No synthetic assets are accepted as historical science or packaged as production data.
"""
import datetime,json,os,shutil,tempfile,unittest,zipfile
from pathlib import Path
from unittest.mock import patch
from scripts import full_asset as fa,data_complete_zenodo as ph

class FA(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.p=Path(self.t.name)
    def j(self,name,x):
        p=self.p/name;p.write_text(json.dumps(x),encoding='utf-8');return p
    def test_catalog_alias_and_historical_count(self):
        c=fa.catalog();self.assertEqual(c['gddh13_annotation'][0].name,'gddh13_genome.json');self.assertEqual(c['cropontology_co370'][0].name,'cropontology_trait_term.json');self.assertEqual(len(c),29)
    def test_named_wrong_data_never_ready(self):
        (self.p/'GDDH13_v1.1_gene_models_20170612.gff3.gz').write_bytes(b'TEST_ONLY')
        r=fa.inventory([self.p]);x=next(x for x in r['resources'] if x['resource_id']=='gddh13_annotation');self.assertFalse(x['matches']);self.assertEqual(x['name_matches_rejected'],1);self.assertEqual(x['redistribute'],'NOT_AUTHORIZED_BY_INVENTORY')
    def test_source_and_permission_not_interchangeable(self):
        rp,r=fa.catalog()['gddh13_annotation'];p=self.p/'raw';p.write_bytes(b'TEST_ONLY')
        with self.assertRaisesRegex(ValueError,'SOURCE_PIN_MISMATCH'):fa.verify_source(r,p)
        l=self.j('license.json',{'resource_id':'gddh13_annotation','accepted_by':'TEST_ONLY','accepted_at':'test','basis':'TEST_ONLY','local_research':True})
        with self.assertRaisesRegex(ValueError,'TEST_LICENSE_FORBIDDEN'):fa.validate_license(r,l,fa.sha(l))
    def test_inventory_no_auto_approval(self):
        inv=self.j('inventory.json',fa.inventory([self.p]));d=self.p/'licenses';d.mkdir()
        with self.assertRaisesRegex(ValueError,'EXACT_SOURCE_REQUIRED'):fa.make_plan(inv,d,['gddh13_annotation'])
    def test_request_strict(self):
        self.assertTrue(fa.valid_request({'op':'region','chr':'1','start':10,'end':11}));self.assertTrue(fa.valid_request({'op':'literature','query':'sugar','pmcid':'PMC1'}))
        for b in ({'op':'status','path':'private'},{'op':'qtl','id':'a','purpose':'model_transfer'},{'op':'region','chr':'1','start':0,'end':5},{'op':'literature','query':'a','pmcid':'../a'},{'op':'unknown'}):self.assertFalse(fa.valid_request(b))
    def test_graph_exact_hash_without_permission(self):
        b=b'TEST ONLY';z=self.p/'g.zip'
        import hashlib
        with zipfile.ZipFile(z,'w') as f:f.writestr('sub/graph.json',b)
        with patch.dict(fa.pl.PINS,{'tree':('graph.json',len(b),hashlib.sha256(b).hexdigest())},clear=True):
            r=fa.graph_probe(z);self.assertEqual(r['status'],'EXACT_GRAPH_BYTES_ONLY');self.assertFalse(r['display_authorized']);self.assertFalse(r['redistribution_authorized'])
    def test_no_worker_grant(self):
        with patch.dict(os.environ,{},clear=True),self.assertRaisesRegex(ValueError,'HISTORICAL_DISPLAY_NOT_CONFIGURED'):fa.worker({'op':'status'})
    def test_invalid_kit_pin(self):
        self.j('kit.json',{});
        with self.assertRaisesRegex(ValueError,'KIT_PIN_MISMATCH'):fa.install_kit(self.p,self.p.parent/'not-created','0'*64)
    def test_real_public_source_roundtrip_kit(self):
        # Test orchestration using original RC4 publisher bytes and real documented local terms.
        # Production historical catalog is NOT altered; this is not a historical dataset acceptance.
        src=self.p/'source';src.mkdir()
        for n in ph.M['files']:shutil.copy2(ph.ROOT/'default_data'/n,src/n)
        ph.verify_source(src);r=ph.recipe();rp=self.j('recipe.json',r);lic=self.j('terms.json',ph.terms());rid=r['resource_id'];plan=self.j('plan.json',{'schema':'ontbreed.full-asset.plan/1','graph':None,'resources':[{'resource_id':rid,'source':str(src),'license_record':str(lic),'license_sha256':fa.sha(lic),'recipe_sha256':fa.sha(rp)}]})
        with patch.object(fa,'catalog',return_value={rid:(rp,r)}):
            kit=self.p/'kit';k=fa.make_local_kit(plan,kit);self.assertEqual(k['public_release'],'BLOCKED');ws=self.p/'ws';b=fa.install_kit(kit,ws,k['kit_manifest_sha256']);self.assertEqual(b['resources'][rid]['tables']['dc_zenodo_pheno']['rows'],33150);self.assertEqual(b['feature_count'],151);self.assertFalse(b['full_replica'])
            g=self.j('display.json',{'schema':'ontbreed.full-asset.display/1','workspace':str(ws),'receipt_sha256':fa.sha(ws/'receipt.json'),'approved_by':'software-test exercise only','approval_ref':'RC4 public source local terms test scope','source_terms_ref':ph.M['rights_evidence'],'expires_at':'2099-01-01T00:00:00Z','allowed_operations':['qtl'],'destination':'AUTHENTICATED_LOCAL_OPERATOR_UI_ONLY','external_model_transfer':'DENY','redistribute':'DENY','service_provision':'DENY'})
            # A test-only temporary local grant, never a release or historic asset authorization.
            with patch.dict(os.environ,{'ONTBREED_FA_DISPLAY_CONFIG':str(g),'ONTBREED_FA_DISPLAY_SHA256':fa.sha(g)}):
                self.assertEqual(fa.worker({'op':'status'})['result']['resources'][rid]['tables']['dc_zenodo_weather']['rows'],214410)
                with self.assertRaisesRegex(ValueError,'OPERATION_NOT_AUTHORIZED'):fa.worker({'op':'sequence','id':'X','kind':'cds'})
                self.assertEqual(fa.worker({'op':'qtl','id':'absent'})['result']['status'],'BLOCKED')
            rec=fa.load(ws/'receipt.json');lp=ws/rec['resources'][0]['license'];lp.write_bytes(lp.read_bytes()+b' ')
            with self.assertRaisesRegex(ValueError,'LICENSE_PIN_MISMATCH'):fa.verify(ws,full=False)
if __name__=='__main__':unittest.main()
