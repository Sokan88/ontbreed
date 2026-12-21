"""Real genotype bundle parser for the six GDR publication datasets.

Sources (all supplied by the user in one directory):
  Howard_2021_Horticulture_Research.xlsx       Genotype_B
  Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx  Genotypic Data
  Crump_frontiers_supplementary_phen_gen_data_v2.xlsx  Seedling / Combined
  mcl_template_genotype NIAB apple pop.xlsx    genotype_snp_wide_form
  tfGDR1048_FQ.xlsx                            Genotype_B (peach)

This parser preserves observed genotype calls and the documented dosage
convention. It does NOT invent genome positions: the GDR marker-coordinate
bridge is a separate resource, so all marker positions here are NULL and
resolved=0. Source-level n_markers_with_pos is therefore zero in this
standalone installation, not a reproduction of the production geometry.
"""
from __future__ import annotations

from pathlib import Path

import openpyxl

VER = 'GDR publication_datasets 2026 (Howard 2021 / Vanderzande 8K / Crump cherry / NIAB apple / peach FQ)'
VER_PEACH = 'GDR publication_datasets tfGDR1048_FQ (da Silva Linge 2021 peach fruit quality)'
DOSAGE = {'AA': 0, 'AB': 1, 'BA': 1, 'BB': 2}
CRUMP_META = {'rs_SNP_Name', 'Original_Array_Name', 'SNP_Name', 'Chromosome_Physical',
              'Position_Physical (bp)', 'Chromosome_Genetic', 'Position_Genetic (cM)',
              'Position_Geneteic (cM)', 'Cracking_reduced_included', 'Firmness_reduced_included'}
_PREFIX = ''


def _find(root, name):
    hits = sorted(Path(root).rglob(name)) if Path(root).is_dir() else []
    return hits[0] if hits else None


def _call(val):
    if val is None:
        return None, None
    s = str(val).strip().upper().replace(' ', '').replace('|', '')
    if s in ('', '-', '--'):
        return None, None
    if s in DOSAGE:
        return s, DOSAGE[s]
    if len(s) == 1 and s in 'ACGT':
        return s, None
    return None, None


def _dip(v):
    if v is None:
        return None
    s = str(v).strip().upper()
    if s in ('', '-', '--', 'NA', 'NAN'):
        return None
    if '|' in s:
        parts = [p.strip() for p in s.split('|') if p.strip()]
    elif '/' in s:
        parts = [p.strip() for p in s.split('/') if p.strip()]
    elif len(s) == 2:
        parts = [s[0], s[1]]
    elif len(s) == 1:
        parts = [s]
    else:
        return None
    parts = [p for p in parts if p and len(p) <= 8]
    if not parts:
        return None
    return tuple(sorted(parts))


def _to_int(x):
    try:
        s = str(x).strip() if x is not None else ''
        return int(float(s)) if s else None
    except (TypeError, ValueError):
        return None


class _Buf:
    def __init__(self, conn, table, batch=50000):
        self.conn = conn
        self.table = table
        self.batch = batch
        self.rows = []
        self.total = 0

    def add(self, row):
        self.rows.append(row)
        if len(self.rows) >= self.batch:
            self.flush()

    def flush(self):
        if self.rows:
            self.conn.executemany(
                'INSERT INTO "%s%s" VALUES (?,?,?,?,?)' % (_PREFIX, self.table), self.rows)
            self.total += len(self.rows)
            self.rows = []


def _insert_marker(conn, prefix, mid, dataset, raw):
    conn.execute('INSERT INTO "%sgenotype_marker"(marker_id,dataset,marker_name,gdr_name,landmark,pos_start,pos_stop,resolved) '
                 'VALUES (?,?,?,?,?,?,?,?)' % prefix,
                 (mid, dataset, str(raw).strip(), None, None, None, None, 0))


def _source(conn, prefix, dataset, species, file, sheet, nsamp, nmark, ncalls, nmapped, ver):
    conn.execute('INSERT INTO "%sgenotype_source" VALUES (?,?,?,?,?,?,?,?,?)' % prefix,
                 (dataset, species, file, sheet, nsamp, nmark, ncalls, nmapped, ver))


def _howard(conn, prefix, path, ctr):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb['Genotype_B']
    it = ws.iter_rows(values_only=True)
    header = next(it)
    hi = {h: i for i, h in enumerate(header) if h}
    sidx = hi.get('*stock_name')
    start = 4
    markers = list(header[start:])
    ds = 'howard2021_genotype_B'
    mids = []
    for m in markers:
        mids.append(ctr[0]); _insert_marker(conn, prefix, ctr[0], ds, m); ctr[0] += 1
    buf = _Buf(conn, 'genotype_call')
    nsamp = 0
    for row in it:
        if sidx is None or sidx >= len(row) or not row[sidx]:
            continue
        nsamp += 1
        sample = str(row[sidx]).strip()
        for j in range(len(markers)):
            k = start + j
            g, d = _call(row[k] if k < len(row) else None)
            if g is not None:
                buf.add((ds, mids[j], sample, g, d))
    buf.flush(); wb.close()
    _source(conn, prefix, ds, 'Malus x domestica', Path(path).name, 'Genotype_B',
            nsamp, len(markers), buf.total, 0, VER)
    return buf.total


