"""Real ortholog/Ensembl bridge parser.

Input is a directory containing:
  - GDDH13_v1.1_gene_models_20170612.gff3.gz
  - ensembl_mdgolden_genes.tsv
  - ensembl_mdgolden_homologs.tsv
  - tair.gaf.gz (optional; when present, also builds gene_annot_transferred)

The transferred GO table is an orthology-based inference from the TAIR GAF,
not apple experimental evidence; it is kept separate from native annotation.

The Ensembl apple gene IDs and GDR GDDH13 gene IDs are different number
spaces; this parser recreates the coordinate-overlap bridge from the GDR
GFF3 gene features and then maps Ensembl Compara homology rows back to the
local GDDH13 gene ID.

Semantics: coordinate overlap is a mapping aid, not identity; homology is
not functional identity. No annotation transfer is performed here.
"""
from __future__ import annotations

import csv
import gzip
from pathlib import Path

VER_BRIDGE = ('EnsemblPlants BioMart jun2026 rel63 coordinate bridge '
              '(GDR GDDH13 v1.1 <-> ASM211411v1)')
VER_ORTHO = 'EnsemblPlants Compara via BioMart jun2026 rel63'
SPECIES = {
    'Prunus persica': {
        'id': 'Prunus persica gene stable ID',
        'type': 'Prunus persica homology type',
        'perc': '%id. target Prunus persica gene identical to query gene',
    },
    'Arabidopsis thaliana': {
        'id': 'Arabidopsis thaliana gene stable ID',
        'type': 'Arabidopsis thaliana homology type',
        'perc': '%id. target Arabidopsis thaliana gene identical to query gene',
    },
}
GFF_NAME = 'GDDH13_v1.1_gene_models_20170612.gff3.gz'
GENES_NAME = 'ensembl_mdgolden_genes.tsv'
HOMOLOGS_NAME = 'ensembl_mdgolden_homologs.tsv'
TAIR_NAME = 'tair.gaf.gz'


def _nchrom(c):
    c = str(c).replace('Chr', '').replace('chr', '')
    return c.lstrip('0') or '0'


def _find_one(root, name):
    hits = sorted(Path(root).rglob(name)) if Path(root).is_dir() else []
    return hits[0] if hits else None


def _gene_rows(gff_path):
    rows = {}
    with gzip.open(gff_path, 'rt', encoding='utf-8', errors='replace') as fh:
        for line in fh:
            if not line or line.startswith('#'):
                continue
            f = line.rstrip('\n').split('\t')
            if len(f) < 9 or f[2] != 'gene':
                continue
            attr = f[8]
            gid = ''
            for part in attr.split(';'):
                if part.startswith('ID=gene:'):
                    gid = part[len('ID=gene:'):]
                    break
            if not gid:
                continue
            if gid not in rows:
                rows[gid] = (f[0], int(f[3]), int(f[4]))
    return rows


