#!/usr/bin/env python3
"""Explicit local-only replay and private work queue; no host, network, or model."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from engine.p7b4c_local_review import build_queue
from scripts.rc29_patch7b import write

def main():
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('--assets',required=True);p.add_argument('--prior-run',required=True);p.add_argument('--work',required=True);p.add_argument('--confirm-local-only',action='store_true');a=p.parse_args()
    if not a.confirm_local_only:p.error('explicit local-only confirmation required')
    db,assets,run,out=(Path(x).resolve() for x in (a.db,a.assets,a.prior_run,a.work))
    if any(out==x or out in x.parents or x in out.parents for x in (ROOT,db,assets,run)) or out.exists():p.error('new independent work directory required')
    out.mkdir(parents=True,mode=0o700,exist_ok=False);private=out/'private';private.mkdir(mode=0o700)
    share=out/'shareable';share.mkdir()
    result={'schema':'p7b4c-local-review-summary-v1','status':'BLOCKED','scientific_acceptance':0,'external_model_transfer':'BLOCKED','public_release':'BLOCKED','private_index_mounted_in_host':False}
    try:
        q=build_queue(db,assets,run);write(private/'review_index.json',q)
        result.update({'status':'REVIEW_QUEUE_REPLAY_COMPLETE','counts':q['totals'],'source_unchanged':True,'scientific_approval_created':False,'private_index_written':True})
    except Exception as e:
        # Failure text may include a local path. Keep it private, never print it in the shareable summary.
        write(private/'failure.json',{'type':type(e).__name__,'detail':str(e)})
        result['error_type']=type(e).__name__
    write(share/'batch4c_review_summary.json',result);print(json.dumps(result,ensure_ascii=False));return 0 if result['status']=='REVIEW_QUEUE_REPLAY_COMPLETE' else 1
if __name__=='__main__':raise SystemExit(main())
