import openpyxl, sqlite3, re, os

XLSX = os.environ.get('ONTBREED_SWISSPROT_XLSX', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'assets', 'raw', 'gdr', 'GDDH13_v1.1_vs_swissprot.xlsx'))
DB = os.environ.get('ONTBREED_DB', os.path.join(os.path.expanduser('~'), 'OntBreeding-user-data', 'databases', 'ontbreed.sqlite'))

wb = openpyxl.load_workbook(XLSX, read_only=True)
ws = wb.active
it = ws.iter_rows(values_only=True)
next(it)

conn = sqlite3.connect(DB)
c = conn.cursor()
c.execute('DROP TABLE IF EXISTS gene_annot')
c.execute('CREATE TABLE gene_annot(gene_id TEXT, symbol TEXT, description TEXT, match_url TEXT, evalue TEXT)')
rows = []
for r in it:
    if not r or r[0] is None:
        continue
    gid = str(r[0]).strip()
    full = str(r[3] or '').strip()
    m = re.sub(r'^=HYPERLINK\("([^"]+)".*$', r'\1', str(r[2] or '').strip())
    ev = str(r[14] or '').strip()
    sym = ''
    ms = re.search(r'GN=([^\s]+)', full)
    if ms:
        sym = ms.group(1)
    desc = re.split(r'\s+OS=', full)[0].strip()
    rows.append((gid, sym, desc, m, ev))
c.executemany('INSERT INTO gene_annot VALUES (?,?,?,?,?)', rows)
c.execute('CREATE INDEX idx_annot_gene ON gene_annot(gene_id)')
c.execute('CREATE INDEX idx_annot_sym ON gene_annot(symbol)')
c.execute('CREATE INDEX idx_annot_desc ON gene_annot(description)')
conn.commit()
print('gene_annot rows=%d  with_symbol=%d' % (len(rows), sum(1 for x in rows if x[1])))
for q in ['ALMT9', 'WRKY126', 'MDH5']:
    hit = c.execute("select gene_id,symbol,description from gene_annot where symbol like ? limit 3", ('%' + q + '%',)).fetchall()
    print(q, '=>', hit)
wb.close()
conn.close()
