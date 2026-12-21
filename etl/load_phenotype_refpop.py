"""R5 苹果品质性状（糖/酸）入库：REFPOP 480K 苹果自然群体每基因型观测值。

数据来源：case study 上游快照 P8_OOF_PREDICTIONS_v1.tsv（已复制到 raw/phenotype/refpop/），
其中列 y = 该 genotype 的观测表型（OOF 各折重复、每 genotype 恒定），trait ∈ {Sugar, Acidity}，259 个 REFPOP 品系。
零下载：数据集已随上游快照落在本地。

append 模式（不清空 phenotype）：保留既有 25,019 条树体结构/甜樱桃观测，追加 REFPOP 糖/酸观测，
source 独立标识以便区分与回滚。数值=观测（≈BLUP/best estimate，非单次原始重复）。
语义纪律（phenotypic_observation）：单位未经 REFPOP 源文核对（Sugar≈°Brix、Acidity≈苹果酸当量），unit 置 NULL 如实缺失；
REFPOP genotype 编码（I_CC075 等）与 GDR 品种名不同词表，未声称同一 accession。
"""
import csv
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, report, stamp_etl

RAW = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'phenotype', 'refpop')
FILE = 'P8_OOF_PREDICTIONS_v1.tsv'
SRC = 'apple REFPOP 480K panel (case-study upstream snapshot P8_OOF_PREDICTIONS_v1.tsv; y=per-genotype observed)'
METHOD = 'REFPOP natural panel per-genotype observed (OOF label y; BLUP/best estimate, not single-fruit replicate); units unverified per source paper'
SPECIES = 'Malus domestica'

DDL = '''
CREATE TABLE IF NOT EXISTS phenotype (
  accession TEXT NOT NULL, species TEXT, trait TEXT NOT NULL, value REAL, unit TEXT,
  year INTEGER, treatment TEXT, replicate TEXT, method TEXT, source TEXT NOT NULL,
  UNIQUE(accession, species, trait, year, treatment, replicate, source)
);
'''


def main():
    args = db_arg_parser().parse_args()
    path = os.path.join(RAW, FILE)
    if not os.path.exists(path):
        print('ERROR missing ' + path, file=sys.stderr)
        sys.exit(1)
    con = open_db(args.db)
    con.executescript(DDL)

    # 读入并按 (genotype, trait) 去重，校验 y 恒定
    y_by_key = defaultdict(set)
    with open(path, encoding='utf-8') as f:
        for r in csv.DictReader(f, delimiter='\t'):
            g, t, y = r.get('genotype'), r.get('trait'), r.get('y')
            if not g or not t or y in (None, '', 'NA', 'nan'):
                continue
            y_by_key[(g, t)].add(y)
    inconsistent = sum(1 for k, s in y_by_key.items() if len(s) > 1)

    n_ins = 0
    for (g, t), ys in y_by_key.items():
        try:
            v = float(sorted(ys)[0])
        except ValueError:
            continue
        con.execute('INSERT OR IGNORE INTO phenotype VALUES (?,?,?,?,?,?,?,?,?,?)',
                    (str(g).strip(), SPECIES, str(t).strip(), v, None, None, None, None, METHOD, SRC))
        n_ins += 1
    con.commit()

    counts = {
        'refpop_observations_inserted': n_ins,
        'refpop_accessions': con.execute('SELECT COUNT(DISTINCT accession) FROM phenotype WHERE source=?', (SRC,)).fetchone()[0],
        'refpop_traits': con.execute('SELECT COUNT(DISTINCT trait) FROM phenotype WHERE source=?', (SRC,)).fetchone()[0],
        'phenotype_rows_total': con.execute('SELECT COUNT(*) FROM phenotype').fetchone()[0],
        'inconsistent_y_keys': inconsistent,
        'overlap_existing_accession': con.execute(
            'SELECT COUNT(DISTINCT accession) FROM phenotype WHERE source=? AND accession IN '
            '(SELECT accession FROM phenotype WHERE source!=?)', (SRC, SRC)).fetchone()[0],
    }
    samples = [dict(r) for r in con.execute(
        'SELECT accession,trait,value FROM phenotype WHERE source=? ORDER BY trait,value DESC LIMIT 4', (SRC,))]
    stamp_etl(con, 'load_phenotype_refpop')
    con.close()
    report('load_phenotype_refpop', counts, samples,
           warnings=['phenotypic_observation：REFPOP y=每基因型观测(≈BLUP)，非单果重复；单位未核对→unit=NULL；'
                     'REFPOP 编码与 GDR 品种名不同词表，未声称同一 accession；append 未清空既有表。'])


if __name__ == '__main__':
    main()
