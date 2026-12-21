"""P7 experimental local clone storage. Logical registry values are unchanged.
Requires explicit Python UDF connection support. No raw or derived right grant.
"""
import csv,hashlib,io,json,sqlite3,zlib
from pathlib import Path
from itertools import groupby,islice

SEQ={'gddh13_genome_sequence':'chr','gddh13_cds':'gene_id','gddh13_protein':'gene_id'}
TARGETS=tuple(SEQ)+('genotype_call',)
CHUNK=65536
CALL_BLOCK=512

def quote(s):return '"'+s.replace('"','""')+'"'
def pack(s):return zlib.compress(s.encode('utf-8'),6)
def inflate(b):
    # Bounded per-block expansion. Reject malformed, concatenated or trailing streams.
    d=zlib.decompressobj(); raw=d.decompress(b,8*1024*1024+1)
    if len(raw)>8*1024*1024 or not d.eof or d.unused_data or d.unconsumed_tail:raise ValueError('invalid or oversized block')
    return raw.decode('utf-8')
def register(c):
    c.create_function('p7_inflate',1,inflate,deterministic=True)
    return c

def ensure_decoder(c):
    if not any(r[0]=='p7_inflate' and r[4]==1 for r in c.execute('PRAGMA function_list')):
        register(c)
    return c

def names(t):
    return ['p7_'+t+'_meta','p7_'+t+'_block'] if t in SEQ else ['p7_genotype_block'] if t=='genotype_call' else []
def physical_names(c,t):
    ns=names(t)
    return ns if ns and all(c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(n,)).fetchone() for n in ns) else []

