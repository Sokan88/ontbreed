"""Real phenotype/pedigree parsers for the five local publication datasets.

The parser consumes a directory containing the six independently obtained
source workbooks/TSV. It does not synthesize values and does not merge taxa or
claim that same-named accessions are identical. Counts reproduce the existing
production tables exactly for this source snapshot:

- Vanderzande apple architecture: 23,568 observations
- Peach-Fruit_Quality da Silva Linge 2021: 13,334 observations
- NIAB apple MPP canker QTL: 3,019 observations + 493 pedigree rows
- Crump sweet cherry: 1,451 observations
- REFPOP per-genotype OOF y: 518 observations
- Howard 2021 apple stock list: 502 pedigree rows

Total phenotype 41,890; pedigree 995. These are observations/records, not
genetic estimates or complete pedigrees.
"""
from __future__ import annotations

import csv
import math
import re
from pathlib import Path

import openpyxl

SRC_VANDERZANDE = 'GDR publication_datasets: Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx (apple tree architecture)'
SRC_CRUMP = 'GDR publication_datasets: Crump_frontiers_supplementary_phen_gen_data_v2.xlsx (sweet cherry cracking/firmness)'
SRC_HOWARD = 'GDR publication_datasets: Howard_2021_Horticulture_Research.xlsx (apple pedigree stock list, Howard et al. 2021)'
SRC_NIAB = 'GDR publication_datasets: NIAB apple MPP canker QTL (map(qtl)_data_template NIAB V2.xlsx)'
SRC_PEACH = 'GDR publication_datasets: Peach-Fruit_Quality da Silva Linge 2021 (tfGDR1048_FQ.xlsx)'
SRC_REFPOP = 'apple REFPOP 480K panel (case-study upstream snapshot P8_OOF_PREDICTIONS_v1.tsv; y=per-genotype observed)'
METHOD_NIAB = 'NIAB apple MPP genotype BLUP (canker disease resistance); not single-tree replicate'
METHOD_REFPOP = 'REFPOP natural panel per-genotype observed (OOF label y; BLUP/best estimate, not single-fruit replicate); units unverified per source paper'


