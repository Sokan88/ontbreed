import unittest,sqlite3,json,zlib,tempfile
from pathlib import Path
from collections import Counter
from engine.p7b5_tasks import screen,stratum,strata,match_labels,observed_labels,receipt,workbook_roster,source_labels,DATASETS,diagnostic_screens
L={'vanderzande':'V','crump':'C','peach':'P'}
def row(a,v,source='P',species='Prunus persica',trait='firmness',unit='N',year=2020,site='A',rep=None):
    return (a,species,trait,v,unit,year,site,rep,'observed',source)
class Tasks(unittest.TestCase):
    def setUp(self):
        self.rows=[row('A',2),row('B',3),row('C',5)];self.scope=stratum(self.rows[0])
    def run_screen(self,rows=None,threshold=3,direction='at_most'):
        return screen(self.rows if rows is None else rows,self.scope,direction,threshold,L)
    def test_actual_results(self):
        r=self.run_screen();self.assertEqual([(x['accession'],x['source_value']) for x in r['candidates']],[('A',2),('B',3)]);self.assertEqual(r['excluded'][0]['reason'],'VALUE_OUTSIDE_THRESHOLD')
    def test_data_intervention(self):
        r=self.run_screen([row('A',9),row('B',3),row('C',5)]);self.assertEqual([x['accession'] for x in r['candidates']],['B'])
    def test_evidence_removal(self):
        self.assertEqual(len(self.run_screen(self.rows[1:])['candidates']),1)
    def test_threshold_direction(self):
        self.assertEqual([x['accession'] for x in self.run_screen(direction='at_least')['candidates']],['C','B']);self.assertEqual(len(self.run_screen(threshold=1)['candidates']),0)
    def test_duplicate_conflict(self):
        r=self.run_screen(self.rows+[row('A',1)]);self.assertEqual([x['accession'] for x in r['candidates']],['B']);self.assertIn('MULTIPLE_PROJECTIONS_NOT_COLLAPSED',[x['reason'] for x in r['excluded']])
    def test_duplicate_same_value(self):
        self.assertEqual(len(self.run_screen(self.rows+[self.rows[0]])['candidates']),1)
    def test_scope_no_merge(self):
        more=[row('A',0,unit='kg'),row('A',0,year=2021),row('A',0,site='B'),row('A',0,rep='2'),row('A',0,trait='pH'),row('A',0,species='Malus domestica'),row('A',0,source='REFPOP')];self.assertEqual(self.run_screen(self.rows+more),self.run_screen())
    def test_estimates_excluded(self):
        self.assertFalse(strata([row('X',1,source='REFPOP',species='Malus domestica'),row('Y',1,source='NIAB',species='Malus domestica')],L))
    def test_invalid_threshold(self):
        with self.assertRaises(ValueError):self.run_screen(threshold=float('nan'))
    def test_receipt_no_labels_values(self):
        r=receipt(self.run_screen());self.assertEqual(r['candidate_count'],2);self.assertFalse({'scope','candidates','threshold','excluded'}&set(r))
    def test_join(self):
        ds='peach_fq_daSilvaLinge2021';m=match_labels(self.rows+[row('alien',2,source='V',species='Malus domestica')],ds,DATASETS[ds][1:],Counter({'A':1,'B':2,'C':1}),{'A','B'},L);self.assertEqual(m['matches'],{'A':'EXACT_SOURCE_LABEL_CANDIDATE','B':'AMBIGUOUS_WORKBOOK_LABEL','C':'NO_P7_RECORDED_CALL_LABEL'});self.assertFalse(m['identity_asserted'])
    def test_roster_mismatch_blocks_candidate(self):
        ds='peach_fq_daSilvaLinge2021';m=match_labels(self.rows,ds,DATASETS[ds][1:],Counter({'A':1}),{'A','outside'},L);self.assertEqual(m['matches']['A'],'WORKBOOK_P7_ROSTER_MISMATCH_REVIEW_REQUIRED')
    def test_join_wrong_metadata(self):
        with self.assertRaises(ValueError):match_labels(self.rows,'peach_fq_daSilvaLinge2021',('Malus domestica','x','y'),Counter(),set(),L)
    def test_p7_decoder(self):
        c=sqlite3.connect(':memory:');c.execute('CREATE TABLE p7_genotype_block(dataset,n_calls,payload)');c.executemany('INSERT INTO p7_genotype_block VALUES(?,?,?)',[('D',2,zlib.compress(json.dumps([['A','AB',1],['B','AA',0]]).encode())),('other',1,zlib.compress(json.dumps([['C','AA',0]]).encode()))]);self.assertEqual(observed_labels(c,'D'),({'A','B'},2));c.close()
    def test_roster_real_xlsx(self):
        import openpyxl
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.xlsx';w=openpyxl.Workbook();s=w.active;s.title='Genotype_B';s.append(['*stock_name','SNP_1']);s.append(['A','AA']);s.append(['B','BB']);s.append(['A','AB']);w.save(p);w.close();self.assertEqual(workbook_roster(p,'peach_fq_daSilvaLinge2021'),Counter({'A':2,'B':1}))
    def test_diagnostic_is_data_dependent_and_redacted(self):
        r=diagnostic_screens(self.rows,L);v=next(x for x in r if x['source']=='P');self.assertTrue(v['data_removal_in_memory_changes_result']);self.assertEqual(v['candidate_count_after_removal'],v['candidate_count']-1);self.assertFalse({'candidates','threshold','scope'}&set(v))
    def test_real_parser_labels_distinct(self):
        self.assertEqual(len(set(source_labels().values())),3)
