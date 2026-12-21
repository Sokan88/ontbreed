"""R12 多样本表达入库（gap2）：NCBI GEO GSE345841 GDDH13 featureCounts 21 libraries。

来源 raw/expression/GSE345841_GDDH13_featureCounts_raw_counts_21libraries.tsv.gz：
  gene_id(GDDH13 md..) × 21 样本(C01-08/RIN01-08/ROL01-05) 原始 featureCounts 计数。
处理：按样本总计数归一化为 CPM(counts per million)。无基因长度→不做 TPM。
dataset='gse345841_cpm'（Ametyst 转 Green 品种，virulent/avirulent 响应）。先删后插（幂等），不动 SRR pilot。

语义纪律：CPM=文库归一化计数(每百万)，≠TPM(未做基因长度归一化)，与 salmon-TPM pilot 跨流程不声明可比；
同数据集内多样本可相对比较，跨研究数值不声明可比；观测丰度≠表达结论；missing 不插补。
"""
import os
import sys
import gzip

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, stamp_etl

GZ = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'expression',
                  'GSE345841_GDDH13_featureCounts_raw_counts_21libraries.tsv.gz')
DS = 'gse345841_cpm'
SRCVER = 'NCBI GEO GSE345841 (apple cv. Ametyst, GDDH13 featureCounts, 21 libraries) -> CPM'


def main():
    args = db_arg_parser().parse_args()
    con = open_db(args.db)
    genes_known = set(r[0] for r in con.execute('SELECT gene_id FROM gddh13_gene'))

    with gzip.open(GZ, 'rt', encoding='utf-8', errors='replace') as fh:
        hdr = fh.readline().rstrip('\n').split('\t')
        samples = hdr[1:]
        rows = []
        for line in fh:
            f = line.rstrip('\n').split('\t')
            if len(f) < len(hdr):
                continue
            gid = f[0]
            if gid not in genes_known:
                continue
            rows.append([gid] + [float(x) if x not in ('', 'NA') else 0.0 for x in f[1:1 + len(samples)]])
    # per-sample totals
    n = len(rows)
    totals = [0.0] * len(samples)
    for r in rows:
        for j in range(len(samples)):
            totals[j] += r[j + 1]
    scans = ['%s:%.3g' % (samples[j], totals[j]) for j in range(0, min(3, len(samples)))]

    con.execute('DELETE FROM expression WHERE dataset=?', (DS,))
    pending = []
    nrows = 0
    for r in rows:
        gid = r[0]
        for j, s in enumerate(samples):
            tot = totals[j]
            if tot <= 0:
                continue
            cpm = r[j + 1] / tot * 1e6
            pending.append((gid, s, round(cpm, 4), DS))
            nrows += 1
        if len(pending) >= 100000:
            con.executemany('INSERT INTO expression VALUES (?,?,?,?)', pending)
            con.commit(); pending = []
    if pending:
        con.executemany('INSERT INTO expression VALUES (?,?,?,?)', pending)
    con.commit()

    counts = {
        'dataset': DS,
        'n_samples': len(samples),
        'n_genes_kept': n,
        'expression_rows': con.execute('SELECT COUNT(*) FROM expression WHERE dataset=?', (DS,)).fetchone()[0],
        'rows_inserted': nrows,
        'total_samples_all_datasets': con.execute('SELECT COUNT(DISTINCT dataset||":"||sample) FROM expression').fetchone()[0],
        'sample_totals': scans,
    }
    stamp_etl(con, 'load_expression_gse')
    con.close()
    report('load_expression_gse', counts, [],
           warnings=['CPM=文库归一化计数(每百万)，≠TPM(无基因长度归一化)，与 salmon-TPM pilot 跨流程不声明可比；'
                     '同数据集内多样本可相对比较，跨研究数值不声明可比；观测丰度≠表达结论；missing 不插补。'])


if __name__ == '__main__':
    main()
