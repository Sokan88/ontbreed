import importlib.util
import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = importlib.util.spec_from_file_location('edges', os.path.join(ROOT, 'etl', 'load_literature_edges.py'))
edges = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(edges)

JSONL = os.path.join(ROOT, 'data', 'literature_edges_v2.jsonl')
SHA = 'c62bd8b6129db5063ecede8e203c2f0f369a5d85575fdffe86f762c0ef2bea38'


class LiteratureEdgesTest(unittest.TestCase):
    def test_frozen_file_identity(self):
        self.assertTrue(os.path.isfile(JSONL), 'frozen edges jsonl missing')
        self.assertEqual(edges.sha256_file(JSONL), SHA)

    def test_load_creates_expected_table(self):
        with tempfile.TemporaryDirectory() as d:
            db = os.path.join(d, 'x.sqlite')
            info = edges.load(db, JSONL, SHA)
            self.assertEqual(info['rows'], 1734)
            self.assertEqual(info['pmids'], 491)
            con = sqlite3.connect(db)
            cols = [r[1] for r in con.execute('PRAGMA table_info(literature_edge)')]
            self.assertEqual(cols, list(edges.FIELDS))
            n = con.execute('SELECT COUNT(*) FROM literature_edge').fetchone()[0]
            self.assertEqual(n, 1734)
            self.assertEqual(con.execute('SELECT COUNT(DISTINCT pmid) FROM literature_edge').fetchone()[0], 491)
            con.close()

    def test_hash_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                edges.load(os.path.join(d, 'x.sqlite'), JSONL, '0' * 64)


if __name__ == '__main__':
    unittest.main()
