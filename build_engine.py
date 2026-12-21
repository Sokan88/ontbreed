import sqlite3, os, csv, gzip

BASE = os.environ.get('ONTBREED_ASSETS', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets')) + os.sep + 'raw'
OUT = os.environ.get('ONTBREED_DATA_DIR', os.path.join(os.path.expanduser('~'), 'OntBreeding-user-data', 'databases'))
os.makedirs(OUT, exist_ok=True)
DB = os.path.join(OUT, 'ontbreed.sqlite')
if os.path.exists(DB):
    os.remove(DB)
con = sqlite3.connect(DB)
con.execute('PRAGMA journal_mode=OFF')
con.execute('PRAGMA synchronous=OFF')
con.execute('PRAGMA temp_store=MEMORY')
cur = con.cursor()


def detect_encoding(path):
    with open(path, 'rb') as f:
        head = f.read(262144)
    try:
        head.decode('utf-8')
        return 'utf-8'
    except UnicodeDecodeError:
        return 'latin-1'


def load_delimited(path, table):
    enc = detect_encoding(path)
    n = 0
    with open(path, 'r', encoding=enc, errors='replace', newline='') as f:
        r = csv.reader(f, delimiter='\t', quoting=csv.QUOTE_NONE)
        header = next(r)
        cols = [(h.lstrip('#').strip() if i == 0 else h.strip()) for i, h in enumerate(header)]
        cur.execute('DROP TABLE IF EXISTS "%s"' % table)
        cur.execute('CREATE TABLE "%s" (%s)' % (table, ','.join('"%s"' % c.replace('"', '""') for c in cols)))
        ins = 'INSERT INTO "%s" VALUES (%s)' % (table, ','.join('?' * len(cols)))
        batch = []
        for row in r:
            if len(row) < len(cols):
                row = row + [''] * (len(cols) - len(row))
            batch.append(row[:len(cols)])
            n += 1
            if len(batch) >= 10000:
                cur.executemany(ins, batch)
                batch = []
        if batch:
            cur.executemany(ins, batch)
        con.commit()
    return cols, n


for label, rel, table in [
    ('germplasm', ('gdr', 'gdr_germplasm_malus_x_domestica.tsv'), 'gdr_germplasm'),
    ('qtl', ('gdr', 'gdr_qtl_gwas_all_rosaceae.tsv'), 'gdr_qtl'),
    ('marker', ('gdr', 'gdr_markers_malus_x_domestica.tsv'), 'gdr_marker'),
]:
    print('== %s ==' % label, flush=True)
    c, n = load_delimited(os.path.join(BASE, rel[0], rel[1]), table)
    print('   cols=%d rows=%d' % (len(c), n), flush=True)

genesys_files = {
    'genesys_malus': 'genesys_passport_genus_malus.tsv',
    'genesys_apple': 'genesys_passport_apple.tsv',
    'genesys_prunus': 'genesys_passport_genus_prunus.tsv',
    'genesys_vitis': 'genesys_passport_genus_vitis.tsv',
    'genesys_pyrus': 'genesys_passport_genus_pyrus.tsv',
    'genesys_fragaria': 'genesys_passport_genus_fragaria.tsv',
    'genesys_citrus': 'genesys_passport_genus_citrus.tsv',
    'genesys_musa': 'genesys_passport_genus_musa.tsv',
    'genesys_rubus': 'genesys_passport_genus_rubus.tsv',
    'genesys_fruit_trees': 'genesys_passport_fruit_trees.tsv',
}
for t, fn in genesys_files.items():
    p = os.path.join(BASE, 'genesys', fn)
    if os.path.exists(p):
        print('== %s ==' % t, flush=True)
        c, n = load_delimited(p, t)
        print('   cols=%d rows=%d' % (len(c), n), flush=True)

print('== gene models ==', flush=True)
cur.execute('DROP TABLE IF EXISTS gddh13_gene')
cur.execute('CREATE TABLE gddh13_gene (gene_id TEXT, name TEXT, chr TEXT, start INTEGER, end INTEGER, strand TEXT)')
gp = os.path.join(BASE, 'gdr', 'GDDH13_v1.1_gene_models_20170612.gff3.gz')
genes = []
mrna = []
with gzip.open(gp, 'rt', encoding='utf-8', errors='replace') as f:
    for line in f:
        if line.startswith('#'):
            continue
        p = line.rstrip('\n').split('\t')
        if len(p) < 9:
            continue
        if p[2] not in ('gene', 'mRNA'):
            continue
        attrs = {}
        for kv in p[8].split(';'):
            if '=' in kv:
                k, v = kv.split('=', 1)
                attrs[k] = v
        norm = attrs.get('ID', '').replace('gene:', '').replace('mRNA:', '')
        if p[2] == 'gene':
            genes.append((norm, attrs.get('Name', norm), p[0], int(p[3]), int(p[4]), p[6]))
        else:
            mrna.append((norm, attrs.get('Parent', '').replace('gene:', '')))
cur.executemany('INSERT INTO gddh13_gene VALUES (?,?,?,?,?,?)', genes)
cur.execute('DROP TABLE IF EXISTS gddh13_mrna')
cur.execute('CREATE TABLE gddh13_mrna (mrna_id TEXT, gene_id TEXT)')
cur.executemany('INSERT INTO gddh13_mrna VALUES (?,?)', mrna)
con.commit()
print('   genes=%d mrna=%d' % (len(genes), len(mrna)), flush=True)

# R1-03: frozen Europe PMC co-occurrence edges shipped with the package.
EDGES = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'literature_edges_v2.jsonl')
if os.path.exists(EDGES):
    import sys
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'etl'))
    from load_literature_edges import load as load_edges
    info = load_edges(DB, EDGES)
    print('== literature edges == rows=%d genes=%d pmids=%d sha256=%s' % (
        info['rows'], info['genes'], info['pmids'], info['sha256'][:16]), flush=True)
else:
    print('WARN literature edges file missing; DB will lack literature_edge', flush=True)

print('== indices ==', flush=True)
cur.execute('CREATE INDEX IF NOT EXISTS ix_gp_name ON gdr_germplasm(Name)')
cur.execute('CREATE INDEX IF NOT EXISTS ix_gp_cult ON gdr_germplasm(Cultivar)')
cur.execute('CREATE INDEX IF NOT EXISTS ix_mk_name ON gdr_marker("Marker Name")')
cur.execute('CREATE INDEX IF NOT EXISTS ix_mk_genome ON gdr_marker(Genome)')
cur.execute('CREATE INDEX IF NOT EXISTS ix_qtl_trait ON gdr_qtl("Trait Name")')
cur.execute('CREATE INDEX IF NOT EXISTS ix_qtl_org ON gdr_qtl(Organism)')
cur.execute('CREATE INDEX IF NOT EXISTS ix_gene_id ON gddh13_gene(gene_id)')
cur.execute('CREATE INDEX IF NOT EXISTS ix_gene_name ON gddh13_gene(name)')
cur.execute('CREATE INDEX IF NOT EXISTS ix_gene_chr ON gddh13_gene(chr)')
for t in genesys_files:
    cur.execute('CREATE INDEX IF NOT EXISTS ix_%s_acc ON "%s"(ACCENUMB)' % (t, t))
    cur.execute('CREATE INDEX IF NOT EXISTS ix_%s_name ON "%s"(ACCENAME)' % (t, t))
con.commit()
print('DONE', DB, flush=True)
con.close()
