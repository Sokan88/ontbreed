"""Synthetic fixtures only. No actual P7/third-party resource data or approvals."""
import csv,gzip,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from engine.p7b4c2_live import execute_under_seal,inspect_node,summary,execute_selected
from engine.p7b4c2_sources import (RESOURCES,expression_lookup,phenotype_lookup,pedigree_lookup,
                                  source_gate,run_source,phenotype_rows,observation_kind,phenotype_projection_audit)
from engine.p7b3_linkage import digest
from resource_manager import parsers_phenotype as ph, manager
from scripts.rc29_patch7 import pinned
import test_rc29_patch7b_batch3 as b3

class Live(unittest.TestCase):
    def setUp(self):self.f=b3.Linkage();self.f.setUp()
    def tearDown(self):self.f.tearDown()
    def run_live(self):
        g=b3.base_graph();t={'nodes':[]};before=digest(g)
        with pinned(self.f.db,self.f.pin):r=execute_under_seal(str(self.f.db),g,t,'acid',self.f.pin)
        self.assertEqual(digest(g),before);return r
    def test_real_fixture_fresh_chain_and_actions(self):
        r=self.run_live();self.assertTrue(r['chains']);self.assertTrue(any(x['position_task_state']=='SUPPORTED' for x in r['chains']));self.assertEqual(r['scientific_acceptance'],0);self.assertFalse(r['host_mount'])
    def test_inspect_exact_node_and_incident_edges(self):
        r=self.run_live();n=next(x for x in r['overlay']['nodes'] if x['type']=='GeneAnnotationRecord');v=inspect_node(r,n['id']);self.assertEqual(v['node'],n);self.assertTrue(v['incident_edges']);self.assertTrue(v['candidate_chains']);self.assertFalse(v['scientific_claim_approved'])
    def test_summary_no_private_fields(self):
        r=self.run_live();s=summary(r);raw=json.dumps(s);self.assertNotIn('fixtureG',raw);self.assertNotIn('locator',raw);self.assertNotIn('source_sha256',raw);self.assertEqual(s['full_application_judgment'],'UNKNOWN');self.assertEqual(s['edges'],len(r['overlay']['links']))
    def test_tampered_edge_rejected(self):
        r=self.run_live();r['overlay']['links'][0]['interpretation']='altered'
        with self.assertRaises(ValueError):inspect_node(r,r['anchor']['id'])
    def test_unknown_route_refused_before_file_access(self):
        with self.assertRaises(ValueError):execute_selected('absent','absent','not_a_route')

