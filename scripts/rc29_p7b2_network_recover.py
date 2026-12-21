#!/usr/bin/env python3
"""Recover only the exact original frozen network UI asset, never a substitute."""
import argparse,hashlib,json,os,zipfile
from pathlib import Path
REL='network_runtime/index_decoupled.html'
SHA='5421a2be446cb9c040453a758e75bf7ec3e70590cde3abe68b8989ea51c73101'
SIZE=55172

def find(archives,files):
    for p in map(Path,files):
        if p.is_file() and p.stat().st_size==SIZE:
            raw=p.read_bytes()
            if hashlib.sha256(raw).hexdigest()==SHA:return raw
    for p in map(Path,archives):
        with zipfile.ZipFile(p) as z:
            for i in z.infolist():
                if i.file_size==SIZE and i.filename.replace('\\','/').endswith('index_decoupled.html'):
                    raw=z.read(i)
                    if hashlib.sha256(raw).hexdigest()==SHA:return raw
    return None

def main():
    p=argparse.ArgumentParser();p.add_argument('--archive',action='append',default=[]);p.add_argument('--file',action='append',default=[]);p.add_argument('--isolated-plugin');p.add_argument('--confirm-isolated-copy',action='store_true');p.add_argument('--confirm-asset-local-display-rights',action='store_true');a=p.parse_args()
    raw=find(a.archive,a.file)
    if raw is None:print(json.dumps({'status':'BLOCKED_MISSING_EXACT_ASSET','expected_sha256':SHA,'expected_bytes':SIZE}));return 2
    if not a.isolated_plugin:print(json.dumps({'status':'EXACT_BYTES_FOUND_NO_WRITE','sha256':SHA}));return 0
    if not a.confirm_isolated_copy or not a.confirm_asset_local_display_rights:p.error('explicit isolated copy and local display rights confirmation required')
    root=Path(a.isolated_plugin).resolve();marker=root/'scripts/rc29_patch7b_batch2.py';dest=root/REL
    if not marker.is_file() or not dest.parent.is_dir() or dest.parent.is_symlink() or not dest.parent.resolve().is_relative_to(root):raise ValueError('not an isolated batch2 copy')
    if dest.exists() or dest.is_symlink():raise ValueError('refusing overwrite')
    with dest.open('xb') as f:f.write(raw)
    print(json.dumps({'status':'EXACT_ORIGINAL_ASSET_RESTORED','sha256':SHA,'ui_runtime':'NOT_TESTED','public_release':'BLOCKED'}));return 0
if __name__=='__main__':raise SystemExit(main())
