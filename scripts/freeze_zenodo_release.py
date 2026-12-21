#!/usr/bin/env python3
"""Pack exact offline source, validate final archive and run two independent data installs.
Candidate only: no publication, no actual DSH GUI/real model claim.
"""
import argparse,json,sys,os
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import freeze_dc_release as f
NEW=['scripts/data_complete_zenodo.py','resource_manager/parsers_refpop_zenodo.py','manifests/dc_zenodo.json','scripts/freeze_zenodo_release.py','tests/test_zenodo_source.py','default_data/Pheno_raw.xlsx','default_data/Weather_raw.xlsx','default_data/Soil_raw.xlsx','default_data/ATTRIBUTION.json']
def main():
 p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--out',required=True);a=p.parse_args();source=Path(a.source).resolve();out=Path(a.out).resolve()
 if out.exists() or out==source or source in out.parents:raise ValueError('new external evidence directory required')
 out.mkdir(parents=True);m=f.load(source/'manifests/dc_zenodo.json')
 f.NEW_RELEASE_ENTRIES+=NEW
 # original guard checks all unchanged release entries against pinned base
 f.refresh_baselines(source)
 r=f.load(source/'baseline/release_manifest.json');r['git_commit']='RC3-Zenodo-derived-from-DC1-DC3-source';r['source_archive_sha256']='80418f29ca48a2b74b0d4b6350fe2f2ca0236f36faf7b52f7eb6562da8da6f58';r['note']='Zenodo offline candidate; historical scientific baselines retained; separate publisher ledger verification; no host or scientific acceptance implied.';f.write(source/'baseline/release_manifest.json',r)
 first,fr=f.packed(source,out,'first');f.call([sys.executable,'-B','scripts/build_package_manifest.py','--package',str(fr)],source);(source/'baseline/package_file_manifest.json').write_bytes((fr/'baseline/package_file_manifest.json').read_bytes().replace(b'\r\n',b'\n'));final,pack=f.packed(source,out,'final');print(f.call([sys.executable,'-B','scripts/release_validate.py','--package',str(pack)],source),flush=True)
 print(f.call([sys.executable,'-B','-m','unittest','discover','-s','tests','-p','test_data_complete.py','-v'],pack),flush=True)
 print(f.call([sys.executable,'-B','-m','unittest','discover','-s','tests','-p','test_zenodo_source.py','-v'],pack),flush=True)
 print(f.call(['node','--test','tests/test_data_complete_host.mjs'],pack),flush=True)
 for n in ('a','b'):
  u=out/('fresh-'+n);u.mkdir();env={'LOCALAPPDATA':str(u)};f.call([sys.executable,'-B','scripts/data_complete.py','install'],pack,env);r=json.loads(f.call([sys.executable,'-B','scripts/data_complete.py','accept'],pack,env));f.write(out/('accept-'+n+'.json'),r);print(n,r,flush=True)
 x,y=[f.load(out/('accept-'+n+'.json')) for n in ('a','b')];assert x==y and x['status']=='DEFAULT_RESEARCH_DATA_AND_TASK_READY'
 print(f.call(['node','tests/run_dc_http_real.mjs'],pack,{'LOCALAPPDATA':str(out/'fresh-a')}),flush=True)
 f.write(out/'RESULT.json',{'status':'OFFLINE_DEFAULT_DATA_AND_TASK_VERIFIED_HOST_NOT_TESTED','archive_sha256':f.sha(final),'source_sha256':m['bundle_sha256'],'result_sha256':x['result_sha256'],'public_release':'OWNER_REVIEW_REQUIRED','real_host_gui':False,'real_provider':False,'scientific_acceptance':0})
 return 0
if __name__=='__main__':raise SystemExit(main())
