"""R7 表达数据入库（gap2）：salmon 对 GDDH13 mRNA 的定量 quant.sf -> expression 表。

流程（远程 128 核服务器执行，本地只落紧凑结果）：ENA FASTQ -> salmon quant vs GDDH13_1-1_mrna -> quant.sf
本 loader 读 raw/expression/*.quant.sf，Name 即 GDDH13 基因/转录本 ID（md 注释 mRNA=gene 同号），
value=TPM（归一化丰度，非原始 count）。追加式：每样本先删后插，幂等。

语义纪律（expression）：TPM=salmon 归一化丰度（selective alignment），非原始 read count；参考 GDDH13 v1.1 mRNA；
单样本观测，不等于表达结论；跨样本/跨流程数值需同流程可比（未在此声明可比）。
"""
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, stamp_etl

RAW = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'expression')
DDL = 'CREATE TABLE IF NOT EXISTS expression (gene_id TEXT, sample TEXT, value REAL, dataset TEXT);'


def main():
    args = db_arg_parser().parse_args()
    con = open_db(args.db)
    con.executescript(DDL)
    files = sorted(f for f in os.listdir(RAW) if f.endswith('.quant.sf'))
    if not files:
        print('no quant.sf in ' + RAW, file=sys.stderr)
        sys.exit(1)
    total = 0
    samples = []
    for f in files:
        sample = f[:-len('.quant.sf')]
        ds = 'apple RNA-seq salmon/GDDH13 v1.1 (%s)' % sample
        con.execute('DELETE FROM expression WHERE sample=?', (sample,))
        n = 0
        with open(os.path.join(RAW, f), encoding='utf-8') as fh:
            for row in csv.DictReader(fh, delimiter='\t'):
                name = (row.get('Name') or '').strip()
                if not name:
                    continue
                try:
                    tpm = float(row.get('TPM') or 0)
                except ValueError:
                    continue
                con.execute('INSERT INTO expression(gene_id, sample, value, dataset) VALUES (?,?,?,?)',
                            (name, sample, tpm, ds))
                n += 1
        con.commit()
        total += n
        samples.append((sample, n))
    counts = {
        'expression_rows': con.execute('SELECT COUNT(*) FROM expression').fetchone()[0],
        'samples': con.execute('SELECT COUNT(DISTINCT sample) FROM expression').fetchone()[0],
        'genes': con.execute('SELECT COUNT(DISTINCT gene_id) FROM expression').fetchone()[0],
        'genes_matching_gddh13': con.execute(
            'SELECT COUNT(DISTINCT e.gene_id) FROM expression e JOIN gddh13_gene g ON g.gene_id=e.gene_id').fetchone()[0],
        'per_sample': samples,
    }
    top = [dict(r) for r in con.execute(
        'SELECT gene_id, value FROM expression WHERE sample=? ORDER BY value DESC LIMIT 5', (samples[0][0],))]
    stamp_etl(con, 'load_expression')
    con.close()
    report('load_expression', counts, top,
           warnings=['expression：value=salmon TPM(归一化丰度,非原始 count),selective alignment vs GDDH13 v1.1 mRNA；'
                     '单样本观测,不等于表达结论；跨样本/流程数值未声明可比；Name=GDDH13 转录本/基因 ID。'])


if __name__ == '__main__':
    main()
