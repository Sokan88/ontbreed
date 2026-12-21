import importlib.util,sqlite3,tempfile,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('audit',Path(__file__).resolve().parents[1]/'scripts/rc29_recovery_audit.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Test(unittest.TestCase):
 def test_first(self):self.assertEqual(m.first_sequence_map([('a','AA'),('b','AA')]),{'AA':'a'})
 def test_readonly(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'missing.db'
   with self.assertRaises(FileNotFoundError):m.ro(p)
   self.assertFalse(p.exists())
   with __import__('contextlib').closing(sqlite3.connect(p)) as c:
    c.execute('create table t(x)');c.commit()
   c=m.ro(p)
   with self.assertRaises(sqlite3.OperationalError):c.execute('insert into t values(1)')
   c.close()
 def test_marker(self):
  c=sqlite3.connect(':memory:');c.executescript("create table marker_bridge_record(dataset,status,legacy_resolved); insert into marker_bridge_record values('d','UNRESOLVED',0); create table marker_bridge_evidence(source_sha256,source_file,source_line,source_attributes); insert into marker_bridge_evidence values('h','f',1,'a'),('h','f',1,'a'),('h','f',1,'b');")
  r=m.marker_audit(c);self.assertEqual(r['exact_duplicate_rows'],1);self.assertEqual(r['source_locator_attribute_conflicts'],1);c.close()
if __name__=='__main__':unittest.main()
