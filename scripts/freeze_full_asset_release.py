#!/usr/bin/env python3
"""FA1 release packaging, retaining frozen RC4 scientific inputs and data.
Runs only on a new candidate source; no historical data or authorizations are shipped.
"""
import argparse,json,shutil,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import freeze_dc_release as f
ALLOWED=['scripts/full_asset.py','scripts/product_live_setup.py','scripts/freeze_full_asset_release.py','workbench_runtime/full_asset.mjs','tests/test_full_asset.py','tests/test_full_asset_host.mjs','docs/FULL_ASSET_INTEGRATION.md','manifests/full_asset_display.template.json','manifests/full_asset_probes.template.json','manifests/full_asset_plan.template.json','ci_workflows/full-asset-software.yml','README.md']
BASE='52a25e8844379439f070e01cbd459c6fe37909d772450f9701d192dc8484da25'
def main():
 p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--out',required=True);a=p.parse_args();src=Path(a.source).resolve();out=Path(a.out).resolve()
 if out.exists() or src==out or src in out.parents or out in src.parents:raise ValueError('NEW_EXTERNAL_EVIDENCE_DIRECTORY_REQUIRED')
 if f.load(src/'package.json')['version']!='3.0.0-rc.5':raise ValueError('FA1_CANDIDATE_REQUIRED')
 out.mkdir(parents=True);f.NEW_RELEASE_ENTRIES=ALLOWED
 for x in src.rglob('*.pyc'):x.unlink()
 for x in sorted(src.rglob('__pycache__'),reverse=True):
  if x.is_dir() and not any(x.iterdir()):x.rmdir()
 f.refresh_baselines(src);r=f.load(src/'baseline/release_manifest.json');r['git_commit']='FA1-derived-from-RC4';r['source_archive_sha256']=BASE;r['note']='FA1 candidate; default RC4 dataset retained, historical data and rights not included, full replica not established.';f.write(src/'baseline/release_manifest.json',r)
 _,first=f.packed(src,out,'first');f.call([sys.executable,'-B','scripts/build_package_manifest.py','--package',str(first)],src);(src/'baseline/package_file_manifest.json').write_bytes((first/'baseline/package_file_manifest.json').read_bytes().replace(b'\r\n',b'\n'))
 final,pack=f.packed(src,out,'final');log=f.call([sys.executable,'-B','scripts/release_validate.py','--package',str(pack)],pack);print(log,flush=True);(out/'RELEASE_VALIDATE.txt').write_text(log,encoding='utf-8');f.write(out/'RESULT.json',{'status':'FA1_PACKAGE_INTEGRITY_PASS_ONLY','archive_sha256':f.sha(final),'historical_full_replica':False,'public_release':'OWNER_AND_SOURCE_RIGHTS_REVIEW_REQUIRED','scientific_acceptance':0,'real_host_gui':False,'real_provider':False});return 0
if __name__=='__main__':raise SystemExit(main())
