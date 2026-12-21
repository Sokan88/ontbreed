"""Generate LOCAL recipes from actual frozen bundles; not a license grant."""
import argparse, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from resource_manager.manager import sha256_path, sha256_file
from resource_manager.parsers_ppi import DIRECT_FILES, _unique_file
from resource_manager.parsers_literature import CACHE_DIRS

PINNED = dict(zip(DIRECT_FILES, ['34c1207a8001778b73967ec7dbd8ef75b45e2d0fd1842dacc16c684fc5fada06','f49037c6151d1ba1be16c3481cc49805f7cb93843cb2139381d4601f726b43c8','257b8cfda46f53f36e9bb1487ace8cf6c704450943bdd6678afac9c980cc3e7d','d91488bbd0a3659ec73d29ce54325a322e141f01bd78acd51e89edd6e9902a90']))

def main():
    p=argparse.ArgumentParser();p.add_argument('kind',choices=['ppi','literature']);p.add_argument('--source',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    root=Path(a.source).resolve(); out=Path(a.out).resolve()
    if not root.is_dir(): raise ValueError('source must be a directory')
    if out.is_relative_to(root): raise ValueError('recipe must be outside source bundle')
    if a.kind=='ppi':
        for name,sha in PINNED.items():
            if sha256_file(_unique_file(root,name))!=sha: raise ValueError('source differs from reported download: '+name)
        for name,sha in {'GDDH13_v1.1_gene_models_20170612.gff3.gz':'d1b77a4e6290d4c1185ac2d0dbec1c9a09efa03ba1eddb5cc0d15512e402044a','ensembl_mdgolden_genes.tsv':'a5abd56684f175c3017bd419dbaa08b7c74d25e1503f9b1386fecfc2a443a29e','ensembl_mdgolden_homologs.tsv':'e54af85bd92ba2d6541fc97bc9095628f33963158ada2c4b3191ee5f3ae3d263'}.items():
            if sha256_file(_unique_file(root,name))!=sha: raise ValueError('legacy bridge input differs: '+name)
        if len(list(root.rglob('string_cache')))!=1: raise ValueError('need one string_cache directory')
        rid='arabidopsis_string_ppi_bundle'; parser='ppi_combined_bundle'; tables=['protein_interaction','protein_association_evidence']; assembly={'assembly_id':'GDDH13_v1.1','taxon':'Malus domestica'}
        indexes=[{'name':'idx_rc29_ppi_a','table':tables[0],'columns':['gene_a']},{'name':'idx_rc29_ppi_b','table':tables[0],'columns':['gene_b']}]
    else:
        for name in CACHE_DIRS:
            if not (root/name).is_dir(): raise ValueError('missing '+name)
        rid='europepmc_literature_sources'; parser='literature_source_bundle'; tables=['literature_source','literature_source_locator']; assembly={}; indexes=[]
    sha=sha256_path(root)
    recipe={'resource_id':rid,'version':'rc29-integration-v1-'+sha[:12],'source':{'expected_sha256':sha,'file_name':root.name,'redistribution':'DENY'},'parser':parser,'tables':tables,'assembly':assembly,'license':{'mode':'user_attestation','permission':{'local_research':'ALLOW','redistribute':'DENY','service_provision':'DENY','external_model_transfer':'DENY'}},'validation':{},'indexes':indexes,'status':'LOCAL_TEST_PENDING','notes':'Local hash pins actual bundle; does not verify scientific identity or grant any permission. Counts must be compared against legacy.'}
    with out.open('x',encoding='utf-8') as f: json.dump(recipe,f,indent=2)
    print(out)
if __name__=='__main__': main()
