"""Read-only audit for RC29 Patch 2. No data activation, approval or network.
Run from patched plugin root. Output aggregate diagnostics only.
"""
import argparse, collections, gzip, hashlib, json, sqlite3, sys
from pathlib import Path
from contextlib import closing
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

def ro(p):
    p=Path(p).resolve(strict=True)
    if not p.is_file(): raise ValueError('not a database file')
    c=sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)
    c.execute('PRAGMA query_only=ON')
    return c

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def pair(a,b):return tuple(sorted((a,b)))

def read_pairs(c,table):
    # Fixed table name only. Report source class separately from projected union.
    if table not in ('protein_interaction','protein_association_evidence'):raise ValueError('invalid table')
    out=collections.defaultdict(dict)
    for a,b,s,v in c.execute(f'SELECT gene_a,gene_b,combined_score,source_version FROM {table}'):
        cls='apple_source' if v.startswith('STRING v12.0 direct') else 'other_source'
        out[cls].setdefault(pair(a,b),set()).add(s)
    return out

def first_sequence_map(records):
    result={}
    for ident,seq in records:result.setdefault(seq,ident)
    return result

def replay_diagnosis(root,old,new):
    from resource_manager.parsers_ppi import _fasta_records,_gff_identity,_unique_file,_direct_bridge,DIRECT_FILES
    gfile=_unique_file(root,DIRECT_FILES[3]); sfile=_unique_file(root,DIRECT_FILES[1]); lfile=_unique_file(root,DIRECT_FILES[0]); gff=_unique_file(root,'GDDH13_v1.1_gene_models_20170612.gff3.gz')
    genes,parents=_gff_identity(gff)
    gfirst=first_sequence_map(_fasta_records(gfile)); sfirst=first_sequence_map(_fasta_records(sfile))
    legacy={sid:gfirst[seq] for seq,sid in sfirst.items() if seq in gfirst}
    strict,stats=_direct_bridge(root)
    missing=set(old)-set(new); found=collections.defaultdict(set); counts=collections.Counter(); replay=set()
    with gzip.open(lfile,'rt',encoding='utf-8') as f:
        if f.readline().split()!=['protein1','protein2','combined_score']:raise ValueError('unexpected links header')
        for line in f:
            a,b,score=line.split(); score=int(score)
            ga,gb=legacy.get(a),legacy.get(b)
            if not ga or not gb or ga==gb:continue
            k=pair(ga,gb); replay.add(k)
            if k not in missing:continue
            sa,sb=strict.get(a),strict.get(b)
            reasons=[]
            if not sa or not sb:reasons.append('STRICT_ENDPOINT_UNRESOLVED')
            elif sa==sb:reasons.append('STRICT_COLLAPSES_TO_SELF')
            elif pair(sa,sb)!=k:reasons.append('STRICT_ENDPOINT_REASSIGNED')
            else:reasons.append('STRICT_PAIR_PRESENT_IN_RAW_BUT_ABSENT_IN_PROJECTION')
            if ga not in genes or gb not in genes:reasons.append('LEGACY_ENDPOINT_NOT_GFF_GENE_ID')
            if score not in old[k]:reasons.append('SCORE_DIFFERS_FROM_LEGACY')
            found[k].update(reasons)
    for k in missing:
        counts['+'.join(sorted(found[k])) if k in found else 'NOT_RECOVERED_BY_FIRST_MATCH_REPLAY']+=1
    return {'legacy_only_partition':dict(counts),'partition_total':sum(counts.values()),'legacy_first_match_replay_count':len(replay),'legacy_replay_common':len(replay&set(old)),'strict_bridge_stats':stats,'input_sha256':{p.name:sha(p) for p in (gfile,sfile,lfile,gff)},'note':'Diagnostic first-match replay only; no candidate identities approved. Combined reason labels partition pairs, not protein rows.'}

def marker_audit(c):
    q=lambda s:c.execute(s).fetchone()[0]
    total=q('SELECT count(*) FROM marker_bridge_evidence')
    cols=[x[1] for x in c.execute('PRAGMA table_info(marker_bridge_evidence)')]
    fields=','.join('"'+x.replace('"','""')+'"' for x in cols)
    unique=q(f'SELECT count(*) FROM (SELECT DISTINCT {fields} FROM marker_bridge_evidence)')
    source_unique=q('SELECT count(*) FROM (SELECT DISTINCT source_sha256,source_file,source_line,source_attributes FROM marker_bridge_evidence)')
    attrs_conflict=q('SELECT count(*) FROM (SELECT source_sha256,source_file,source_line FROM marker_bridge_evidence GROUP BY 1,2,3 HAVING count(DISTINCT source_attributes)>1)')
    result={'evidence_rows':total,'exact_distinct_rows':unique,'exact_duplicate_rows':total-unique,'distinct_source_records_with_attributes':source_unique,'source_locator_attribute_conflicts':attrs_conflict,'status_counts':dict(c.execute('SELECT status,count(*) FROM marker_bridge_record GROUP BY status')),'legacy_by_status':[list(x) for x in c.execute('SELECT status,legacy_resolved,count(*) FROM marker_bridge_record GROUP BY status,legacy_resolved')], 'by_dataset':[list(x) for x in c.execute('SELECT dataset,status,count(*) FROM marker_bridge_record GROUP BY dataset,status')], 'note':'No evidence deletion or identity promotion. Exact duplicates may still require multiplicity for parity.'}
    try:result['dbstat_bytes']=dict(c.execute('SELECT name,sum(pgsize) FROM dbstat GROUP BY name ORDER BY sum(pgsize) DESC'))
    except sqlite3.DatabaseError:result['dbstat_bytes']='UNAVAILABLE_IN_SQLITE_BUILD'
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--legacy-db',required=True);p.add_argument('--staging-db',required=True);p.add_argument('--ppi-bundle',required=True);p.add_argument('--out',required=True);a=p.parse_args()
    out=Path(a.out); lp=Path(a.legacy_db).resolve(); sp=Path(a.staging_db).resolve()
    if lp==sp:raise ValueError('legacy and staging must differ')
    if out.exists():raise FileExistsError(out)
    with closing(ro(lp)) as l,closing(ro(sp)) as s:
        l.execute('BEGIN');s.execute('BEGIN')
        old=read_pairs(l,'protein_interaction');new=read_pairs(s,'protein_interaction');ev=read_pairs(s,'protein_association_evidence')
        comparisons={}
        for cls in sorted(set(old)|set(new)|set(ev)):
            o,n,e=old[cls],new[cls],ev[cls];common=set(o)&set(n)
            comparisons[cls]={'legacy':len(o),'projection':len(n),'evidence_pairs':len(e),'common':len(common),'legacy_only':len(set(o)-set(n)),'projection_only':len(set(n)-set(o)),'common_score_set_changed':sum(o[k]!=n[k] for k in common),'legacy_pairs_present_in_evidence_but_not_projection':len((set(o)&set(e))-set(n))}
        report={'status':'DIAGNOSTIC_ONLY','scientific_identity_approved':False,'comparison':comparisons,'source_overlap_pairs':len(set(ev['apple_source'])&set(ev['other_source'])),'ppi_replay':replay_diagnosis(Path(a.ppi_bundle),old['apple_source'],new['apple_source']),'marker_storage':marker_audit(s)}
    with out.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2)
    print('Aggregate report written:',out)
if __name__=='__main__':main()
