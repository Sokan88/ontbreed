#!/usr/bin/env python3
"""Build and validate the actual RC4 package, two independent real installs, and HTTP.
Does not publish or mark DSH/provider/science accepted. Run on a fresh candidate copy.
"""
import argparse,concurrent.futures,json,shutil,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import freeze_dc_release as f
from freeze_zenodo_release import NEW
NEW_RC4=['resource_manager/parsers_refpop_plink.py','engine/refpop_research.py','scripts/data_complete_genotype.py','scripts/freeze_refpop_integrated_release.py','manifests/dc_refpop_plink.json','registry/refpop_research_contract.json','tests/test_refpop_integrated.py','tests/test_refpop_integrated_host.mjs','docs/REFPOP_INTEGRATED_RC4.md','default_genotype/ATTRIBUTION.json','default_genotype/SNPs_final_2022.bed','default_genotype/SNPs_final_2022.bim','default_genotype/SNPs_final_2022.fam']
def main():
 p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--out',required=True);a=p.parse_args();source=Path(a.source).resolve();out=Path(a.out).resolve()
 if out.exists() or out==source or source in out.parents:raise ValueError('new external evidence directory required')
 out.mkdir(parents=True);f.NEW_RELEASE_ENTRIES+=NEW+NEW_RC4
 for d in source.rglob('__pycache__'):
  if d.is_dir():shutil.rmtree(d)
 f.refresh_baselines(source);r=f.load(source/'baseline/release_manifest.json');r['git_commit']='RC4-derived-from-RC3-offline-source';r['source_archive_sha256']='b699b86bd03c82f8936f1e0ad05461b16bc40df113023bee12e5ce99db02a7f3';r['note']='RC4 integrated REFPOP candidate; original historical scientific baselines retained; real data and actual execution required; DSH/provider/scientific approval separate.';f.write(source/'baseline/release_manifest.json',r)
 first,fr=f.packed(source,out,'first');f.call([sys.executable,'-B','scripts/build_package_manifest.py','--package',str(fr)],source);(source/'baseline/package_file_manifest.json').write_bytes((fr/'baseline/package_file_manifest.json').read_bytes().replace(b'\r\n',b'\n'));final,pack=f.packed(source,out,'final')
 log=[]
 def run(args,cwd=pack,env=None):
  t=f.call(args,cwd,env);log.append(t);print(t,flush=True);return t
 run([sys.executable,'-B','scripts/release_validate.py','--package',str(pack)])
 for t in ('test_data_complete.py','test_zenodo_source.py','test_refpop_integrated.py','test_product_live.py','test_link_plugin_patch.py'):
  run([sys.executable,'-B','-m','unittest','discover','-s','tests','-p',t,'-v'])
 run(['node','--test','tests/test_data_complete_host.mjs','tests/test_refpop_integrated_host.mjs','tests/test_product_live_host.mjs'])
 def fresh(n):
  user=out/('fresh-'+n);user.mkdir();env={'LOCALAPPDATA':str(user)};run([sys.executable,'-B','scripts/data_complete.py','install'],env=env);r=json.loads(run([sys.executable,'-B','scripts/data_complete.py','accept'],env=env));f.write(out/('accept-'+n+'.json'),r);return r
 with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:x,y=list(pool.map(fresh,('a','b')))
 assert x==y and x['status']=='DEFAULT_RESEARCH_DATA_AND_TASK_READY' and x['integrated_status']=='REFPOP_PHENO_GENOTYPE_ENVIRONMENT_TASK_READY'
 run(['node','tests/run_dc_http_real.mjs'],env={'LOCALAPPDATA':str(out/'fresh-a')})
 f.write(out/'RESULT.json',{'status':'REFPOP_INTEGRATED_DATA_TASK_VERIFIED_HOST_NOT_TESTED','archive_sha256':f.sha(final),'independent_install_a':x,'independent_install_b':y,'public_release':'OWNER_REVIEW_REQUIRED','real_host_gui':False,'real_provider':False,'scientific_acceptance':0});(out/'TEST_LOG.txt').write_text('\n'.join(log),encoding='utf-8');return 0
if __name__=='__main__':raise SystemExit(main())