class Sources(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.src=self.root/'data';self.src.mkdir();self.e={n:self.src/n for n in RESOURCES['expression_apple']['files']}
        self.e[next(iter(self.e))].write_text('Name\tTPM\nF\t3.5\nOther\t1\n')
        self.samples=['s'+str(i) for i in range(21)]
        self.write_counts([['F']+['1']*21,['Other']+['3']*21]);
    def tearDown(self):self.tmp.cleanup()
    def write_counts(self,rows):
        with gzip.open(self.e[RESOURCES['expression_apple']['files'][1]],'wt',encoding='utf-8',newline='') as f:csv.writer(f,delimiter='\t').writerows([['gene']+self.samples]+rows)
    def test_tpm_single_sample_not_gene_identity(self):
        r=expression_lookup(self.e,'SRR3384922_TPM','F');self.assertEqual(r['records'][0]['tpm'],3.5);self.assertEqual(r['expression_conclusion'],'UNKNOWN');self.assertFalse(r['cross_dataset_comparable'])
    def test_cpm_actual_denominator(self):
        r=expression_lookup(self.e,'GSE345841_CPM','F');self.assertEqual(len(r['records']),21);self.assertEqual(r['records'][0]['cpm'],250000);self.assertEqual(r['records'][0]['raw_count'],1)
    def test_missing_counts_not_zero_imputed(self):
        self.write_counts([['F']+['1']*21,['Other','NA']+['3']*20]);r=expression_lookup(self.e,'GSE345841_CPM','F');self.assertIsNone(r['records'][0]['cpm']);self.assertEqual(r['records'][0]['missing_feature_count'],1);self.assertEqual(r['records'][1]['cpm'],250000)
    def test_missing_exact_case_not_same_identity(self):self.assertEqual(expression_lookup(self.e,'GSE345841_CPM','f')['status'],'NO_EXACT_SOURCE_LABEL')
    def test_duplicate_feature_block(self):
        self.write_counts([['F']+['1']*21,['F']+['3']*21]);
        with self.assertRaises(ValueError):expression_lookup(self.e,'GSE345841_CPM','F')
    def test_unknown_dataset_block(self):
        with self.assertRaises(ValueError):expression_lookup(self.e,'merged','F')
    def test_phenotype_conflicts_kept_and_species_isolated(self):
        a=('A','Malus domestica','T',1.0,'g',2020,'x','r','method','src');b=(*a[:3],2.0,*a[4:]);c=(a[0],'Prunus persica',*a[2:]);r=phenotype_lookup([a,b,c],[],'Malus domestica','src','A','T');self.assertEqual(r['count'],2);self.assertEqual(r['conflicting_complete_key_groups'],1);self.assertEqual({x['record']['value'] for x in r['records']},{1.,2.});self.assertTrue(all(not x['eligible_for_effect_estimation'] for x in r['records']))
    def test_null_replicate_not_equated(self):
        a=('A','Malus domestica','T',1.0,'g',2020,'x',None,'method','src');r=phenotype_lookup([a,a],[],'Malus domestica','src','A','T');self.assertEqual(r['incomplete_key_groups'],1);self.assertEqual(r['count'],2);self.assertEqual(r['records'][0]['group_status'],'INCOMPLETE_KEY_POSSIBLE_DISTINCT_OBSERVATIONS')
    def test_refpop_estimate_unit_unverified(self):
        a=('A','Malus domestica','T',1.0,None,None,None,None,ph.METHOD_REFPOP,ph.SRC_REFPOP);r=phenotype_lookup([a],[],'Malus domestica',ph.SRC_REFPOP,'A','T');self.assertEqual(r['records'][0]['observation_kind'],'ESTIMATE_OR_OOF_Y_UNVERIFIED_UNIT');self.assertIsNone(r['records'][0]['record']['unit'])
    def test_niab_not_individual(self):
        a=('A','Malus domestica','T',1.0,None,None,None,None,ph.METHOD_NIAB,ph.SRC_NIAB);self.assertEqual(observation_kind(a),'SOURCE_LABELLED_BLUP_NOT_INDIVIDUAL_OBSERVATION')
    def test_pedigree_label_not_parent_identity(self):
        rows=[('A','Malus','domestica','X','Y','src'),('A','Prunus','persica','Z','W','src')];r=pedigree_lookup(rows,'Malus domestica','src','A');self.assertEqual(r['count'],1);self.assertEqual(r['parent_identity'],'UNKNOWN');self.assertFalse(r['complete_pedigree'])
    def test_legacy_count_reproduced_without_dropping_conflicts(self):
        a=('A','Malus domestica','T',1.0,'g',2020,'x','r','method','src');b=(*a[:3],2.0,*a[4:]);c=('R','Malus domestica','T',3.0,None,None,None,None,ph.METHOD_REFPOP,ph.SRC_REFPOP);d=(*c[:3],4.0,*c[4:]);r=phenotype_projection_audit([a,b,c,d],[]);self.assertEqual(r['precollapse_projections'],4);self.assertEqual(r['legacy_count_recomputed'],2);self.assertEqual(r['legacy_conflicting_duplicate_occurrences'],1);self.assertEqual(r['refpop_conflicting_label_groups'],1);self.assertTrue(r['no_new_rows_dropped'])
    def test_actual_six_source_parser_projections_keep_conflicts(self):
        import openpyxl
        files=RESOURCES['phenotype_apple_bundle']['files'];paths={n:self.root/n for n in files}
        def workbook(name,sheets):
            w=openpyxl.Workbook();w.remove(w.active)
            for key,rows in sheets.items():
                sh=w.create_sheet(key)
                for row in rows:sh.append(row)
            w.save(paths[name]);w.close()
        workbook(files[0],{'Year 1 + Year 2 Phenotypic data':[['Accession','Tree','Year','Treatment','T'],['A','r',2020,'x',1],['A','r',2020,'x',2]]})
        workbook(files[1],{'Phenotypic data':[['Individual','Parent 1','Parent 2','Firmness_2020 (g/mm)'],['C','P','Q',5]]})
        workbook(files[2],{'Descriptor':[['*descriptor_name','data_unit'],['T','g']],'Phenotype':[['*stock_name','site_name','data_year','#T'],['P','site',2020,4]]})
        workbook(files[3],{'QTL_Trait_Data':[['a','b','c','d','e','f','g','h'],[None,'N',None,None,'T',None,'site',1]],'Stock':[['a','b','c','d','e','f','g','h','i','j'],['N',None,'Malus','domestica',None,None,None,None,'P','M']]})
        workbook(files[4],{'stock':[['stock_name','genus','species','maternal_parent','paternal_parent'],['H','Malus','domestica','X','Y']]})
        paths[files[5]].write_text('genotype\ttrait\ty\nR\tT\t3\nR\tT\t4\n')
        rows,ped=phenotype_rows(paths);q=phenotype_projection_audit(rows,ped);self.assertEqual((len(rows),len(ped)),(7,2));self.assertEqual(q['legacy_count_recomputed'],5);self.assertEqual(q['legacy_conflicting_duplicate_occurrences'],1);self.assertEqual(q['refpop_conflicting_label_groups'],1)
    def test_gate_real_hash_and_typed_record(self):
        root=self.root/'plugin';(root/'data_recipes').mkdir(parents=True);p=root/'data_recipes'/'expression_apple.json';lic=self.root/'license.json';lic.write_text(json.dumps({'resource_id':'expression_apple','accepted_by':'SYNTHETIC TEST ONLY','accepted_at':'2000-01-01','basis':'test fixture','local_research':True,'redistribute':'DENY'}));p.write_text(json.dumps({'resource_id':'expression_apple','version':'v','parser':'expression_files','tables':['expression'],'source':{'expected_sha256':manager.sha256_path(self.src)},'license':{'mode':'user_attestation','permission':{'local_research':'ALLOW','redistribute':'DENY','service_provision':'DENY','external_model_transfer':'DENY'}}}));cfg={**RESOURCES['expression_apple'],'recipe_pin':manager.sha256_file(p)};lp=manager.sha256_file(lic)
        with patch('engine.p7b4c2_sources.ROOT',root),patch.dict(RESOURCES,{'expression_apple':cfg}):
            r=run_source('expression_apple',self.src,lic,lp,'expression',dataset='SRR3384922_TPM',feature='F');self.assertEqual(r['result']['records'][0]['tpm'],3.5);self.assertFalse(r['host_mount']);
            with self.assertRaises(ValueError):source_gate('expression_apple',self.src,lic,'0'*64)
            # Mutating the data invalidates the recipe source pin, even with valid licence.
            self.e[RESOURCES['expression_apple']['files'][0]].write_text('Name\tTPM\nF\t99\n');
            with self.assertRaises(ValueError):source_gate('expression_apple',self.src,lic,lp)

if __name__=='__main__':unittest.main()
