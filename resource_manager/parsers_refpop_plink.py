"""Pinned PLINK 1 SNP-major input; indices are zero-based physical file order.
BED remains compact source bytes, never materialize 162M SQL rows.
"""
from pathlib import Path
import math,re
N_SAMPLES=534
N_MARKERS=303239
STEM='SNPs_final_2022'
SAMPLE='dc_refpop_sample';MARKER='dc_refpop_marker'
TABLES={SAMPLE:N_SAMPLES,MARKER:N_MARKERS}
STRIDE=(N_SAMPLES+3)//4

def iter_rows(source,table):
    ext='fam' if table==SAMPLE else 'bim'
    n=0;seen=set()
    with (Path(source)/(STEM+'.'+ext)).open(encoding='utf-8') as f:
        for i,line in enumerate(f):
            x=line.split()
            if len(x)!=6:raise ValueError('PLINK row width')
            if table==SAMPLE:
                fid,iid,pat,mat,sex,phen=x
                if fid!=iid or not re.fullmatch(r'[A-Za-z0-9_.-]{1,128}',iid) or (pat,mat,sex,phen)!=('0','0','0','-9'):raise ValueError('FAM scope mismatch')
                key=iid;row=(i,fid,iid,pat,mat,sex,phen)
            else:
                chrom,marker,cm,bp,a1,a2=x
                if chrom not in tuple(map(str,range(1,18))) or not re.fullmatch(r'AX-[0-9]+',marker) or not math.isfinite(float(cm)) or int(bp)<=0 or a1 not in 'ACGT' or a2 not in 'ACGT' or len(a1)!=1 or len(a2)!=1 or a1==a2:raise ValueError('BIM scope mismatch')
                key=marker;row=(i,int(chrom),marker,float(cm),int(bp),a1,a2)
            if key in seen:raise ValueError('duplicate PLINK identifier')
            seen.add(key);n+=1;yield row
    if n!=TABLES[table]:raise ValueError('PLINK count mismatch')

def inspect_bed(path):
    path=Path(path)
    if path.stat().st_size!=3+STRIDE*N_MARKERS:raise ValueError('BED dimension mismatch')
    with path.open('rb') as f:
        if f.read(3)!=b'\x6c\x1b\x01':raise ValueError('BED not PLINK1 variant major')
        # Count all two-bit codes, excluding the two padding slots in each block.
        counts=[0]*4;lookup=[bytes([sum(((v>>s)&3)==c for s in (0,2,4,6)) for c in range(4)]) for v in range(256)]
        trans=[bytes(x[c] for x in lookup) for c in range(4)]
        for start in range(0,N_MARKERS,8192):
            n=min(8192,N_MARKERS-start);data=f.read(n*STRIDE)
            if len(data)!=n*STRIDE:raise ValueError('truncated BED')
            last=data[STRIDE-1::STRIDE]
            if any(v>>4 for v in last):raise ValueError('nonzero BED padding')
            for c in range(4):counts[c]+=sum(data.translate(trans[c]))
            counts[0]-=n*2
        if f.read(1) or sum(counts)!=N_MARKERS*N_SAMPLES:raise ValueError('BED call count mismatch')
    return dict(zip(('A1_A1','MISSING','A1_A2','A2_A2'),counts))

def decode_block(block,idx):
    if len(block)!=STRIDE or type(idx) is not int or not 0<=idx<N_SAMPLES:raise ValueError('BED index out of range')
    return (block[idx//4]>>(2*(idx%4)))&3

def parse(con,source,prefix,version):
    inspect_bed(Path(source)/(STEM+'.bed'))
    con.execute(f'CREATE TABLE "{prefix}{SAMPLE}" (sample_index INTEGER PRIMARY KEY,fid TEXT NOT NULL,iid TEXT UNIQUE NOT NULL,paternal TEXT,maternal TEXT,sex TEXT,phenotype TEXT,source_version TEXT NOT NULL)')
    con.execute(f'CREATE TABLE "{prefix}{MARKER}" (marker_index INTEGER PRIMARY KEY,chromosome INTEGER NOT NULL,marker_id TEXT UNIQUE NOT NULL,cm REAL,bp INTEGER NOT NULL,a1 TEXT NOT NULL,a2 TEXT NOT NULL,source_version TEXT NOT NULL)')
    for t in TABLES:con.executemany(f'INSERT INTO "{prefix}{t}" VALUES (?,?,?,?,?,?,?,?)',((*r,version) for r in iter_rows(source,t)))
    return {'tables':list(TABLES),'counts':TABLES.copy(),'semantic_status':'imputed_plink_calls_source_identity_only'}
def validate(con,prefix,recipe):
    for t,n in TABLES.items():
        got=con.execute(f'SELECT count(*) FROM "{prefix}{t}"').fetchone()[0]
        if got!=n or recipe['validation']['expected_counts'][t]!=n:raise ValueError('PLINK table count mismatch')
    return {'status':'OK','checks':[{'check':t,'value':n,'status':'OK'} for t,n in TABLES.items()]}
