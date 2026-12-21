import argparse,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.provider import Provider
p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('kind',choices=['legacy_literature','rebuilt_literature','literature_identity','marker_candidate']);p.add_argument('ident');p.add_argument('--source');p.add_argument('--limit',type=int,default=20);a=p.parse_args()
r=Provider(a.db).recovery_query(a.kind,a.ident,a.limit,source=a.source);print(json.dumps(r,ensure_ascii=False,indent=2));sys.exit(0 if r['status'] in ('OK','UNKNOWN') else 1)
