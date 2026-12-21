"""Real pinned-source identity and fail-closed negative tests; no synthetic rows accepted."""
import tempfile,unittest,shutil
from pathlib import Path
from scripts import data_complete_zenodo as z
class Source(unittest.TestCase):
 def test_exact_bundle(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)
   for n in z.M['files']:shutil.copyfile(z.ROOT/'default_data'/n,p/n)
   z.verify_source(p)
   with (p/'Soil_raw.xlsx').open('ab') as f:f.write(b'bad')
   with self.assertRaisesRegex(ValueError,'SOURCE_PIN_MISMATCH'):z.verify_source(p)
 def test_missing_data(self):
  with tempfile.TemporaryDirectory() as d:
   with self.assertRaisesRegex(ValueError,'DEFAULT_DATA_NOT_INSTALLED'):z.status(d)
 def test_invalid_request(self):
  with self.assertRaisesRegex(ValueError,'INVALID_REQUEST'):z.run({'op':'screen','path':'arbitrary'})
 def test_scope_unsupported(self):
  with self.assertRaisesRegex(ValueError,'INVALID_RESEARCH_SCOPE'):z.screen(Path('unused'),{'year':2021,'country':'CHE','management':'M1','direction':'at_least','threshold':14,'min_trees':1})
if __name__=='__main__':unittest.main()
