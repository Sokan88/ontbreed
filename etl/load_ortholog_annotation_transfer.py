"""R10 跨物种注释移植（gap5）：用既有 apple↔Arabidopsis ortholog 桥，把 TAIR GO 移植到苹果基因。

来源：TAIR GAF (current.geneontology.org/annotations/tair.gaf.gz) 提供 AGI(AT..)→GO；
      本地 ortholog 表 species='Arabidopsis thaliana' 提供 apple MD→AT 同源。
写入独立表 gene_annot_transferred（与原生注释分开，含 provenance），不做同义/因果声明。

语义纪律：transferred annotation = 基于同源推断的注释，非苹果实验证据；method=ortholog_transfer；
先删后插（幂等）；原生注释(gene_domain→ipr_go)不受影响；移植 GO 与原生 GO 不合并冒充为实验结果。
"""
import os
import sys
import gzip
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, stamp_etl

GAF = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'orthologs', 'tair.gaf.gz')
VER = 'TAIR GAF (current.geneontology.org) + EnsemblPlants Compara ortholog (local)'
DDL = ('CREATE TABLE IF NOT EXISTS gene_annot_transferred '
       '(gene_id TEXT, go_id TEXT, source_species TEXT, source_gene TEXT, method TEXT, source_version TEXT);')


def main():
    args = db_arg_parser().parse_args()
    con = open_db(args.db)

    # 1) TAIR AGI -> {GO}
    at2go = defaultdict(set)
    at2aspect = {}
    with gzip.open(GAF, 'rt', encoding='utf-8', errors='replace') as fh:
        for line in fh:
            if not line or line.startswith('!'):
                continue
            f = line.rstrip('\n').split('\t')
            if len(f) < 5:
                continue
            gid = f[1].strip()
            qual = f[3] if len(f) > 3 else ''
            go = f[4].strip() if len(f) > 4 else ''
            if not gid or not go.startswith('GO:'):
                continue
            if 'NOT' in qual.upper():
                continue
            at2go[gid].add(go)
            if len(f) > 8 and go not in at2aspect:
                at2aspect[go] = f[8].strip()

    # 2) apple -> AT ortholog
    pairs = con.execute("SELECT gene_id, ortholog_id FROM ortholog WHERE species='Arabidopsis thaliana'").fetchall()

    # 3) transplant
    con.executescript(DDL)
    con.execute('DELETE FROM gene_annot_transferred')
    pending = []
    apple_genes = set()
    n_edges = 0
    for apple, at in pairs:
        gos = at2go.get(at)
        if not gos:
            continue
        apple_genes.add(apple)
        for go in gos:
            pending.append((apple, go, 'Arabidopsis thaliana', at, 'ortholog_transfer_TAIR_GAF', VER))
            n_edges += 1
        if len(pending) >= 50000:
            con.executemany('INSERT OR IGNORE INTO gene_annot_transferred VALUES (?,?,?,?,?,?)', pending)
            con.commit(); pending = []
    if pending:
        con.executemany('INSERT OR IGNORE INTO gene_annot_transferred VALUES (?,?,?,?,?,?)', pending)
    con.commit()

    # 4) coverage analysis
    native = set(r[0] for r in con.execute('SELECT DISTINCT gd.gene_id FROM gene_domain gd JOIN ipr_go g ON g.ipr=gd.ipr'))
    transferred = set(r[0] for r in con.execute('SELECT DISTINCT gene_id FROM gene_annot_transferred'))
    newly = transferred - native
    counts = {
        'tair_genes_with_go': len(at2go),
        'apple_at_ortholog_pairs': len(pairs),
        'apple_genes_transferred': len(apple_genes),
        'transferred_edges': con.execute('SELECT COUNT(*) FROM gene_annot_transferred').fetchone()[0],
        'distinct_go_transferred': con.execute('SELECT COUNT(DISTINCT go_id) FROM gene_annot_transferred').fetchone()[0],
        'apple_genes_native_go': len(native),
        'apple_genes_newly_covered': len(newly),
        'apple_genes_any_go_total': len(native | transferred),
        'total_apple_genes': con.execute('SELECT COUNT(*) FROM gddh13_gene').fetchone()[0],
    }
    samples = [dict(r) for r in con.execute(
        'SELECT gene_id, go_id, source_gene FROM gene_annot_transferred LIMIT 5')]
    stamp_etl(con, 'load_ortholog_annotation_transfer')
    con.close()
    report('load_ortholog_annotation_transfer', counts, samples,
           warnings=['transferred annotation：基于 apple↔Arabidopsis 同源推断，非苹果实验证据；'
                     'method=ortholog_transfer；原生注释(gene_domain→ipr_go)未被替代；移植 GO 不冒充实验结果；'
                     '同源≠功能同一性(orthology_not_functional_identity)。'])


if __name__ == '__main__':
    main()