def _num(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        x = float(v)
    else:
        s = str(v).strip()
        if s == '' or s.upper() in ('NA', 'N/A', 'NAN', 'NULL', '-'):
            return None
        try:
            x = float(s)
        except ValueError:
            return None
    return x if math.isfinite(x) else None


def _text(v):
    return str(v).strip() if v is not None and str(v).strip() else None


def _col(header):
    return {str(name).strip(): i for i, name in enumerate(header) if name is not None and str(name).strip()}


def _insert_pheno(conn, prefix, rows):
    if rows:
        conn.executemany(
            'INSERT INTO "%sphenotype" VALUES (?,?,?,?,?,?,?,?,?,?)' % prefix, rows
        )


def _insert_pedigree(conn, prefix, rows):
    if rows:
        conn.executemany(
            'INSERT INTO "%spedigree" VALUES (?,?,?,?,?,?)' % prefix, rows
        )


def _vanderzande(path, stats):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb['Year 1 + Year 2 Phenotypic data']
    it = ws.iter_rows(values_only=True)
    header = next(it)
    col = _col(header)
    meta = {'Accession', 'Tree', 'Year', 'Treatment'}
    traits = [h for h in header if h is not None and str(h).strip() and str(h).strip() not in meta]
    rows = []
    for r in it:
        acc = _text(r[col['Accession']]) if col.get('Accession') is not None and col['Accession'] < len(r) else None
        if not acc:
            continue
        year = _num(r[col['Year']]) if col.get('Year') is not None and col['Year'] < len(r) else None
        treat = _text(r[col['Treatment']]) if col.get('Treatment') is not None and col['Treatment'] < len(r) else None
        rep = _text(r[col['Tree']]) if col.get('Tree') is not None and col['Tree'] < len(r) else None
        for t in traits:
            j = col[str(t)]
            v = _num(r[j]) if j < len(r) else None
            if v is None:
                continue
            rows.append((acc, 'Malus domestica', str(t).strip(), v, None,
                         int(year) if year is not None else None, treat, rep,
                         'field observation (architecture phenotyping)', SRC_VANDERZANDE))
    wb.close()
    stats['vanderzande'] = len(rows)
    return rows


def _crump(path, stats):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb['Phenotypic data']
    it = ws.iter_rows(values_only=True)
    header = next(it)
    col = _col(header)
    meta = {'Individual', 'Parent 1', 'Parent 2'}
    rows = []
    for r in it:
        acc = _text(r[col['Individual']]) if col.get('Individual') is not None and col['Individual'] < len(r) else None
        if not acc:
            continue
        for h in header:
            if h is None or str(h).strip() in meta:
                continue
            j = col[str(h)]
            v = _num(r[j]) if j < len(r) else None
            if v is None:
                continue
            text = str(h).strip()
            m = re.match(r'^(.+?)_(\d{4})(?:\s*\((.+?)\))?$', text)
            if m:
                trait, year, unit = m.group(1).strip(), int(m.group(2)), m.group(3)
            else:
                trait = re.sub(r'\s*\(.+?\)\s*$', '', text).strip()
                mu = re.search(r'\((.+?)\)\s*$', text)
                unit = mu.group(1) if mu else None
                year = None
            rows.append((acc, 'Prunus avium', trait, v, unit, year, None, None,
                         'multi-year field phenotyping (cracking %, firmness g/mm)', SRC_CRUMP))
    wb.close()
    stats['crump'] = len(rows)
    return rows


def _peach(path, stats):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    units = {}
    ws = wb['Descriptor']
    it = ws.iter_rows(values_only=True)
    dh = next(it, ())
    dcol = _col(dh)
    i_code = dcol.get('*descriptor_name')
    i_unit = dcol.get('data_unit')
    for r in it:
        code = _text(r[i_code]) if i_code is not None and i_code < len(r) else None
        if code:
            units[code] = _text(r[i_unit]) if i_unit is not None and i_unit < len(r) else None
    ws = wb['Phenotype']
    it = ws.iter_rows(values_only=True)
    ph = next(it, ())
    pcol = _col(ph)
    val_cols = [(j, str(name).lstrip('#')) for j, name in enumerate(ph)
                if isinstance(name, str) and name.startswith('#')]
    i_stock = pcol.get('*stock_name')
    i_site = pcol.get('site_name')
    i_year = pcol.get('data_year')
    rows = []
    for r in it:
        stock = _text(r[i_stock]) if i_stock is not None and i_stock < len(r) else None
        if not stock:
            continue
        site = _text(r[i_site]) if i_site is not None and i_site < len(r) else None
        year = _num(r[i_year]) if i_year is not None and i_year < len(r) else None
        for j, code in val_cols:
            v = _num(r[j]) if j < len(r) else None
            if v is None:
                continue
            rows.append((stock, 'Prunus persica', code, v, units.get(code),
                         int(year) if year is not None else None,
                         site, None, 'GDR peach fruit-quality descriptor', SRC_PEACH))
    wb.close()
    stats['peach'] = len(rows)
    return rows


def _niab(path, stats):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb['QTL_Trait_Data']
    it = ws.iter_rows(min_row=2, values_only=True)
    ph = []
    for r in it:
        L = len(r)
        stock = _text(r[1]) if L > 1 else None
        desc = _text(r[4]) if L > 4 else None
        site = _text(r[6]) if L > 6 else None
        v = _num(r[7]) if L > 7 else None
        if not stock or not desc or v is None:
            continue
        ph.append((stock, 'Malus domestica', desc.lstrip('.').strip(), v, None, None,
                   site, None, METHOD_NIAB, SRC_NIAB))
    ws = wb['Stock']
    it = ws.iter_rows(min_row=2, values_only=True)
    ped = []
    for r in it:
        L = len(r)
        stock = _text(r[0]) if L > 0 else None
        if not stock:
            continue
        genus = _text(r[2]) if L > 2 else None
        species = _text(r[3]) if L > 3 else None
        maternal = _text(r[9]) if L > 9 else None
        paternal = _text(r[8]) if L > 8 else None
        ped.append((stock, genus or 'Malus', species or 'domestica', maternal, paternal, SRC_NIAB))
    wb.close()
    stats['niab_phenotype'] = len(ph)
    stats['niab_pedigree'] = len(ped)
    return ph, ped


def _howard(path, stats):
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb['stock']
    it = ws.iter_rows(values_only=True)
    header = next(it, ())
    col = _col(header)
    rows = []
    for r in it:
        acc = _text(r[col['stock_name']]) if col.get('stock_name') is not None and col['stock_name'] < len(r) else None
        if not acc:
            continue
        def cell(name):
            j = col.get(name)
            return _text(r[j]) if j is not None and j < len(r) else None
        rows.append((acc, cell('genus'), cell('species'), cell('maternal_parent'),
                     cell('paternal_parent'), SRC_HOWARD))
    wb.close()
    stats['howard_pedigree'] = len(rows)
    return rows


def _refpop(path, stats):
    by_key = {}
    inconsistent = 0
    with open(path, encoding='utf-8', errors='replace', newline='') as f:
        for r in csv.DictReader(f, delimiter='\t'):
            g, t, y = _text(r.get('genotype')), _text(r.get('trait')), _text(r.get('y'))
            if not g or not t or y in (None, '', 'NA', 'nan'):
                continue
            v = _num(y)
            if v is None:
                continue
            key = (g, t)
            if key in by_key and by_key[key] != v:
                inconsistent += 1
            by_key[key] = v
    rows = [(g, 'Malus domestica', t, v, None, None, None, None, METHOD_REFPOP, SRC_REFPOP)
            for (g, t), v in sorted(by_key.items())]
    stats['refpop'] = len(rows)
    stats['refpop_inconsistent_y_keys'] = inconsistent
    return rows


def parse_phenotype(conn, source, prefix, version):
    p = Path(source)
    if not p.is_dir():
        raise ValueError('phenotype source must be a directory with six files')
    required = {
        'vanderzande': 'Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx',
        'crump': 'Crump_frontiers_supplementary_phen_gen_data_v2.xlsx',
        'peach': 'tfGDR1048_FQ.xlsx',
        'niab': 'map(qtl)_data_template NIAB V2.xlsx',
        'howard': 'Howard_2021_Horticulture_Research.xlsx',
        'refpop': 'P8_OOF_PREDICTIONS_v1.tsv',
    }
    paths = {}
    for key, name in required.items():
        matches = [x for x in p.iterdir() if x.is_file() and x.name == name]
        if not matches:
            # allow the probe/ and refpop/ subdirectories used by the original source layout
            matches = [x for x in p.rglob(name) if x.is_file()]
        if not matches:
            raise ValueError('missing phenotype source: ' + name)
        paths[key] = matches[0]
    stats = {}
    conn.execute('CREATE TABLE "%sphenotype" ('
                 'accession TEXT NOT NULL, species TEXT, trait TEXT NOT NULL, value REAL, '
                 'unit TEXT, year INTEGER, treatment TEXT, replicate TEXT, method TEXT, source TEXT NOT NULL)'
                 % prefix)
    conn.execute('CREATE TABLE "%spedigree" ('
                 'accession TEXT NOT NULL, genus TEXT, species TEXT, maternal_parent TEXT, '
                 'paternal_parent TEXT, source TEXT NOT NULL)' % prefix)
    pheno = []
    pheno += _vanderzande(paths['vanderzande'], stats)
    pheno += _crump(paths['crump'], stats)
    pheno += _peach(paths['peach'], stats)
    niab_ph, niab_ped = _niab(paths['niab'], stats)
    pheno += niab_ph
    pheno += _refpop(paths['refpop'], stats)
    # The production table has a natural key; duplicate source keys are
    # collapsed exactly as the original INSERT OR IGNORE loader did.
    unique = []
    seen = {}
    duplicates = 0
    conflicts = 0
    for row in pheno:
        key = (row[0], row[1], row[2], row[5], row[6], row[7], row[9])
        # SQLite's UNIQUE treats NULL as distinct. Preserve rows where any
        # constrained field is NULL (e.g. NIAB site/replicate), exactly as the
        # production table does; collapse only fully-keyed duplicates.
        if any(v is None for v in key):
            unique.append(row)
            continue
        if key in seen:
            duplicates += 1
            if seen[key][3] != row[3]:
                conflicts += 1
            continue
        seen[key] = row
        unique.append(row)
    stats['phenotype_duplicates_skipped'] = duplicates
    stats['phenotype_conflicting_duplicates'] = conflicts
    pheno = unique
    _insert_pheno(conn, prefix, pheno)
    ped = []
    ped += _howard(paths['howard'], stats)
    ped += niab_ped
    _insert_pedigree(conn, prefix, ped)
    stats['phenotype_total'] = len(pheno)
    stats['pedigree_total'] = len(ped)
    return {
        'tables': ['phenotype', 'pedigree'],
        'counts': {'phenotype': len(pheno), 'pedigree': len(ped)},
        'stats': stats,
        'semantic_status': 'phenotypic_observation_and_pedigree_record_not_causal_or_complete',
        'note': 'taxa and accession vocabularies remain separate; no cross-dataset numeric comparison declared',
    }


def validate_phenotype(conn, prefix, recipe):
    expected = (recipe.get('validation') or {}).get('expected_counts') or {}
    nph = conn.execute('SELECT COUNT(*) FROM "%sphenotype"' % prefix).fetchone()[0]
    nped = conn.execute('SELECT COUNT(*) FROM "%spedigree"' % prefix).fetchone()[0]
    checks = [
        {'check': 'phenotype.count', 'value': nph, 'expected': expected.get('phenotype'),
         'status': 'OK' if nph > 0 else 'FAIL'},
        {'check': 'pedigree.count', 'value': nped, 'expected': expected.get('pedigree'),
         'status': 'OK' if nped > 0 else 'FAIL'},
    ]
    if nph <= 0 or nped <= 0:
        raise ValueError('empty phenotype or pedigree')
    for key, actual in (('phenotype', nph), ('pedigree', nped)):
        if expected.get(key) is not None and actual != expected[key]:
            raise ValueError('%s count %d != expected %d' % (key, actual, expected[key]))
    bad_ph = conn.execute(
        'SELECT COUNT(*) FROM "%sphenotype" WHERE TRIM(COALESCE(accession,""))="" '
        'OR TRIM(COALESCE(trait,""))="" OR value IS NULL' % prefix
    ).fetchone()[0]
    bad_ped = conn.execute(
        'SELECT COUNT(*) FROM "%spedigree" WHERE TRIM(COALESCE(accession,""))=""' % prefix
    ).fetchone()[0]
    checks.append({'check': 'phenotype.blank_identity_or_value', 'value': bad_ph,
                   'status': 'OK' if bad_ph == 0 else 'FAIL'})
    checks.append({'check': 'pedigree.blank_accession', 'value': bad_ped,
                   'status': 'OK' if bad_ped == 0 else 'FAIL'})
    if bad_ph or bad_ped:
        raise ValueError('blank phenotype/pedigree identity: %d/%d' % (bad_ph, bad_ped))
    dup_ped = conn.execute(
        'SELECT COUNT(*) FROM (SELECT accession,source FROM "%spedigree" '
        'GROUP BY accession,source HAVING COUNT(*)>1)' % prefix
    ).fetchone()[0]
    checks.append({'check': 'pedigree.duplicate_accession_source', 'value': dup_ped,
                   'status': 'OK' if dup_ped == 0 else 'FAIL'})
    if dup_ped:
        raise ValueError('pedigree duplicate accession+source: %d' % dup_ped)
    groups = conn.execute(
        'SELECT source,COUNT(*),COUNT(DISTINCT accession),COUNT(DISTINCT species) '
        'FROM "%sphenotype" GROUP BY source ORDER BY source' % prefix
    ).fetchall()
    checks.append({'check': 'phenotype.sources', 'value': groups, 'status': 'OK'})
    return {'status': 'OK', 'checks': checks,
            'semantic_status': 'phenotypic_observation_and_pedigree_record_not_causal_or_complete',
            'sources': [{'source': s, 'rows': c, 'accessions': a, 'species': sp}
                        for s, c, a, sp in groups]}
