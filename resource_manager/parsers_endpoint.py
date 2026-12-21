"""Sequence/annotation identity evidence, without first-match or association promotion."""
from collections import defaultdict,Counter
import hashlib
from .parsers_ppi import _unique_file,_fasta_records,_gff_identity,DIRECT_FILES
from .parsers_recovery import sha
from .parsers_native import q
TABLES=['native_ppi_endpoint','native_ppi_reference_protein','native_ppi_reference_gene','native_ppi_input']
def seqhash(seq):return hashlib.sha256(seq.encode('ascii')).hexdigest()
def parse_endpoint(c,source,p,version):
    paths=[_unique_file(source,DIRECT_FILES[1]),_unique_file(source,DIRECT_FILES[3]),_unique_file(source,'GDDH13_v1.1_gene_models_20170612.gff3.gz')]
    genes,parents=_gff_identity(paths[2]); refs=defaultdict(set);unresolved=set();refrows=set();gene_rows=set()
    for raw,seq in _fasta_records(paths[1]):
        ident=raw.removeprefix('gene:').removeprefix('mRNA:').removeprefix('transcript:');h=seqhash(seq)
        cand=({ident} if ident in genes else set())|parents.get(ident,set());good=cand&genes
        if not cand or not cand<=genes:unresolved.add(h)
        refs[h].update(good);refrows.add((raw,h,len(seq),ident,'ANNOTATION_CANDIDATE' if cand and cand<=genes else 'UNRESOLVED_REFERENCE'))
        for g in cand:gene_rows.add((raw,h,g,'GFF_GENE_ID' if g==ident else 'GFF_PARENT',int(g in genes)))
    proteins=defaultdict(set)
    for ident,seq in _fasta_records(paths[0]):
        if not ident.startswith('3750.'):raise ValueError('unexpected STRING taxon')
        proteins[ident].add((seqhash(seq),len(seq)))
    a,b,d,f=[q(p+t) for t in TABLES]
    c.execute(f'CREATE TABLE {a}(string_protein TEXT,sequence_sha256 TEXT,sequence_length INTEGER,status TEXT,unique_gene_candidate TEXT,PRIMARY KEY(string_protein,sequence_sha256))')
    c.execute(f'CREATE TABLE {b}(reference_protein TEXT,sequence_sha256 TEXT,sequence_length INTEGER,annotation_id TEXT,status TEXT,PRIMARY KEY(reference_protein,sequence_sha256))')
    c.execute(f'CREATE TABLE {d}(reference_protein TEXT,sequence_sha256 TEXT,gene_id TEXT,method TEXT,gene_exists INTEGER,PRIMARY KEY(reference_protein,sequence_sha256,gene_id,method))')
    c.execute(f'CREATE TABLE {f}(source_file TEXT PRIMARY KEY,source_sha256 TEXT NOT NULL)')
    stats=Counter();rows=[]
    for ident,seqs in sorted(proteins.items()):
        for h,n in sorted(seqs):
            cand=refs.get(h,set());status='CONFLICTING_PROTEIN_ID' if len(seqs)!=1 else ('UNIQUE_GENE_SEQUENCE_CANDIDATE' if len(cand)==1 and h not in unresolved else ('AMBIGUOUS_OR_UNRESOLVED_REFERENCE' if cand or h in unresolved else 'NO_EXACT_SEQUENCE_MATCH'))
            rows.append((ident,h,n,status,next(iter(cand)) if status=='UNIQUE_GENE_SEQUENCE_CANDIDATE' else None));stats[status]+=1
    c.executemany(f'INSERT INTO {a} VALUES (?,?,?,?,?)',rows);c.executemany(f'INSERT INTO {b} VALUES (?,?,?,?,?)',sorted(refrows));c.executemany(f'INSERT INTO {d} VALUES (?,?,?,?,?)',sorted(gene_rows));c.executemany(f'INSERT INTO {f} VALUES (?,?)',[(x.name,sha(x)) for x in paths])
    return {'tables':TABLES,'counts':{t:c.execute('SELECT count(*) FROM '+q(p+t)).fetchone()[0] for t in TABLES},'stats':dict(stats),'semantic_status':'sequence_identity_candidate_not_approved'}
def validate_endpoint(c,p,recipe):
    if not c.execute('SELECT count(*) FROM '+q(p+TABLES[0])).fetchone()[0]:raise ValueError('empty endpoint source')
    return {'status':'OK','scientific_identity_approved':False}
