#!/usr/bin/env python3
"""WP11 acceptance: real checks, not counts.

Every line is PASS/FAIL/UNVERIFIED. Nothing is marked PASS without running the
operation against the real database. Section 八 of the WP11 contract maps to
checks A/E/G here; clean-install and release checks are separate scripts.

Usage:
  python tests/wp11_acceptance.py [--db PATH] [--science PATH]
"""
import argparse
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

from engine.provider import Provider, default_paths, GDDH13_NAME  # noqa: E402
from engine.identity import Identity, material_from_genesys_row, material_from_phenotype_row  # noqa: E402
from engine.relations import Relations, parse_location  # noqa: E402
from engine.rules import Rules, UNKNOWN, SUPPORTED, CONFLICTED  # noqa: E402

RESULTS = []


def check(name, ok, detail, unverified=None):
    state = 'PASS' if ok else (unverified or 'FAIL')
    RESULTS.append({'check': name, 'state': state, 'detail': detail})
    print('%-4s %-38s %s' % (state, name, json.dumps(detail, ensure_ascii=False)[:220]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=None)
    ap.add_argument('--science', default=None)
    ap.add_argument('--workdir', default=os.path.join(tempfile.gettempdir(), 'wp11_accept'))
    a = ap.parse_args()

    db, sci, reg = default_paths(ROOT)
    db = a.db or db
    sci = a.science or os.path.join(a.workdir, 'science.sqlite')
    os.makedirs(a.workdir, exist_ok=True)
    if os.path.exists(sci):
        os.remove(sci)

    p = Provider(db, science_db=sci, registry_dir=reg)
    ident = Identity(sci)
    rel = Relations(sci)
    rules = Rules(p)

    before = (os.path.getsize(db), os.path.getmtime(db))

    # ---------------------------------------------------------------- A
    info = p.inspect(exact_counts=True)
    check('A1 provider.inspect on real DB',
          info['tables'] >= 35 and info['etl_stamp_max'] == 20,
          {'tables': info['tables'], 'stamp': info['etl_stamp_max'],
           'schema_sha256': info['schema_sha256'][:12]})

    # clean database must not invent anything
    empty = os.path.join(a.workdir, 'empty.sqlite')
    if os.path.exists(empty):
        os.remove(empty)
    c = sqlite3.connect(empty)
    c.execute('CREATE TABLE scratch(x)')
    c.commit()
    c.close()
    pe = Provider(empty, science_db=os.path.join(a.workdir, 'empty_science.sqlite'), registry_dir=reg)
    cov = pe.coverage('Gene')
    q = pe.query('Gene', 'MD01G1181700')
    cond = Rules(pe).phenotype_availability('domestica', 'acidity')
    check('A2 clean DB: coverage UNRESOLVED, evaluation UNKNOWN',
          cov['state'] == 'ABSENT' and q['state'] == 'UNRESOLVED' and cond['state'] == UNKNOWN,
          {'coverage': cov['state'], 'query': q['state'], 'rule_state': cond['state'],
           'rule_note': cond['note'][:80]})

    # ---------------------------------------------------------------- B
    auth = p.authorize('genesys_passport')
    refused = p.import_records('genesys_passport', [{'ACCENUMB': 'X'}])
    check('B1 unknown licence => DENIED and import REFUSED',
          auth['decision'] == 'DENIED' and refused['state'] == 'REFUSED',
          {'authorize': auth['decision'], 'import': refused['state']})

    con = p.con()
    row = con.execute('SELECT * FROM gdr_germplasm WHERE "Accession" IS NOT NULL '
                      'AND "Accession"<>"" LIMIT 1').fetchone()
    grass = {k: row[k] for k in row.keys()}
    con.close()
    imp = p.import_records('gdr_passport', [grass])
    check('B2 real germplasm row imports with deterministic digest',
          imp['state'] == 'IMPORTED' and len(imp['digest']) == 64,
          {'rows': imp['rows'], 'digest': imp['digest'][:12]})

    # ---------------------------------------------------------------- C
    con = p.con()
    g = con.execute('SELECT INSTCODE, ACCENUMB, ACCENAME, UUID FROM genesys_malus '
                    'WHERE ACCENUMB IS NOT NULL LIMIT 1').fetchone()
    genesys_row = {k: g[k] for k in g.keys()}
    ph = con.execute('SELECT * FROM phenotype WHERE species LIKE "%domestica%" LIMIT 1').fetchone()
    phen_row = {k: ph[k] for k in ph.keys()}
    con.close()
    mid = material_from_genesys_row(ident, genesys_row)
    spid = material_from_phenotype_row(ident, phen_row)
    got = ident.get(mid)
    check('C1 real accession becomes a typed material',
          got['state'] == 'RESOLVED' and got['kind'] == 'Accession',
          {'material': mid, 'kind': got['kind'], 'source_type': got['source_type']})

    cand = ident.name_candidate(spid, mid, phen_row.get('accession'))
    gate = ident.can_join_observation(spid, mid)
    check('C2 name match is only candidate_identity, join refused',
          cand['state'] == 'CANDIDATE' and gate['ok'] is False,
          {'link': cand['state'], 'ambiguity': cand['ambiguity'][:60], 'join': gate['ok']})

    lid = ident.link(spid, mid, 'sampled_from', state='CONFIRMED',
                     evidence={'test': 'mock_confirmation_to_exercise_gate'}, method='acceptance')
    gate2 = ident.can_join_observation(spid, mid)
    check('C3 confirmed sampled_from link authorises join (gate mechanics)',
          gate2['ok'] is True and gate2['kind'] == 'sampled_from',
          {'kind': gate2.get('kind'), 'evidence': 'mock, not a scientific claim'})

    # identity misuse must raise: a sample is not an accession
    raised = False
    try:
        ident.link(spid, spid, 'same_accession')
    except ValueError:
        raised = True
    check('C4 link-kind matrix rejects invalid pairs', raised,
          {'rule': 'same_accession only Accession<->Accession',
           'raised_on_PhenotypeSample_pair': raised})

    # ---------------------------------------------------------------- D
    con = p.con()
    cands = con.execute('SELECT rowid AS _rowid, * FROM gdr_qtl WHERE Genome LIKE "%GDDH13%" '
                        'AND Location LIKE "Chr%" LIMIT 400').fetchall()
    qtl = None
    gene_rows = []
    for q1 in cands:
        qd = {k: q1[k] for k in q1.keys()}
        loc = parse_location(qd['Location'])
        if not loc:
            continue
        rows = con.execute('SELECT * FROM gddh13_gene WHERE chr=? AND end>=? AND start<=? LIMIT 5',
                           (loc['chrom'], loc['start'], loc['stop'])).fetchall()
        if rows:
            qtl = qd
            gene_rows = [{k: r[k] for k in r.keys()} for r in rows]
            break
    peach = con.execute('SELECT rowid AS _rowid, * FROM gdr_qtl '
                        'WHERE Genome LIKE "%Prunus persica%" AND Location LIKE "%:%" LIMIT 1').fetchone()
    peach_row = {k: peach[k] for k in peach.keys()} if peach else None
    con.close()
    if not qtl:
        check('D1 same-assembly QTL yields positional candidates only', False, {},
              unverified='UNVERIFIED')

    stored = []
    for g_row in gene_rows:
        r = rel.gene_qtl_overlap(g_row, qtl)
        if r.get('overlaps'):
            stored.append(r)
    check('D1 same-assembly QTL yields positional candidates only',
          len(stored) > 0 and all('causal_gene' in rel.list()[0]['interpretation']['does_not_support']
                                  for _ in [0]),
          {'qtl': qtl.get('QTL/GWAS Label'), 'genes_in_interval': len(gene_rows),
           'relations_stored': len(stored),
           'does_not_support': rel.list()[0]['interpretation']['does_not_support'] if stored else None})

    if peach_row and gene_rows:
        mm = rel.gene_qtl_overlap(gene_rows[0], peach_row)
        check('D2 cross-assembly overlap is refused, not coerced',
              mm.get('refused') is True and mm.get('reason') == 'assembly_mismatch',
              {'reason': mm.get('reason'), 'qtl_assembly': peach_row.get('Genome', '')[:40]})

    nb = p.neighbors('Gene', gene_rows[0]['gene_id'], limit=30)
    kinds = {e['predicate'] for e in nb.get('edges', [])}
    check('D3 gene neighbours carry semantic status',
          'has_domain' in kinds and any('not_causal' in e['semantic_status']
                                        for e in nb['edges']),
          {'edges': nb['count'], 'predicates': sorted(kinds)})

    # ---------------------------------------------------------------- E
    con = p.con()
    m = con.execute('SELECT "Unique Name","Marker Name" FROM gdr_marker '
                    'WHERE Genome LIKE "%GDDH13%" LIMIT 1').fetchone()
    con.close()
    pos = rules.marker_positional_status(m['Marker Name'])
    util = rules.marker_selection_utility(m['Marker Name'])
    check('E1 marker: position SUPPORTED, selection utility UNKNOWN',
          pos['state'] == SUPPORTED and util['state'] == UNKNOWN and util['verified'],
          {'marker': m['Marker Name'], 'position': pos['state'], 'utility': util['state']})

    geno = rules.genotype_availability('domestica')
    check('E2 genotype availability is read from records',
          geno['state'] == SUPPORTED and geno['evidence'].get('markers_total', 0) > 1000,
          {'datasets': len(geno['evidence'].get('datasets', [])),
           'markers': geno['evidence'].get('markers_total')})

    verdict = rules.backcross_applicability('domestica', 'acidity', assembly='GDDH13',
                                            user_assertions={'target_population': 'planned'})
    check('E3 backcross verdict is data-evaluated and conditional',
          verdict['verdict'] in ('CONDITIONAL', 'INSUFFICIENT')
          and 'marker_selection_utility' in verdict['gaps']
          and 'a specific causal gene' in verdict['forbidden_statements']
          and verdict['conditions']['user:target_population']['verified'] is False,
          {'verdict': verdict['verdict'], 'gaps': verdict['gaps'],
           'phenotype': verdict['conditions']['phenotype_availability']['state'],
           'genetic': verdict['conditions']['genetic_evidence']['state']})

    # ---------------------------------------------------------------- G
    after = (os.path.getsize(db), os.path.getmtime(db))
    st = p.sidecar_stats()
    check('G1 production DB untouched; science sidecar holds new records',
          before == after and st['state'] == 'PRESENT'
          and st['tables'].get('scientific_relation', 0) > 0,
          {'db_unchanged': before == after, 'sidecar_tables': st['tables']})

    summary = {'pass': sum(1 for r in RESULTS if r['state'] == 'PASS'),
               'fail': sum(1 for r in RESULTS if r['state'] == 'FAIL'),
               'unverified': sum(1 for r in RESULTS if r['state'] == 'UNVERIFIED')}
    print('\nsummary', json.dumps(summary))
    with open(os.path.join(a.workdir, 'wp11_acceptance.json'), 'w', encoding='utf-8') as f:
        json.dump({'results': RESULTS, 'summary': summary}, f, ensure_ascii=False, indent=1)
    return 0 if summary['fail'] == 0 else 1


if __name__ == '__main__':
    sys.exit(main())
