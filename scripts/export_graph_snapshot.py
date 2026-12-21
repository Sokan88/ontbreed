"""Export current KG snapshot: ontology nodes/edges + instance graph manifest & edge samples."""
import json, os, sqlite3, hashlib, datetime

import os
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPO = os.environ.get('ONTBREED_REPO', ROOT)
DB = os.environ.get('ONTBREED_DB', os.path.join(ROOT, 'data', 'ontbreed.sqlite'))
OUT = os.environ.get('ONTBREED_EXPORTS', os.path.join(ROOT, 'exports'))
os.makedirs(OUT, exist_ok=True)
ts = datetime.datetime.now().strftime('%Y%m%d-%H%M%S')

sub = os.path.join(REPO, 'plugin', 'ui-ontbreed', 'lib', 'graph-data.js')
txt = open(sub, encoding='utf-8').read()
marker = 'window.__ONTBREED_GRAPH__ ='
i = txt.index(marker)
rest = txt[i + len(marker):]
e = rest.find('\nwindow.__ONTBREED_DEVPACK__')
if e >= 0:
    rest = rest[:e]
rest = rest.strip()
if rest.endswith(';'):
    rest = rest[:-1]
sg = json.loads(rest)
nodes = sg.get('nodes') or []
edges = sg.get('edges') or []
meta = sg.get('meta') or {}
print('ontology graph-data.js: nodes', len(nodes), 'edges', len(edges), 'meta', meta.get('version') or meta.get('pack_id'))

dst = os.path.join(OUT, f'ontology_graph_{ts}.json')
with open(dst, 'w', encoding='utf-8') as f:
    json.dump({'meta': meta, 'nodes': nodes, 'edges': edges}, f, ensure_ascii=False)
print('written', dst)

ASSEMBLY = 'Malus x domestica GDDH13 v1.1 Whole Genome Assembly & Annotation'
c = sqlite3.connect(DB)
def one(q, args=()):
    try:
        return c.execute(q, args).fetchone()[0]
    except Exception as e:
        return None

tables = {}
for t in ['gddh13_gene', 'gddh13_mrna', 'gene_annot', 'gdr_qtl', 'gdr_marker', 'gdr_germplasm', 'genesys_malus']:
    tables[t] = one(f'SELECT COUNT(*) FROM "{t}"')

predicates = {
    'has_transcript': one('SELECT COUNT(*) FROM gddh13_mrna WHERE gene_id IN (SELECT gene_id FROM gddh13_gene)'),
    'has_homology_annotation': one('SELECT COUNT(*) FROM gene_annot'),
    'associates_trait(qtl with trait name)': one('SELECT COUNT(*) FROM gdr_qtl WHERE "Trait Name" IS NOT NULL AND "Trait Name" != ""'),
    'cites(qtl with citation)': one('SELECT COUNT(*) FROM gdr_qtl WHERE Citation IS NOT NULL AND Citation != ""'),
    'located_at(marker on GDDH13)': one('SELECT COUNT(*) FROM gdr_marker WHERE Genome=?', (ASSEMBLY,)),
    'belongs_to_taxon(genesys malus)': one('SELECT COUNT(*) FROM genesys_malus WHERE GENUS IS NOT NULL AND GENUS != ""'),
    'held_by_institute(genesys instcode)': one('SELECT COUNT(*) FROM genesys_malus WHERE INSTCODE IS NOT NULL AND INSTCODE != ""'),
}

samples = []
# 3 sample edges per predicate family, real rows
rows = c.execute('SELECT gene_id FROM gddh13_mrna LIMIT 3').fetchall()
for (gid,) in rows:
    samples.append({'subject_id': gid, 'predicate': 'has_transcript', 'object_id': gid, 'provenance': 'gddh13_mrna', 'source_version': 'GDDH13 v1.1', 'semantic_status': 'asserted'})
rows = c.execute('SELECT gene_id, symbol FROM gene_annot LIMIT 3').fetchall()
for gid, sym in rows:
    samples.append({'subject_id': gid, 'predicate': 'has_homology_annotation', 'object_id': 'annot:' + gid, 'provenance': 'gene_annot', 'source_version': 'v2.3', 'semantic_status': 'homology_not_identity', 'note': sym})
rows = c.execute('SELECT "QTL/GWAS Label", "Trait Name", Citation FROM gdr_qtl WHERE Citation != "" LIMIT 2').fetchall()
for label, trait, cit in rows:
    samples.append({'subject_id': label, 'predicate': 'associates_trait', 'object_id': 'trait:' + (trait or ''), 'provenance': 'gdr_qtl.Trait Name', 'source_version': 'v2.2.1', 'semantic_status': 'asserted'})
    samples.append({'subject_id': label, 'predicate': 'cites', 'object_id': 'pub:' + (cit or '')[:80], 'provenance': 'gdr_qtl.Citation', 'source_version': 'v2.2.1', 'semantic_status': 'asserted'})
rows = c.execute('SELECT "Unique Name", Landmark, "Genome Position (Start)" FROM gdr_marker WHERE Genome=? LIMIT 2', (ASSEMBLY,)).fetchall()
for mid, lm, pos in rows:
    samples.append({'subject_id': mid, 'predicate': 'located_at', 'object_id': f'{lm}:{pos}', 'provenance': 'gdr_marker', 'source_version': 'GDDH13 v1.1', 'semantic_status': 'coordinate_assertion', 'assembly': 'GDDH13'})

manifest = {
    'generated_at': ts,
    'note': '实例图不是静态文件：运行时由 SQLite 表派生。此清单为表-谓词-计数与样本边。',
    'db': DB, 'db_bytes': os.path.getsize(DB),
    'assembly': ASSEMBLY,
    'tables': tables,
    'predicates': predicates,
    'ontology_subgraph': {'file': dst, 'nodes': len(nodes), 'edges': len(edges)},
    'edge_samples': len(samples),
}
mj = os.path.join(OUT, f'instance_graph_manifest_{ts}.json')
with open(mj, 'w', encoding='utf-8') as f:
    json.dump(manifest, f, ensure_ascii=False, indent=2)
sj = os.path.join(OUT, f'instance_edge_samples_{ts}.jsonl')
with open(sj, 'w', encoding='utf-8') as f:
    for s in samples:
        f.write(json.dumps(s, ensure_ascii=False) + '\n')
print('written', mj)
print('written', sj)
print(json.dumps({'tables': tables, 'predicates': predicates}, ensure_ascii=False, indent=1))
