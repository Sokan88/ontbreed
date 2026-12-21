#!/usr/bin/env python3
"""Verify a locally built database against the reference counts.

Usage:
  python scripts/verify_db.py [--db path] [--strict]

Prints a table of row counts vs reference, flags missing tables and big
deviations. Exit code 1 in --strict mode if any required table is missing or
deviates by more than 20%.
"""
import argparse
import os
import sqlite3
import sys

REFERENCE = {
    'gddh13_gene': 52741,
    'gddh13_mrna': 45116,
    'gene_annot': 33928,
    'gene_annot_transferred': 103287,
    'gene_domain': 213479,
    'ipr_go': 8370,
    'gene_kegg': 49557,
    'kegg_pathway': 410,
    'transcript_structure': 52741,
    'gene_exon': 234986,
    'gdr_qtl': 32656,
    'gdr_marker': 292269,
    'gdr_germplasm': 45974,
    'genesys_malus': 45086,
    'ortholog': 34435,
    'ensembl_bridge': 23538,
    'protein_interaction': 246495,
    'phenotype': 41890,
    'pedigree': 995,
    'literature_source': 489,
    'literature_doc': 424,
    'literature_edge': 1734,
    'literature_fulltext': 297,
    'trait_term': 53,
    'expression': 1022781,
    'genotype_call': 12249048,
}

OPTIONAL = {'gene_kegg', 'kegg_pathway'}  # KEGG: academic-use terms, never redistributed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=os.environ.get('ONTBREED_DB', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'ontbreed.sqlite')))
    ap.add_argument('--strict', action='store_true')
    args = ap.parse_args()
    if not os.path.exists(args.db):
        sys.exit('DB not found: ' + args.db)

    con = sqlite3.connect(args.db)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    bad = 0
    print('%-26s %12s %12s %8s' % ('table', 'actual', 'reference', 'delta'))
    for t, ref in sorted(REFERENCE.items(), key=lambda kv: -kv[1]):
        if t not in tables:
            mark = 'MISSING' if t not in OPTIONAL else 'skipped(KEGG)'
            print('%-26s %12s %12d %8s' % (t, '-', ref, mark))
            if t not in OPTIONAL:
                bad += 1
            continue
        n = con.execute('SELECT COUNT(*) FROM "%s"' % t).fetchone()[0]
        if t in OPTIONAL and n == 0:
            print('%-26s %12d %12d %8s' % (t, n, ref, 'skipped(KEGG)'))
            continue
        pct = (n - ref) / ref * 100 if ref else 0
        print('%-26s %12d %12d %+7.1f%%' % (t, n, ref, pct))
        if abs(pct) > 20:
            bad += 1
    try:
        v = con.execute('SELECT MAX(version) FROM etl_stamp').fetchone()[0]
        print('etl_stamp max version:', v)
    except Exception:
        print('etl_stamp: absent (schema not applied)')
    print('problem tables:', bad)
    if args.strict and bad:
        sys.exit(1)


if __name__ == '__main__':
    main()
