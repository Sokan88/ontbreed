"""Prepare an endpoint evidence recipe; does not grant permissions."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from resource_manager.manager import sha256_path
from resource_manager.parsers_endpoint import TABLES
p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--out',required=True);a=p.parse_args();root=Path(a.source).resolve();out=Path(a.out).resolve()
if not root.is_dir() or out.is_relative_to(root):raise ValueError('source directory and external output required')
h=sha256_path(root)
rec={'resource_id':'rc29_ppi_endpoint','version':'rc29-endpoint-v1-'+h[:12],'source':{'expected_sha256':h,'file_name':root.name,'redistribution':'DENY'},'parser':'rc29_ppi_endpoint','tables':TABLES,'license':{'mode':'user_attestation'},'indexes':[{'name':'native_ppi_ref_hash','table':TABLES[1],'columns':['sequence_sha256']}]}
with out.open('x',encoding='utf-8') as f:json.dump(rec,f,indent=2)