def _vanderzande(conn, prefix, path, ctr):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    rows = list(wb['Genotypic Data'].iter_rows(values_only=True))
    wb.close()
    header = rows[1]
    markers = list(header[1:])
    ds = 'vanderzande_8k'
    mids = []
    for m in markers:
        mids.append(ctr[0]); _insert_marker(conn, prefix, ctr[0], ds, m); ctr[0] += 1
    buf = _Buf(conn, 'genotype_call')
    nsamp = 0
    for r in rows[2:]:
        if not r or not r[0]:
            continue
        nsamp += 1
        sample = str(r[0]).strip()
        for j in range(len(markers)):
            k = 1 + j
            g, d = _call(r[k] if k < len(r) else None)
            if g is not None:
                buf.add((ds, mids[j], sample, g, d))
    buf.flush()
    _source(conn, prefix, ds, 'Malus domestica', Path(path).name, 'Genotypic Data',
            nsamp, len(markers), buf.total, 0, VER)
    return buf.total


def _crump(conn, prefix, path, ctr, sheet, ds):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet]
    it = ws.iter_rows(values_only=True)
    header = next(it)
    hi = {h: i for i, h in enumerate(header) if h}
    sample_cols = [i for i, h in enumerate(header) if h and h not in CRUMP_META]
    i_snp = hi.get('SNP_Name') or hi.get('rs_SNP_Name')
    buf = _Buf(conn, 'genotype_call')
    nmark = 0
    for row in it:
        if i_snp is None or i_snp >= len(row) or not row[i_snp]:
            continue
        mid = ctr[0]; ctr[0] += 1; nmark += 1
        _insert_marker(conn, prefix, mid, ds, row[i_snp])
        for i in sample_cols:
            g, d = _call(row[i] if i < len(row) else None)
            if g is not None:
                buf.add((ds, mid, str(header[i]).strip(), g, d))
    buf.flush(); wb.close()
    _source(conn, prefix, ds, 'Prunus avium', Path(path).name, sheet,
            len(sample_cols), nmark, buf.total, 0, VER)
    return buf.total


def _niab(conn, prefix, path, ctr):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb['genotype_snp_wide_form']
    it = ws.iter_rows(values_only=True)
    header = next(it)
    hi = {h: i for i, h in enumerate(header) if h}
    sidx = hi.get('*stock_name', 1)
    start = 4
    markers = [str(h).lstrip('#') for h in header[start:]]
    ds = 'niab_apple'
    wb1 = openpyxl.load_workbook(path, read_only=True, data_only=True)
    it1 = wb1['genotype_snp_wide_form'].iter_rows(min_row=2, values_only=True)
    alleles = [set() for _ in range(len(markers))]
    for row in it1:
        for j in range(len(markers)):
            k = start + j
            g = _dip(row[k] if k < len(row) else None)
            if g:
                alleles[j].update(g)
    wb1.close()
    refalt = []
    for s in alleles:
        al = sorted(s)
        refalt.append((al[0], al[1]) if len(al) == 2 else ((al[0], al[0]) if len(al) == 1 else None))
    mids = []
    for m in markers:
        mids.append(ctr[0]); _insert_marker(conn, prefix, ctr[0], ds, m); ctr[0] += 1
    buf = _Buf(conn, 'genotype_call')
    nsamp = 0
    for row in it:
        if sidx >= len(row) or not row[sidx]:
            continue
        nsamp += 1
        sample = str(row[sidx]).strip()
        for j in range(len(markers)):
            k = start + j
            g = _dip(row[k] if k < len(row) else None)
            if not g:
                continue
            ra = refalt[j]
            if ra is None:
                dosage = None
            elif len(set(g)) == 1:
                dosage = 0 if g[0] == ra[0] else 2
            else:
                dosage = 1
            buf.add((ds, mids[j], sample, '/'.join(g), dosage))
    buf.flush(); wb.close()
    _source(conn, prefix, ds, 'Malus domestica', Path(path).name, 'genotype_snp_wide_form',
            nsamp, len(markers), buf.total, 0, VER)
    return buf.total


def _peach(conn, prefix, path, ctr):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    it = wb['Genotype_B'].iter_rows(values_only=True)
    h = next(it)
    i_stock = h.index('*stock_name')
    cols = [(j, str(name).strip()) for j, name in enumerate(h)
            if j > i_stock and isinstance(name, str) and name.startswith('SNP_')]
    ds = 'peach_fq_daSilvaLinge2021'
    mids = []
    for j, name in cols:
        mids.append(ctr[0]); _insert_marker(conn, prefix, ctr[0], ds, name); ctr[0] += 1
    buf = _Buf(conn, 'genotype_call')
    samples = set()
    for r in it:
        stock = r[i_stock] if i_stock < len(r) else None
        if not stock:
            continue
        sample = str(stock).strip(); samples.add(sample)
        for idx, (j, _) in enumerate(cols):
            g = r[j] if j < len(r) else None
            if g is None:
                continue
            gs = str(g).strip()
            d = DOSAGE.get(gs)
            if d is not None:
                buf.add((ds, mids[idx], sample, gs, d))
    buf.flush(); wb.close()
    _source(conn, prefix, ds, 'Prunus persica', Path(path).name, 'Genotype_B',
            len(samples), len(cols), buf.total, 0, VER_PEACH)
    return buf.total


