"""Install the frozen Europe PMC co-occurrence edges into the engine DB.

R1-03 fix: the edges are shipped as a versioned, hash-pinned JSONL
(data/literature_edges_v2.jsonl) and loaded at build time instead of being
re-mined online. Every row keeps its pmid so the abstract sentence can be
re-checked; a co-occurrence edge is not a claim and not causal evidence.
"""
import argparse
import hashlib
import json
import os
import sqlite3

DEFAULT_JSONL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'literature_edges_v2.jsonl')
SCHEMA = ('(gene_id TEXT, trait_term TEXT, pmid TEXT, sentence TEXT, method TEXT, '
          'score REAL, source_version TEXT)')
FIELDS = ('gene_id', 'trait_term', 'pmid', 'sentence', 'method', 'score', 'source_version')


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def load(db_path, jsonl_path=DEFAULT_JSONL, expect_sha256=None):
    path = os.path.abspath(jsonl_path)
    digest = sha256_file(path)
    if expect_sha256 and digest != expect_sha256:
        raise ValueError('literature edges sha256 mismatch: %s != %s' % (digest, expect_sha256))
    rows = []
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            rows.append(tuple(rec.get(k) for k in FIELDS))
    if not rows:
        raise ValueError('no literature edges in ' + path)
    con = sqlite3.connect(db_path)
    try:
        con.execute('DROP TABLE IF EXISTS literature_edge')
        con.execute('CREATE TABLE literature_edge ' + SCHEMA)
        con.executemany('INSERT INTO literature_edge VALUES (?,?,?,?,?,?,?)', rows)
        con.execute('CREATE INDEX IF NOT EXISTS idx_lit_gene ON literature_edge(gene_id)')
        con.execute('CREATE INDEX IF NOT EXISTS idx_lit_trait ON literature_edge(trait_term)')
        con.execute('CREATE INDEX IF NOT EXISTS idx_lit_pmid ON literature_edge(pmid)')
        con.commit()
    finally:
        con.close()
    return {'rows': len(rows), 'sha256': digest, 'genes': len({r[0] for r in rows}),
            'pmids': len({r[2] for r in rows}), 'semantic_status': 'literature_cooccurrence_not_claim'}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', required=True)
    ap.add_argument('--jsonl', default=DEFAULT_JSONL)
    ap.add_argument('--expect-sha256', default=None)
    a = ap.parse_args()
    print(json.dumps(load(a.db, a.jsonl, a.expect_sha256), ensure_ascii=False))


if __name__ == '__main__':
    main()
