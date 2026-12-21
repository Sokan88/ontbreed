"""Real expression parsers for the two local, independently sourced datasets.

- SRR3384922: salmon TPM against GDDH13 v1.1 mRNA (normalized abundance, not
  raw counts). One sample, one file.
- GSE345841: GEO featureCounts raw counts for 21 libraries, converted to CPM
  (library-size normalized; not TPM because no gene lengths are applied).

The parser accepts a directory containing both files, or one file at a time.
Values from the two protocols are not declared comparable; the dataset column
keeps them separate.
"""
from __future__ import annotations

import csv
import gzip
import math
from pathlib import Path


def _value(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return x


def _quant_file(conn, path, prefix, stats):
    sample = path.name[:-len('.quant.sf')]
    dataset = 'apple RNA-seq salmon/GDDH13 v1.1 (%s)' % sample
    rows = []
    with open(path, encoding='utf-8', errors='replace', newline='') as f:
        reader = csv.DictReader(f, delimiter='\t')
        for r in reader:
            gene = (r.get('Name') or '').strip()
            tpm = _value(r.get('TPM'))
            if not gene or tpm is None:
                stats['quant_bad_rows'] += 1
                continue
            rows.append((gene, sample, tpm, dataset))
    if not rows:
        raise ValueError('no salmon rows in ' + str(path))
    conn.executemany('INSERT INTO "%sexpression" VALUES (?,?,?,?)' % prefix, rows)
    stats['quant_samples'] += 1
    stats['quant_rows'] += len(rows)


def _gse_file(conn, path, prefix, stats):
    dataset = 'gse345841_cpm'
    with gzip.open(path, 'rt', encoding='utf-8', errors='replace', newline='') as f:
        reader = csv.reader(f, delimiter='\t')
        header = next(reader, None)
        if not header or len(header) < 2:
            raise ValueError('GSE345841 header missing sample columns')
        samples = [h.strip() for h in header[1:]]
        rows = []
        totals = [0.0] * len(samples)
        for raw in reader:
            if not raw:
                continue
            gene = (raw[0] or '').strip()
            if not gene:
                stats['gse_bad_rows'] += 1
                continue
            vals = []
            for j, x in enumerate(raw[1:1 + len(samples)]):
                v = _value(x)
                if v is None:
                    v = 0.0
                    stats['gse_missing_as_zero'] += 1
                vals.append(v)
                totals[j] += v
            rows.append((gene, vals))
        pending = []
        for gene, vals in rows:
            for j, sample in enumerate(samples):
                if totals[j] <= 0:
                    continue
                pending.append((gene, sample, round(vals[j] / totals[j] * 1e6, 4), dataset))
                if len(pending) >= 50000:
                    conn.executemany('INSERT INTO "%sexpression" VALUES (?,?,?,?)' % prefix, pending)
                    pending = []
        if pending:
            conn.executemany('INSERT INTO "%sexpression" VALUES (?,?,?,?)' % prefix, pending)
        stats['gse_samples'] += len(samples)
        stats['gse_genes'] += len(rows)
        stats['gse_rows'] += len(rows) * len(samples)
        stats['sample_totals'] = {samples[j]: round(totals[j], 3)
                                  for j in range(min(3, len(samples)))}


def parse_expression(conn, source, prefix, version):
    p = Path(source)
    files = []
    if p.is_dir():
        files = sorted([x for x in p.iterdir() if x.is_file() and
                        (x.name.endswith('.quant.sf') or x.name.endswith('featureCounts_raw_counts_21libraries.tsv.gz'))])
    else:
        files = [p]
    if not files:
        raise ValueError('no expression files found in ' + str(p))
    conn.execute('CREATE TABLE "%sexpression" '
                 '(gene_id TEXT, sample TEXT, value REAL, dataset TEXT)' % prefix)
    stats = {'quant_samples': 0, 'quant_rows': 0, 'quant_bad_rows': 0,
             'gse_samples': 0, 'gse_genes': 0, 'gse_rows': 0, 'gse_bad_rows': 0,
             'gse_missing_as_zero': 0}
    for f in files:
        if f.name.endswith('.quant.sf'):
            _quant_file(conn, f, prefix, stats)
        elif f.name.endswith('.tsv.gz'):
            _gse_file(conn, f, prefix, stats)
    n = conn.execute('SELECT COUNT(*) FROM "%sexpression"' % prefix).fetchone()[0]
    if n <= 0:
        raise ValueError('empty expression staging')
    return {
        'tables': ['expression'],
        'counts': {'expression': n},
        'stats': stats,
        'semantic_status': 'observed_abundance_not_expression_conclusion',
        'comparability': 'salmon TPM and featureCounts CPM are not declared directly comparable',
    }


def validate_expression(conn, prefix, recipe):
    expected = (recipe.get('validation') or {}).get('expected_counts') or {}
    n = conn.execute('SELECT COUNT(*) FROM "%sexpression"' % prefix).fetchone()[0]
    checks = [{'check': 'expression.count', 'value': n,
               'expected': expected.get('expression'),
               'status': 'OK' if n > 0 else 'FAIL'}]
    if n <= 0:
        raise ValueError('empty expression')
    if expected.get('expression') is not None and n != expected['expression']:
        raise ValueError('expression count %d != expected %d' % (n, expected['expression']))
    bad = conn.execute(
        'SELECT COUNT(*) FROM "%sexpression" WHERE TRIM(COALESCE(gene_id,""))="" '
        'OR TRIM(COALESCE(sample,""))="" OR value IS NULL OR value<0' % prefix
    ).fetchone()[0]
    checks.append({'check': 'expression.blank_or_negative', 'value': bad,
                   'status': 'OK' if bad == 0 else 'FAIL'})
    if bad:
        raise ValueError('expression blank/negative rows: %d' % bad)
    dup = conn.execute(
        'SELECT COUNT(*) FROM (SELECT gene_id,sample,dataset FROM "%sexpression" '
        'GROUP BY gene_id,sample,dataset HAVING COUNT(*)>1)' % prefix
    ).fetchone()[0]
    checks.append({'check': 'expression.duplicate_key', 'value': dup,
                   'status': 'OK' if dup == 0 else 'FAIL'})
    if dup:
        raise ValueError('expression duplicate gene/sample/dataset: %d' % dup)
    datasets = conn.execute('SELECT dataset,COUNT(*),COUNT(DISTINCT sample) FROM "%sexpression" GROUP BY dataset ORDER BY dataset' % prefix).fetchall()
    checks.append({'check': 'expression.datasets', 'value': datasets, 'status': 'OK'})
    return {'status': 'OK', 'checks': checks,
            'semantic_status': 'observed_abundance_not_expression_conclusion',
            'datasets': [{'dataset': d, 'rows': c, 'samples': s} for d, c, s in datasets]}