def parse_genotype_bundle(conn, source, prefix, version):
    global _PREFIX
    _PREFIX = prefix
    root = Path(source)
    names = {
        'howard': 'Howard_2021_Horticulture_Research.xlsx',
        'vanderzande': 'Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx',
        'crump': 'Crump_frontiers_supplementary_phen_gen_data_v2.xlsx',
        'niab': 'mcl_template_genotype NIAB apple pop.xlsx',
        'peach': 'tfGDR1048_FQ.xlsx',
    }
    paths = {k: _find(root, n) for k, n in names.items()}
    missing = [k for k, p in paths.items() if not p]
    if missing:
        raise FileNotFoundError('genotype bundle missing: ' + ', '.join(missing))
    ddl = (
        'CREATE TABLE "%sgenotype_source" (dataset TEXT PRIMARY KEY, species TEXT, file TEXT, sheet TEXT, '
        'n_samples INTEGER, n_markers INTEGER, n_calls INTEGER, n_markers_with_pos INTEGER, source_version TEXT);'
        'CREATE TABLE "%sgenotype_marker" (marker_id INTEGER PRIMARY KEY, dataset TEXT NOT NULL, marker_name TEXT NOT NULL, '
        'gdr_name TEXT, landmark TEXT, pos_start INTEGER, pos_stop INTEGER, resolved INTEGER DEFAULT 0);'
        'CREATE TABLE "%sgenotype_call" (dataset TEXT NOT NULL, marker_id INTEGER NOT NULL, sample TEXT NOT NULL, '
        'genotype TEXT, dosage INTEGER);' % (prefix, prefix, prefix))
    for stmt in ddl.split(";"):
        if stmt.strip():conn.execute(stmt)
    ctr = [1]
    counts = {}
    counts['howard2021_genotype_B'] = _howard(conn, prefix, paths['howard'], ctr)
    counts['vanderzande_8k'] = _vanderzande(conn, prefix, paths['vanderzande'], ctr)
    counts['crump_seedling'] = _crump(conn, prefix, paths['crump'], ctr, "Genotypic Data - Seedling Pop'n", 'crump_seedling')
    counts['crump_combined'] = _crump(conn, prefix, paths['crump'], ctr, "Genotypic Data - Combined Pop'n", 'crump_combined')
    counts['niab_apple'] = _niab(conn, prefix, paths['niab'], ctr)
    counts['peach_fq_daSilvaLinge2021'] = _peach(conn, prefix, paths['peach'], ctr)
    return {
        'tables': ['genotype_source', 'genotype_marker', 'genotype_call'],
        'counts': {
            'genotype_source': conn.execute('SELECT COUNT(*) FROM "%sgenotype_source"' % prefix).fetchone()[0],
            'genotype_marker': conn.execute('SELECT COUNT(*) FROM "%sgenotype_marker"' % prefix).fetchone()[0],
            'genotype_call': conn.execute('SELECT COUNT(*) FROM "%sgenotype_call"' % prefix).fetchone()[0],
        },
        'stats': {'per_dataset_calls': counts,
                  'marker_positions': 'NOT_REPRODUCED; GDR marker coordinate bridge is a separate resource'},
        'semantic_status': 'observed_genotype_call_not_breeding_conclusion; marker_positions_null',
    }


def validate_genotype_bundle(conn, prefix, recipe):
    expected = (recipe.get('validation') or {}).get('expected_counts') or {}
    checks = []
    for table in ('genotype_source', 'genotype_marker', 'genotype_call'):
        n = conn.execute('SELECT COUNT(*) FROM "%s%s"' % (prefix, table)).fetchone()[0]
        exp = expected.get(table)
        checks.append({'check': table + '.count', 'value': n, 'expected': exp,
                       'status': 'OK' if (n > 0 and (exp is None or n == exp)) else 'FAIL'})
        if n <= 0 or (exp is not None and n != exp):
            raise ValueError('%s count %s != expected %s' % (table, n, exp))
    bad = conn.execute('SELECT COUNT(*) FROM "%sgenotype_call" WHERE TRIM(COALESCE(sample,""))=""' % prefix).fetchone()[0]
    checks.append({'check': 'genotype_call.blank_sample', 'value': bad, 'status': 'OK' if bad == 0 else 'FAIL'})
    if bad:
        raise ValueError('genotype_call blank sample: %d' % bad)
    return {'status': 'OK', 'checks': checks,
            'semantic_status': 'observed_genotype_call_not_breeding_conclusion; marker_positions_null'}
