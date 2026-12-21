"""STRING v12.0 apple PPI -> protein_interaction, bridged by exact protein sequence to GDDH13 gene_id."""
import os
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
import gzip, sqlite3, time

DB = os.environ.get('ONTBREED_DB', os.path.join(ROOT, 'data', 'ontbreed.sqlite'))
RAW = os.environ.get('ONTBREED_RAW', os.path.join(ROOT, 'assets', 'raw'))

def read_fasta_seq_map(path, id_from_header):
    m = {}
    pid = None
    buf = []
    with gzip.open(path, 'rt', encoding='utf-8', errors='replace') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            if line.startswith('>'):
                if pid is not None and buf:
                    m.setdefault(''.join(buf).upper(), id_from_header(pid))
                pid = line[1:]
                buf = []
            else:
                buf.append(line)
        if pid is not None and buf:
            m.setdefault(''.join(buf).upper(), id_from_header(pid))
    return m

t0 = time.time()
gddh = read_fasta_seq_map(os.path.join(RAW, 'gdr', 'GDDH13_v1.1_prot.fasta.gz'),
                          lambda h: h.split()[0])
print('GDDH13 proteins', len(gddh), flush=True)
dom = read_fasta_seq_map(os.path.join(RAW, 'string', '3750.protein.sequences.v12.0.fa.gz') if False else
                         os.path.join(RAW, 'string', '3750.protein.sequences.v12.0.fa.gz'),
                         lambda h: h.split('.', 1)[-1].split()[0])
print('STRING proteins', len(dom), 'secs', round(time.time() - t0, 1), flush=True)

prot2gene = {}
for seq, spid in dom.items():
    gid = gddh.get(seq)
    if gid:
        prot2gene[spid] = gid
print('sequence-bridged proteins', len(prot2gene), 'genes', len(set(prot2gene.values())), flush=True)

rows = []
with gzip.open(os.path.join(RAW, 'string', '3750.protein.links.v12.0.txt.gz'), 'rt', errors='replace') as f:
    f.readline()
    for line in f:
        p = line.rstrip('\n').split(' ')
        if len(p) < 3:
            continue
        a = prot2gene.get(p[0].split('.', 1)[-1])
        b = prot2gene.get(p[1].split('.', 1)[-1])
        if not a or not b or a == b:
            continue
        if a > b:
            a, b = b, a
        rows.append((a, b, None, None, None, None, None, None, float(p[2]),
                     'STRING v12.0 direct Malus domestica (taxid 3750); exact protein sequence bridge'))
print('pairs', len(rows), 'secs', round(time.time() - t0, 1), flush=True)

c = sqlite3.connect(DB)
c.executemany('INSERT OR IGNORE INTO protein_interaction (gene_a, gene_b, experimental, database_annot, textmining, coexpression, neighborhood, fusion, combined_score, source_version) VALUES (?,?,?,?,?,?,?,?,?,?)', rows)
c.commit()
print('total', c.execute('SELECT COUNT(*) FROM protein_interaction').fetchone()[0])
print('direct rows', c.execute("SELECT COUNT(*) FROM protein_interaction WHERE source_version LIKE 'STRING v12.0 direct%'").fetchone()[0])
print('genes', c.execute('SELECT COUNT(DISTINCT gene_a) FROM protein_interaction').fetchone()[0])
