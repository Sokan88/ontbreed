"""Generate a local-only recipe. This is not permission approval."""
import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from resource_manager.manager import sha256_path
from resource_manager.parsers_recovery import LIT_TABLES,MARKER_TABLES,FULL_HASHES,sha

def main():
    p=argparse.ArgumentParser();p.add_argument('kind',choices=['literature','marker']);p.add_argument('--source',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    root=Path(a.source).resolve();out=Path(a.out).resolve()
    if not root.is_dir() or out.is_relative_to(root):raise ValueError('source must be directory and recipe outside it')
    if a.kind=='literature':
        if not (root/'2A_literature_snapshot/legacy_literature.sqlite').is_file():raise ValueError('missing legacy SQLite')
        rid='rc29_literature_recovery';tables=LIT_TABLES;parser='literature_recovery_bundle';assembly={}
    else:
        for name,h in FULL_HASHES.items():
            if sha(root/'marker_full'/name)!=h:raise ValueError('full source SHA mismatch: '+name)
        if not (root/'2D_genotype_marker/genotype_marker.sqlite').is_file():raise ValueError('missing genotype snapshot')
        rid='rc29_marker_bridge';tables=MARKER_TABLES;parser='marker_bridge_bundle';assembly={} # per-row candidate assembly; mixed taxa snapshot
    h=sha256_path(root)
    recipe={'resource_id':rid,'version':'rc29-recovery-v2-'+h[:12],'source':{'expected_sha256':h,'file_name':root.name,'redistribution':'DENY'},'parser':parser,'tables':tables,'assembly':assembly,'license':{'mode':'user_attestation','permission':{'local_research':'ALLOW','redistribute':'DENY','service_provision':'DENY','external_model_transfer':'DENY'}},'validation':{},'indexes':[],'status':'LOCAL_INSTALL_PENDING','notes':'No authority or redistribution grant. Legacy and candidate layers only; not a production migration.'}
    with out.open('x',encoding='utf-8') as f:json.dump(recipe,f,indent=2)
    print(out)
if __name__=='__main__':main()
