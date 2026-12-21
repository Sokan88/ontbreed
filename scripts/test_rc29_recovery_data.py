"""Local audit only. Never install/activate or export restricted record contents."""
import argparse,hashlib,json,sqlite3,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from resource_manager.parsers_recovery import *
from resource_manager.manager import table_hash

def run(root,sample):
    c=sqlite3.connect(':memory:')
    l=parse_literature_recovery(c,root,'stage_','audit');lv=validate_literature_recovery(c,'stage_',{})
    m=marker_bridge(c,root,'stage_','audit',sample=sample)
    if not sample:validate_marker_bridge(c,'stage_',{})
    # Negative test: sample cannot be activated as full resource.
    if sample:
        try:validate_marker_bridge(c,'stage_',{})
        except ValueError:pass
        else:raise AssertionError('sample admitted as full resource')
    hashes={t:table_hash(c,'stage_'+t) for t in LIT_TABLES+MARKER_TABLES};c.close()
    return {'literature':l,'literature_validation':lv,'marker':m,'table_hashes':hashes}

def main():
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--sample',action='store_true');p.add_argument('--out',required=True);a=p.parse_args()
    root=Path(a.source).resolve();first=run(root,a.sample);second=run(root,a.sample)
    assert first==second,'non-deterministic rebuild'
    first['repeat_identical']=True;first['status']='PASS_STAGING_PARSE_NOT_ACTIVATED';first['sample_bridge_not_full_coverage']=a.sample
    with open(a.out,'x',encoding='utf-8') as f:json.dump(first,f,ensure_ascii=False,indent=2)
    print('PASS_STAGING_PARSE_NOT_ACTIVATED')
if __name__=='__main__':main()
