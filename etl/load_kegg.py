"""KEGG GDDH13 直系同源 + 通路 -> gene_kegg / kegg_pathway。
语义纪律：member_of_pathway = pathway_membership（通路归属非因果）；has_ko 同理。
注意：通路文件只有 gene->pathway，orthologs 文件只有 gene->ko，两边不强行交叉拼接。
"""
import gzip
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, clear_table, report, fail, stamp_etl


def main():
    args = db_arg_parser().parse_args()
    p_ko = os.path.join(args.raw, 'gdr', 'GDDH13_v1.1_KEGG-orthologs.txt.gz')
    p_pw = os.path.join(args.raw, 'gdr', 'GDDH13_v1.1_KEGG-pathways.txt.gz')
    for p in (p_ko, p_pw):
        if not os.path.exists(p):
            fail('load_kegg', 'missing file: ' + p)
    con = open_db(args.db)
    clear_table(con, 'gene_kegg')
    clear_table(con, 'kegg_pathway')
    known = set(r[0] for r in con.execute('SELECT gene_id FROM gddh13_gene'))
    VER = 'GDDH13 v1.1 / KEGG (GDR)'
    n_ko = n_pw = 0
    batch = []
    with gzip.open(p_ko, 'rt', encoding='utf-8', errors='replace') as f:
        for line in f:
            parts = line.rstrip('\n').split('\t')
            if len(parts) < 2:
                continue
            gid = parts[0].replace('mRNA:', '', 1)
            if gid not in known:
                continue
            n_ko += 1
            batch.append((gid, parts[1], None, parts[2] if len(parts) > 2 else None, VER))
            if len(batch) >= 5000:
                con.executemany('INSERT INTO gene_kegg VALUES (?,?,?,?,?)', batch); batch = []
    pathways = {}
    with gzip.open(p_pw, 'rt', encoding='utf-8', errors='replace') as f:
        for line in f:
            parts = line.rstrip('\n').split('\t')
            if len(parts) < 2:
                continue
            gid = parts[0].replace('mRNA:', '', 1)
            if gid not in known:
                continue
            pw = parts[1].strip()
            if not pw.startswith('ko'):
                continue
            n_pw += 1
            pathways[pw] = parts[2] if len(parts) > 2 else None
            batch.append((gid, None, pw, None, VER))
            if len(batch) >= 5000:
                con.executemany('INSERT INTO gene_kegg VALUES (?,?,?,?,?)', batch); batch = []
    if batch:
        con.executemany('INSERT INTO gene_kegg VALUES (?,?,?,?,?)', batch)
    con.executemany('INSERT OR REPLACE INTO kegg_pathway VALUES (?,?)', sorted(pathways.items()))
    con.commit()
    counts = {
        'gene_kegg': con.execute('SELECT COUNT(*) FROM gene_kegg').fetchone()[0],
        'gene_kegg_genes': con.execute('SELECT COUNT(DISTINCT gene_id) FROM gene_kegg').fetchone()[0],
        'gene_kegg_ko': con.execute('SELECT COUNT(DISTINCT ko) FROM gene_kegg WHERE ko IS NOT NULL').fetchone()[0],
        'gene_kegg_pathways': con.execute('SELECT COUNT(DISTINCT pathway_id) FROM gene_kegg WHERE pathway_id IS NOT NULL').fetchone()[0],
        'kegg_pathway': con.execute('SELECT COUNT(*) FROM kegg_pathway').fetchone()[0],
    }
    samples = [dict(r) for r in con.execute('SELECT * FROM gene_kegg WHERE ko IS NOT NULL LIMIT 2')]
    samples += [dict(r) for r in con.execute('SELECT * FROM gene_kegg WHERE pathway_id IS NOT NULL LIMIT 2')]
    stamp_etl(con, 'load_kegg')
    con.close()
    report('load_kegg', counts, samples,
           warnings=['pathway_membership：通路归属非因果；ko 与 pathway 分别来自两个文件，不交叉拼接。rows_ko=%d rows_pathway=%d' % (n_ko, n_pw),
                     'KEGG 学术使用许可（非商用）；商用需向 KEGG 另行授权。'])


if __name__ == '__main__':
    main()
