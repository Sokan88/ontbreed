import os
import importlib.util
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location('link_plugin', os.path.join(ROOT, 'scripts', 'link_plugin.py'))
lp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lp)
INSERT = lp.INSERT
merge = lp.merge_patch


def _ids(t):
    return t.count('id: ontbreed-v2')


def _apply_once(text):
    return text if 'id: ontbreed-v2' in text else merge(text, INSERT)


class MergePatchTests(unittest.TestCase):
    def test_empty_string(self):
        out = merge('', INSERT)
        self.assertEqual(_ids(out), 1)
        self.assertNotEqual(out.strip(), '[]')

    def test_empty_array_with_newline(self):
        out = merge('[]\n', INSERT)
        self.assertEqual(_ids(out), 1)
        self.assertFalse(any(l.strip() == '[]' for l in out.splitlines()))

    def test_empty_array_no_newline(self):
        out = merge('[]', INSERT)
        self.assertEqual(_ids(out), 1)

    def test_template_comments_and_empty_array(self):
        t = '# a\n# b\n# c\n[]\n'
        out = merge(t, INSERT)
        self.assertIn('# a', out)
        self.assertIn('# b', out)
        self.assertEqual(_ids(out), 1)
        self.assertFalse(any(l.strip() == '[]' for l in out.splitlines()))

    def test_existing_sequence_appends(self):
        t = '- existing:\n    - id: other\n'
        out = merge(t, INSERT)
        self.assertIn('id: other', out)
        self.assertEqual(_ids(out), 1)
        self.assertIn('- insert:', out)

    def test_whitespace_only(self):
        out = merge('   \n\t\n', INSERT)
        self.assertEqual(_ids(out), 1)

    def test_repeated_registration_single_id(self):
        t = '[]\n'
        t = _apply_once(t)
        t = _apply_once(t)
        self.assertEqual(_ids(t), 1)

    def test_yaml_valid_if_available(self):
        try:
            import yaml
        except Exception:
            self.skipTest('PyYAML not installed')
        for t in ('[]\n', '# a\n# b\n[]\n', '- existing:\n    - id: other\n', ''):
            data = yaml.safe_load(merge(t, INSERT))
            self.assertIsInstance(data, list)
            self.assertTrue(any(isinstance(x, dict) and 'insert' in x for x in data))


if __name__ == '__main__':
    unittest.main(verbosity=2)
