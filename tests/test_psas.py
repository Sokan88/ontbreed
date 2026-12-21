"""PSAS regression. Temporary policy fixtures never count as historical rights.
Real REFPOP data exercises the existing parser/registry through a test catalog.
"""
import argparse, json, os, shutil, subprocess, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest.mock import patch
from scripts import psas as s, full_asset as fa, data_complete_zenodo as ph

class PSAS(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.p=Path(self.tmp.name);self.root=s.init(self.p/'store')
    def j(self,n,d):
        p=self.p/n;p.write_text(json.dumps(d),encoding='utf-8');return p
    def test_init_idempotent_and_external(self):
        self.assertEqual(s.init(self.root),self.root);self.assertEqual(s.status(self.root)['history']['status'],'NOT_SELECTED')
        with self.assertRaisesRegex(ValueError,'PRIVATE_PATH_MUST_BE_OUTSIDE_REPO'):s.init(s.ROOT/'assets')
    def test_pointer_and_writer(self):
        with s.lock(self.root):
            with self.assertRaisesRegex(ValueError,'STORE_BUSY'):s.deactivate(self.root,'history')
        self.assertEqual(s.deactivate(self.root,'history')['status'],'ACTIVE_SNAPSHOT_CLEARED')
        with self.assertRaisesRegex(ValueError,'INVALID_SNAPSHOT_ID'):s.activate(self.root,'history','../bad')
        self.assertIsNone(s.pointer(self.root)['history'])
    def test_project_preserves_user_files(self):
        s.project(self.root,'peach');f=self.root/'projects'/'peach'/'raw'/'user.txt';f.write_text('test-only')
        with self.assertRaisesRegex(ValueError,'PROJECT_EXISTS'):s.project(self.root,'peach')
        self.assertEqual(f.read_text(),'test-only')
        with self.assertRaisesRegex(ValueError,'INVALID_PROJECT_NAME'):s.project(self.root,'../other')
    def test_missing_graph_permission(self):
        p=self.j('bad.json',{});
        with self.assertRaisesRegex(ValueError,'GRAPH_DISPLAY_REVIEW_REQUIRED'):s.import_graph(self.root,[self.p],p)
        self.assertIsNone(s.pointer(self.root)['graph'])
    def test_graph_snapshot_selection_tamper_and_rollback(self):
        import hashlib
        raw=b'TEST ONLY graph mechanics';z=self.p/'fixture.zip'
        with zipfile.ZipFile(z,'w') as f:f.writestr('graph.json',raw)
        h=hashlib.sha256(raw).hexdigest()
        with patch.dict(s.pl.PINS,{'tree':('graph.json',len(raw),h)},clear=True):
            def policy(n):return self.j(n+'.json',{'schema':'ontbreed.p7r.local-display/1','approved_by':'test fixture','approval_ref':n,'local_display_only':True,'external_model_transfer':False,'redistribution':False,'assets':{'tree':{'local_display':True,'sha256':h,'basis':'test fixture'}}})
            x=s.import_graph(self.root,[z],policy('one'));y=s.import_graph(self.root,[z],policy('two'));self.assertNotEqual(x['id'],y['id']);self.assertIsNone(s.pointer(self.root)['graph'])
            s.activate(self.root,'graph',x['id']);self.assertEqual(s.selected(self.root,'graph')[0].name,x['id']);s.activate(self.root,'graph',y['id']);s.activate(self.root,'graph',x['id'])
            self.assertEqual(s.import_graph(self.root,[z],policy('one'))['status'],'VERIFIED_GRAPH_REUSED')
            (self.root/'graphs'/x['id']/'graph.json').write_bytes(b'tamper');self.assertEqual(s.status(self.root)['graph']['status'],'BLOCKED_RECHECK_REQUIRED')
            with self.assertRaisesRegex(ValueError,'GRAPH_NOT_READY'):s.activate(self.root,'graph',x['id'])
            s.activate(self.root,'graph',y['id']);self.assertEqual(s.selected(self.root,'graph')[0].name,y['id'])
    def test_prepare_and_actual_child_launch_no_private_db(self):
        a=argparse.Namespace(profile='p6',host_db=None,grant=None,display=None,session=None,full_asset_display=None)
        self.assertEqual(s.prepare(self.root,a)['status'],'PERSISTENT_PROFILE_PREPARED')
        out=self.p/'child.json';code="import os,json,sys;open(sys.argv[1],'w').write(json.dumps({k:os.environ.get(k) for k in ['ONTBREED_PSAS_ROOT','ONTBREED_DB','ONTBREED_DATA_DB','ONTBREED_PYTHON','ONTBREED_B5B_LOCAL_CONFIG']}))"
        with patch.dict(os.environ,{'ONTBREED_B5B_LOCAL_CONFIG':'MUST_NOT_INHERIT'}):
            self.assertEqual(s.launch(self.root,argparse.Namespace(profile='p6',command=['--',sys.executable,'-c',code,str(out)])),0)
        d=s.load(out);self.assertEqual(Path(d['ONTBREED_PSAS_ROOT']),self.root);self.assertEqual(d['ONTBREED_DB'],d['ONTBREED_DATA_DB']);self.assertIsNone(d['ONTBREED_B5B_LOCAL_CONFIG'])
        b=self.root/'profiles'/'p6.json';data=s.load(b);data['selection']['graph']={'id':'1'*64,'receipt_sha256':'2'*64};s.atomic(b,data)
        with self.assertRaisesRegex(ValueError,'PROFILE_SELECTION_CHANGED'):s.launch(self.root,argparse.Namespace(profile='p6',command=[]))
    def test_legacy_unsealed_never_adopted(self):
        import sqlite3
        p=self.p/'old.sqlite';c=sqlite3.connect(p);c.execute('CREATE TABLE example(x)');c.commit();c.close();before=s.sha(p)
        with self.assertRaisesRegex(ValueError,'no local seal'):s.verify_legacy(p)
        self.assertEqual(s.sha(p),before);self.assertFalse(Path(str(p)+'.rc29_local_only.json').exists())
        r=s.discover(self.root,[self.p]);self.assertGreaterEqual(r['database_candidates'],1);self.assertEqual(s.load(r['report'])['database_candidates'][0]['status'],'CANDIDATE_NOT_VERIFIED')
    def test_actual_public_resource_history_reuse_migration_and_tamper(self):
        src=self.p/'source';src.mkdir()
        for n in ph.M['files']:shutil.copy2(ph.ROOT/'default_data'/n,src/n)
        r=ph.recipe();rp=self.j('recipe.json',r);lp=self.j('terms.json',ph.terms());rid=r['resource_id'];plan=self.j('plan.json',{'schema':'ontbreed.full-asset.plan/1','graph':None,'resources':[{'resource_id':rid,'source':str(src),'license_record':str(lp),'license_sha256':s.sha(lp),'recipe_sha256':s.sha(rp)}]})
        with patch.object(fa,'catalog',return_value={rid:(rp,r)}):
            x=s.build_history(self.root,plan);self.assertFalse(x['activated']);i=x['id'];ws=self.root/'workspaces'/i;before=s.sha(ws/'historical.sqlite');mtime=(ws/'historical.sqlite').stat().st_mtime_ns
            self.assertEqual(s.build_history(self.root,plan)['status'],'VERIFIED_HISTORY_REUSED');self.assertEqual(s.sha(ws/'historical.sqlite'),before);self.assertEqual((ws/'historical.sqlite').stat().st_mtime_ns,mtime)
            s.activate(self.root,'history',i);self.assertEqual(s.status(self.root)['history']['resources'],[rid]);s.deactivate(self.root,'history');self.assertTrue(ws.exists());s.activate(self.root,'history',i)
            # Recover from existing persisted workspace even if original source directory disappears.
            shutil.rmtree(src);self.assertEqual(s.migrate(self.root,ws)['id'],i)
            rec=s.load(ws/'receipt.json');(ws/rec['resources'][0]['license']).write_text('{}')
            self.assertEqual(s.status(self.root)['history']['status'],'BLOCKED_RECHECK_REQUIRED')
            with self.assertRaises(ValueError):s.activate(self.root,'history',i)

if __name__=='__main__':unittest.main()
