"""Actual bundled publisher bytes for source tests; decoding unit tests are not science acceptance."""
import unittest,tempfile,shutil,json
from pathlib import Path
from resource_manager.parsers_refpop_plink import decode_block,STRIDE,inspect_bed,iter_rows,TABLES,SAMPLE,MARKER
from scripts import data_complete_genotype as g
from engine import refpop_research as e
from engine.action_registry import ACTIONS
class Refpop(unittest.TestCase):
    def test_real_byte_pins_and_all_calls(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for n in g.M['files']:shutil.copyfile(g.ROOT/'default_genotype'/n,p/n)
            g.verify_source(p);self.assertEqual(inspect_bed(p/'SNPs_final_2022.bed'),g.M['call_counts'])
            self.assertEqual(sum(g.M['call_counts'].values()),534*303239)
            with (p/'SNPs_final_2022.bed').open('r+b') as f:f.seek(5);a=f.read(1);f.seek(5);f.write(bytes([a[0]^1]))
            with self.assertRaisesRegex(ValueError,'PLINK_SOURCE_PIN_MISMATCH'):g.verify_source(p)
    def test_actual_index_cardinality(self):
        for t,n in TABLES.items():self.assertEqual(sum(1 for _ in iter_rows(g.ROOT/'default_genotype',t)),n)
    def test_two_bit_reference(self):
        # PLINK 1.9 format example logic: lower bits first; 01 is missing, not heterozygote.
        block=bytes([0xe4])+bytes(STRIDE-1);self.assertEqual([decode_block(block,i) for i in range(4)],[0,1,2,3]);self.assertRaises(ValueError,decode_block,block,534)
    def test_source_mapping_not_biological_identity(self):
        self.assertEqual([x['concept_id'] for x in e.trait_concepts()],['trait:fruit-ssc','trait:fruit-ta']);self.assertTrue(all(not x['identity_or_comparability_asserted'] for x in e.trait_concepts()))
        c=json.loads((g.ROOT/'registry/refpop_research_contract.json').read_text());self.assertTrue(all(a in ACTIONS for op in c['operations'] for a in op['related_existing_actions']));self.assertFalse(c['historical_fact_graph_modified'])
    def test_missing_real_data_and_malformed_request(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaisesRegex(ValueError,'DEFAULT_DATA_NOT_INSTALLED'):g.status(d)
            with self.assertRaisesRegex(ValueError,'INVALID_REQUEST'):g.run({'op':'marker','path':'any'},d)
            with self.assertRaisesRegex(ValueError,'INVALID_REQUEST'):g.run({'op':'material','source_label':'a','marker_id':None,'db':'any'},d)
    def test_missing_label_is_not_missing_genotype(self):
        m={'marker_index':0,'a1':'A','a2':'G'};a=e.genotype_evidence({'genotype_source_id':'absent'},m,bytes(STRIDE),{});self.assertIsNone(a['call']);self.assertEqual(a['status'],'NO_FAM_LABEL_MATCH')
        a=e.genotype_evidence({'genotype_source_id':'found'},m,bytes([1])+bytes(STRIDE-1),{'found':0});self.assertEqual(a['status'],'IMPUTED_MISSING_CALL');self.assertEqual(a['call'],'MISSING')
if __name__=='__main__':unittest.main()
