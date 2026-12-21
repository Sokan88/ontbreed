"""Parser for the GDDH13-vs-SwissProt gene annotation workbook.

This is a name/description transfer from SwissProt best hits, not an apple
functional validation. Blank symbols and descriptions are preserved as blanks;
no GO or pathway claim is inferred.
"""
from __future__ import annotations

import re
from pathlib import Path

import openpyxl


def parse_gene_annot(conn, source, prefix, version):
    wb = openpyxl.load_workbook(source, read_only=True, data_only=True)
    ws = wb.active
    it = ws.iter_rows(values_only=True)
    next(it, None)
    rows = []
    blank = 0
    for r in it:
        if not r or r[0] is None or str(r[0]).strip() == '':
            blank += 1
            continue
        gid = str(r[0]).strip()
        full = str(r[3] or '').strip()
        raw_url = str(r[2] or '').strip()
        m = re.sub(r'^=HYPERLINK\("([^"]+)".*$', r'\1', raw_url)
        ev = str(r[14] or '').strip() if len(r) > 14 else ''
        ms = re.search(r'GN=([^\s]+)', full)
        sym = ms.group(1) if ms else ''
        desc = re.split(r'\s+OS=', full)[0].strip()
        rows.append((gid, sym, desc, m, ev))
    wb.close()
    if not rows:
        raise ValueError('no gene_annot rows in ' + str(source))
    conn.execute('CREATE TABLE "%sgene_annot" '
                 '(gene_id TEXT, symbol TEXT, description TEXT, match_url TEXT, evalue TEXT)' % prefix)
    conn.executemany('INSERT INTO "%sgene_annot" VALUES (?,?,?,?,?)' % prefix, rows)
    return {
        'tables': ['gene_annot'],
        'counts': {'gene_annot': len(rows)},
        'stats': {'blank_rows_skipped': blank,
                  'with_symbol': sum(1 for x in rows if x[1]),
                  'with_description': sum(1 for x in rows if x[2])},
        'semantic_status': 'homology_annotation_not_apple_functional_validation',
    }


def validate_gene_annot(conn, prefix, recipe):
    expected = (recipe.get('validation') or {}).get('expected_counts') or {}
    n = conn.execute('SELECT COUNT(*) FROM "%sgene_annot"' % prefix).fetchone()[0]
    checks = [{'check': 'gene_annot.count', 'value': n,
               'expected': expected.get('gene_annot'),
               'status': 'OK' if n > 0 else 'FAIL'}]
    if n <= 0:
        raise ValueError('empty gene_annot')
    if expected.get('gene_annot') is not None and n != expected['gene_annot']:
        raise ValueError('gene_annot count %d != expected %d' % (n, expected['gene_annot']))
    bad = conn.execute(
        'SELECT COUNT(*) FROM "%sgene_annot" WHERE TRIM(COALESCE(gene_id,""))=""' % prefix
    ).fetchone()[0]
    checks.append({'check': 'gene_annot.blank_gene_id', 'value': bad,
                   'status': 'OK' if bad == 0 else 'FAIL'})
    if bad:
        raise ValueError('gene_annot blank gene_id: %d' % bad)
    dup = conn.execute(
        'SELECT COUNT(*) FROM (SELECT gene_id FROM "%sgene_annot" GROUP BY gene_id HAVING COUNT(*)>1)' % prefix
    ).fetchone()[0]
    checks.append({'check': 'gene_annot.duplicate_gene_id', 'value': dup,
                   'status': 'OK' if dup == 0 else 'FAIL'})
    if dup:
        raise ValueError('gene_annot duplicate gene_id: %d' % dup)
    return {'status': 'OK', 'checks': checks,
            'semantic_status': 'homology_annotation_not_apple_functional_validation'}