def sequence(c,t):
    key=SEQ[t]; info=c.execute('PRAGMA table_info('+quote(t)+')').fetchall(); cs=[r[1] for r in info]
    expected=[key,'length','sequence','source_version','assembly_id'] if t=='gddh13_genome_sequence' else [key,'seq_type','length','sequence','source_version','assembly_id']
    if cs!=expected:raise ValueError('sequence schema mismatch')
    meta,block=map(quote,names(t)); other=[x for x in cs if x!='sequence']
    c.execute('CREATE TABLE '+meta+' ('+','.join(quote(k)+' '+('TEXT PRIMARY KEY' if k==key else 'INTEGER' if k=='length' else 'TEXT') for k in other)+')')
    c.execute('CREATE TABLE '+block+' (record_id TEXT NOT NULL,block_no INTEGER NOT NULL,chars INTEGER NOT NULL,payload BLOB NOT NULL,PRIMARY KEY(record_id,block_no)) WITHOUT ROWID')
    for row in c.execute('SELECT * FROM '+quote(t)+' ORDER BY '+quote(key)):
        d=dict(zip(cs,row)); s=d['sequence']; k=d[key]
        if not isinstance(k,str) or not isinstance(s,str) or d['length']!=len(s):raise ValueError('invalid sequence identity/length')
        c.execute('INSERT INTO '+meta+' VALUES ('+','.join('?' for _ in other)+')',tuple(d[x] for x in other))
        for i in range(0,len(s),CHUNK):
            v=s[i:i+CHUNK];c.execute('INSERT INTO '+block+' VALUES (?,?,?,?)',(k,i//CHUNK,len(v),pack(v)))
    expr="COALESCE((SELECT group_concat(part,'') FROM (SELECT p7_inflate(payload) AS part FROM "+block+' WHERE record_id=m.'+quote(key)+' ORDER BY block_no)),\'\') AS sequence'
    return 'SELECT '+','.join(expr if x=='sequence' else 'm.'+quote(x) for x in cs)+' FROM '+meta+' m'

def genotype(c):
    t='genotype_call';cs=[r[1] for r in c.execute('PRAGMA table_info(genotype_call)')]
    if cs!=['dataset','marker_id','sample','genotype','dosage']:raise ValueError('genotype schema mismatch')
    c.execute('CREATE TABLE p7_genotype_block (dataset TEXT NOT NULL,marker_id INTEGER NOT NULL,block_no INTEGER NOT NULL,n_calls INTEGER NOT NULL,payload BLOB NOT NULL,PRIMARY KEY(dataset,marker_id,block_no)) WITHOUT ROWID')
    c.execute('CREATE INDEX p7_genotype_marker ON p7_genotype_block(marker_id)')
    rows=c.execute('SELECT dataset,marker_id,sample,genotype,dosage FROM genotype_call ORDER BY dataset,marker_id,sample,genotype,dosage')
    for (dataset,marker),group in groupby(rows,key=lambda r:(r[0],r[1])):
        if not isinstance(dataset,str) or type(marker) is not int:raise ValueError('invalid genotype key')
        for i in range(2**63-1):
            batch=[list(r[2:]) for r in islice(group,CALL_BLOCK)]
            if not batch:break
            if any(not isinstance(s,str) or (g is not None and not isinstance(g,str)) or (d is not None and type(d) is not int) for s,g,d in batch):raise ValueError('unsupported genotype storage class')
            text=json.dumps(batch,ensure_ascii=False,separators=(',',':'),allow_nan=False)
            if len(text.encode())>8*1024*1024:raise ValueError('oversized genotype block')
            c.execute('INSERT INTO p7_genotype_block VALUES (?,?,?,?,?)',(dataset,marker,i,len(batch),pack(text)))
    return "SELECT b.dataset,b.marker_id,json_extract(j.value,'$[0]') AS sample,json_extract(j.value,'$[1]') AS genotype,json_extract(j.value,'$[2]') AS dosage FROM p7_genotype_block b JOIN json_each(p7_inflate(b.payload)) j"

def slice_sequence(c,t,ident,start,stop):
    """0-based half-open offset into stored sequence; not genomic-coordinate inference."""
    if t not in SEQ or type(start) is not int or type(stop) is not int or start<0 or stop<=start or stop-start>1000000:raise ValueError('invalid slice')
    meta,block=map(quote,names(t));key=quote(SEQ[t]);r=c.execute('SELECT length FROM '+meta+' WHERE '+key+'=?',(ident,)).fetchone()
    if not r:return None
    if stop>r[0]:raise ValueError('slice beyond sequence')
    lo,hi=start//CHUNK,(stop-1)//CHUNK
    rows=c.execute('SELECT block_no,chars,payload FROM '+block+' WHERE record_id=? AND block_no BETWEEN ? AND ? ORDER BY block_no',(ident,lo,hi)).fetchall()
    if [x[0] for x in rows]!=list(range(lo,hi+1)):raise ValueError('missing block')
    parts=[]
    for _,n,b in rows:
        s=inflate(b)
        if len(s)!=n:raise ValueError('block length mismatch')
        parts.append(s)
    return ''.join(parts)[start-lo*CHUNK:stop-lo*CHUNK]

def qtl_archive(c,path,expected):
    """Retain exact export bytes and the skipped source events, not guessed citations."""
    from .parsers_qtl_catalog import COLUMNS
    raw=Path(path).read_bytes();h=hashlib.sha256(raw).hexdigest()
    if h!=expected:raise ValueError('QTL source pin mismatch')
    rd=csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline=''),delimiter='\t');header=next(rd)
    if len(header)!=len(COLUMNS)+1 or header[0] not in ('','#') or set(header[1:])!=set(COLUMNS):raise ValueError('unexpected QTL header')
    positions=[header.index(x) for x in COLUMNS];n=0;events=[];prior=None;prevline=rd.line_num
    cur=c.execute('SELECT source_row,source_record_id,'+','.join(map(quote,COLUMNS))+' FROM gdr_qtl_catalog ORDER BY source_row')
    for i,row in enumerate(rd,1):
        line_start=prevline+1;prevline=rd.line_num
        if len(row)==1 and row[0].strip():events.append((i,line_start,prevline,prior,row[0]));continue
        if len(row)!=len(header):raise ValueError('unexpected QTL width')
        if tuple((i,row[0],*(row[j] for j in positions)))!=cur.fetchone():raise ValueError('QTL logical source record differs')
        prior=i;n+=1
    if cur.fetchone() is not None:raise ValueError('QTL registered records not exhausted')
    c.execute('CREATE TABLE p7_qtl_raw_archive (sha256 TEXT PRIMARY KEY,raw_bytes INTEGER NOT NULL,payload BLOB NOT NULL)')
    b=zlib.compress(raw,6)
    if hashlib.sha256(zlib.decompress(b)).hexdigest()!=h:raise ValueError('QTL roundtrip failed')
    c.execute('INSERT INTO p7_qtl_raw_archive VALUES (?,?,?)',(h,len(raw),b))
    c.execute('CREATE TABLE p7_qtl_source_event (source_row INTEGER PRIMARY KEY,line_start INTEGER,line_end INTEGER,preceding_record_source_row INTEGER,raw_field TEXT)')
    c.executemany('INSERT INTO p7_qtl_source_event VALUES (?,?,?,?,?)',events)
    return {'status':'PASS_RAW_SOURCE_PRESERVATION','source_sha256':h,'structured_rows':n,'retained_unassigned_events':len(events),'citation_attribution':'UNRESOLVED_NOT_JOINED','raw_roundtrip_verified':True,'raw_bytes':len(raw),'compressed_payload_bytes':len(b)}
