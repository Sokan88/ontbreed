"""InterPro GDDH13 注释 -> gene_domain / ipr_go。
语义纪律：has_domain / annotated_by_go = annotation_not_function（注释非功能验证）。
列：gene_id, ipr|noIPR, GO 列表|noGo, signature, start, end, evalue, status, method
"""
import io
import os
import sys
import tarfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, clear_table, report, fail, stamp_etl


def main():
    args = db_arg_parser().parse_args()
    path = os.path.join(args.raw, 'gdr', 'GDDH13_v1.1_interpro.txt.tar.gz')
    if not os.path.exists(path):
        fail('load_interpro', 'missing file: ' + path)
    con = open_db(args.db)
    clear_table(con, 'gene_domain')
    clear_table(con, 'ipr_go')
    n_rows = n_dom = n_go = n_known_gene = 0
    ipr_go_seen = set()
    known = set(r[0] for r in con.execute('SELECT gene_id FROM gddh13_gene'))
    VER = 'GDDH13 v1.1 / InterPro (GDR)'
    with tarfile.open(path) as tf:
        member = tf.getmembers()[0]
        f = io.TextIOWrapper(tf.extractfile(member), encoding='utf-8', errors='replace')
        batch_d, batch_g = [], []
        for line in f:
            n_rows += 1
            parts = line.rstrip('\n').split('\t')
            if len(parts) < 9:
                continue
            gid, ipr, gos, sig, evalue, method = parts[0], parts[1], parts[2], parts[3], parts[6], parts[8]
            if gid not in known:
                continue
            n_known_gene += 1
            if ipr and ipr != 'noIPR':
                n_dom += 1
                batch_d.append((gid, ipr, None, sig, method, evalue if evalue != 'NA' else None, VER))
            if gos and gos != 'noGo':
                for go in gos.split(';'):
                    go = go.strip()
                    if not go or not go.startswith('GO:'):
                        continue
                    key = (ipr if ipr != 'noIPR' else None, go)
                    if ipr == 'noIPR' or key in ipr_go_seen:
                        continue
                    ipr_go_seen.add(key)
                    n_go += 1
                    batch_g.append((ipr, go))
            if len(batch_d) >= 5000:
                con.executemany('INSERT INTO gene_domain VALUES (?,?,?,?,?,?,?)', batch_d); batch_d = []
            if len(batch_g) >= 5000:
                con.executemany('INSERT OR IGNORE INTO ipr_go VALUES (?,?)', batch_g); batch_g = []
        if batch_d: con.executemany('INSERT INTO gene_domain VALUES (?,?,?,?,?,?,?)', batch_d)
        if batch_g: con.executemany('INSERT OR IGNORE INTO ipr_go VALUES (?,?)', batch_g)
    con.commit()
    counts = {
        'gene_domain': con.execute('SELECT COUNT(*) FROM gene_domain').fetchone()[0],
        'gene_domain_genes': con.execute('SELECT COUNT(DISTINCT gene_id) FROM gene_domain').fetchone()[0],
        'ipr_go': con.execute('SELECT COUNT(*) FROM ipr_go').fetchone()[0],
        'ipr_go_iprs': con.execute('SELECT COUNT(DISTINCT ipr) FROM ipr_go').fetchone()[0],
    }
    samples = [dict(r) for r in con.execute('SELECT * FROM gene_domain LIMIT 2')]
    samples += [dict(r) for r in con.execute('SELECT * FROM ipr_go LIMIT 2')]
    stamp_etl(con, 'load_interpro')
    con.close()
    report('load_interpro', counts, samples,
           warnings=['annotation_not_function：InterPro/GO 注释≠功能验证；仅 rows with real IPR 入 gene_domain；noIPR 行的 GO 不入 ipr_go。parsed_rows=%d known_gene_rows=%d' % (n_rows, n_known_gene)])


if __name__ == '__main__':
    main()