def parse_ortholog_bundle(conn, source, prefix, version):
    root = Path(source)
    gff = _find_one(root, GFF_NAME)
    genes = _find_one(root, GENES_NAME)
    hom = _find_one(root, HOMOLOGS_NAME)
    tair = _find_one(root, TAIR_NAME)
    if not (gff and genes and hom):
        missing = [n for n, p in ((GFF_NAME, gff), (GENES_NAME, genes), (HOMOLOGS_NAME, hom)) if not p]
        raise FileNotFoundError('ortholog bundle missing: ' + ', '.join(missing))

    ens = {}
    with open(genes, encoding='utf-8') as fh:
        rd = csv.reader(fh, delimiter='\t')
        next(rd, None)
        for row in rd:
            if len(row) < 4 or not row[2].isdigit() or not row[3].isdigit():
                continue
            ens.setdefault(_nchrom(row[1]), []).append((int(row[2]), int(row[3]), str(row[0])))
    for v in ens.values():
        v.sort()

    local = _gene_rows(gff)
    conn.execute('CREATE TABLE "%sensembl_bridge" '
                 '(gene_id TEXT NOT NULL, ensembl_gene_id TEXT NOT NULL, overlap_bp INTEGER, '
                 'n_candidates INTEGER, mapping_type TEXT NOT NULL DEFAULT \'coordinate_overlap\', '
                 'source_version TEXT NOT NULL)' % prefix)
    conn.execute('CREATE TABLE "%sortholog" '
                 '(gene_id TEXT NOT NULL, species TEXT, ortholog_id TEXT NOT NULL, '
                 'type TEXT NOT NULL DEFAULT \'ortholog\', score REAL, source_version TEXT NOT NULL)' % prefix)
    conn.execute('CREATE TABLE "%sgene_annot_transferred" '
                 '(gene_id TEXT, go_id TEXT, source_species TEXT, source_gene TEXT, '
                 'method TEXT, source_version TEXT)' % prefix)

    bridge = {}
    n1 = nmulti = nzero = 0
    for local_id, (chrom, start, end) in local.items():
        cands = []
        for a, b, gid in ens.get(_nchrom(chrom), []):
            if b < start:
                continue
            if a > end:
                break
            ov = min(b, end) - max(a, start)
            if ov > 0:
                cands.append((ov, gid))
        if not cands:
            nzero += 1
            continue
        cands.sort(reverse=True)
        best_ov, best_gid = cands[0]
        if len(cands) == 1:
            n1 += 1
        else:
            nmulti += 1
        conn.execute('INSERT INTO "%sensembl_bridge" VALUES (?,?,?,?,?,?)' % prefix,
                     (local_id, best_gid, best_ov, len(cands), 'coordinate_overlap', VER_BRIDGE))
        bridge[best_gid] = local_id

    seen = set()
    n_ortho = 0
    at_by_local = {}
    with open(hom, encoding='utf-8') as fh:
        rd = csv.reader(fh, delimiter='\t')
        header = next(rd, [])
        idx = {name: i for i, name in enumerate(header)}
        for row in rd:
            if len(row) < len(header):
                continue
            src = row[idx['Gene stable ID']]
            local_id = bridge.get(src)
            if not local_id:
                continue
            for sp, cols in SPECIES.items():
                if cols['id'] not in idx:
                    continue
                tgt = row[idx[cols['id']]]
                if not tgt:
                    continue
                otype = row[idx[cols['type']]] if cols['type'] in idx else ''
                perc = row[idx[cols['perc']]] if cols['perc'] in idx else ''
                k = (local_id, sp, tgt)
                if k in seen:
                    continue
                seen.add(k)
                try:
                    score = float(perc) if perc else None
                except ValueError:
                    score = None
                conn.execute('INSERT INTO "%sortholog" VALUES (?,?,?,?,?,?)' % prefix,
                             (local_id, sp, tgt, otype or 'ortholog', score, VER_ORTHO))
                if sp == 'Arabidopsis thaliana':
                    at_by_local.setdefault(local_id, set()).add(tgt)
                n_ortho += 1

    transferred = 0
    if tair:
        at2go = {}
        with gzip.open(tair, 'rt', encoding='utf-8', errors='replace') as fh:
            for line in fh:
                if not line or line.startswith('!'):
                    continue
                f = line.rstrip('\n').split('\t')
                if len(f) < 5:
                    continue
                gid = f[1].strip()
                qual = f[3] if len(f) > 3 else ''
                go = f[4].strip() if len(f) > 4 else ''
                if not gid or not go.startswith('GO:') or 'NOT' in qual.upper():
                    continue
                at2go.setdefault(gid, set()).add(go)
        for local_id, ats in at_by_local.items():
            for at in ats:
                for go in at2go.get(at, ()):
                    conn.execute('INSERT INTO "%sgene_annot_transferred" VALUES (?,?,?,?,?,?)' % prefix,
                                 (local_id, go, 'Arabidopsis thaliana', at,
                                  'ortholog_transfer_TAIR_GAF',
                                  'TAIR GAF (current.geneontology.org) + EnsemblPlants Compara ortholog (local)'))
                    transferred += 1

    return {
        'tables': ['ensembl_bridge', 'ortholog'] + (['gene_annot_transferred'] if tair else []),
        'counts': {
            'ensembl_bridge': conn.execute('SELECT COUNT(*) FROM "%sensembl_bridge"' % prefix).fetchone()[0],
            'ortholog': n_ortho,
            'gene_annot_transferred': transferred,
        },
        'stats': {'local_genes': len(local), 'ensembl_genes': sum(len(v) for v in ens.values()),
                  'bridge_one_candidate': n1, 'bridge_multi_candidate': nmulti,
                  'local_without_overlap': nzero},
        'semantic_status': 'coordinate_overlap_and_orthology_not_identity_or_function',
    }


def validate_ortholog_bundle(conn, prefix, recipe):
    expected = (recipe.get('validation') or {}).get('expected_counts') or {}
    checks = []
    for table in ('ensembl_bridge', 'ortholog', 'gene_annot_transferred'):
        n = conn.execute('SELECT COUNT(*) FROM "%s%s"' % (prefix, table)).fetchone()[0]
        exp = expected.get(table)
        if exp is None and table == 'gene_annot_transferred':
            continue
        checks.append({'check': table + '.count', 'value': n, 'expected': exp,
                       'status': 'OK' if (n > 0 and (exp is None or n == exp)) else 'FAIL'})
        if n <= 0 or (exp is not None and n != exp):
            raise ValueError('%s count %s != expected %s' % (table, n, exp))
    bad = conn.execute('SELECT COUNT(*) FROM "%sortholog" WHERE TRIM(COALESCE(gene_id,""))="" '
                       'OR TRIM(COALESCE(ortholog_id,""))=""' % prefix).fetchone()[0]
    checks.append({'check': 'ortholog.blank_key', 'value': bad, 'status': 'OK' if bad == 0 else 'FAIL'})
    if bad:
        raise ValueError('ortholog blank key: %d' % bad)
    return {'status': 'OK', 'checks': checks,
            'semantic_status': 'coordinate_overlap_and_orthology_not_identity_or_function'}
