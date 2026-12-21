"""R6 统计计算层（seed）：轻量关联扫描 allelic-dosage ↔ 表型。

用途：在已入库的 genotype_call（dosage）与 phenotype 上，对同一 accession 集合做逐标记关联检验，
输出按 p 值排序的候选标记 + 其基因组位置 + 最近基因。这是「缺口4 统计计算层」的可运行起点，
不是完整 GWAS 引擎（无 kinship/LMM、无多重检验校正后的显著声明）。

语义纪律：association ≠ causality；normal-approx p（Fisher z）；报告 Bonferroni 阈作参考，不据此宣称真实位点；
数据为观测判型+表型观测，环境/群体结构未建模。

默认：dataset=vanderzande_8k（苹果 8K SNP，137 品系）与同源 Vanderzande 树体结构表型（135 品系可对齐）。
"""
import math
import os
import sys
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db

DATASET = 'vanderzande_8k'
PHENO_SRC_LIKE = '%Vanderzande%'
PHENO_SPECIES = 'Malus domestica'
MIN_N = 30


def norm_sf(z):
    # 2*(1-Phi(|z|))
    return math.erfc(abs(z) / math.sqrt(2.0))


def main():
    ap = db_arg_parser()
    ap.add_argument('--dataset', default=DATASET)
    ap.add_argument('--trait', default='')
    ap.add_argument('--min-n', type=int, default=MIN_N)
    ap.add_argument('--top', type=int, default=15)
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    con = open_db(args.db)

    # 1) 加载该数据集全部 dosage（内存字典）
    calls = defaultdict(list)      # marker_id -> list[(sample,dosage)]
    for r in con.execute('SELECT marker_id, sample, dosage FROM genotype_call WHERE dataset=? AND dosage IS NOT NULL', (args.dataset,)):
        calls[r['marker_id']].append((r['sample'], r['dosage']))
    samples = set(s for lst in calls.values() for s, _ in lst)
    print('dataset=%s markers_with_calls=%d samples=%d' % (args.dataset, len(calls), len(samples)), file=sys.stderr)

    # 2) 表型：同物种同源，按 trait×accession 取均值
    ph = defaultdict(lambda: defaultdict(list))  # trait -> accession -> [values]
    for r in con.execute(
            'SELECT trait, accession, value FROM phenotype WHERE species=? AND source LIKE ? AND value IS NOT NULL',
            (PHENO_SPECIES, PHENO_SRC_LIKE)):
        ph[r['trait']][r['accession']].append(r['value'])
    # 选 trait：与该 dataset 样本交集最多者
    best_trait, best_n = None, 0
    for t, accmap in ph.items():
        n = len(set(accmap) & samples)
        if n > best_n:
            best_trait, best_n = t, n
    trait = args.trait or best_trait
    if not trait:
        print('ERROR no phenotype trait overlaps genotype samples', file=sys.stderr)
        sys.exit(1)
    y_mean = {acc: float(np.mean(v)) for acc, v in ph[trait].items() if acc in samples}
    print('trait=%s aligned_accessions=%d' % (trait, len(y_mean)), file=sys.stderr)

    # 3) 逐标记关联
    results = []
    for mid, lst in calls.items():
        xs, ys = [], []
        for s, dg in lst:
            if s in y_mean:
                xs.append(dg)
                ys.append(y_mean[s])
        n = len(xs)
        if n < args.min_n:
            continue
        x = np.asarray(xs, dtype=float)
        yv = np.asarray(ys, dtype=float)
        if x.std() == 0 or yv.std() == 0:
            continue
        r = float(np.corrcoef(x, yv)[0, 1])
        if abs(r) >= 1.0:
            continue
        z = math.atanh(r) * math.sqrt(n - 3)
        p = norm_sf(z)
        results.append((mid, r, p, n))
    results.sort(key=lambda t: t[2])
    M = len(results)
    bonf = 0.05 / M if M else 1.0

    # 4) 富集位置 + 最近基因
    out_rows = []
    for mid, r, p, n in results[:args.top]:
        m = con.execute('SELECT marker_name, landmark, pos_start, resolved FROM genotype_marker WHERE marker_id=?', (mid,)).fetchone()
        land, pos = m['landmark'], m['pos_start']
        near = None
        if land and pos:
            g = con.execute('SELECT gene_id FROM gddh13_gene WHERE chr=? AND start<=? AND end>=? ORDER BY abs(start-?) LIMIT 1',
                            (land, pos, pos, pos)).fetchone()
            near = g['gene_id'] if g else None
        out_rows.append({'marker_id': mid, 'marker_name': m['marker_name'], 'landmark': land, 'pos': pos,
                         'r': round(r, 4), 'p': p, 'n': n, 'nearest_gene': near})

    print('\n=== top %d associations (trait=%s, M=%d, Bonferroni p<%.2e) ===' % (args.top, trait, M, bonf))
    for row in out_rows:
        print('  %-10s %-7s %-11s r=%+.3f p=%.3e n=%d gene=%s' % (
            (row['landmark'] or '?'), row['pos'], (row['marker_name'] or '')[:11], row['r'], row['p'], row['n'], row['nearest_gene']))
    n_sig = sum(1 for _, _, p, _ in results if p < bonf)
    print('  Bonferroni-significant markers: %d / %d' % (n_sig, M))

    if args.out:
        import csv
        with open(args.out, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, fieldnames=['marker_id', 'marker_name', 'landmark', 'pos', 'r', 'p', 'n', 'nearest_gene'])
            w.writeheader()
            for mid, r, p, n in results:
                m = con.execute('SELECT marker_name, landmark, pos_start FROM genotype_marker WHERE marker_id=?', (mid,)).fetchone()
                w.writerow({'marker_id': mid, 'marker_name': m['marker_name'], 'landmark': m['landmark'],
                            'pos': m['pos_start'], 'r': round(r, 4), 'p': p, 'n': n, 'nearest_gene': ''})
        print('wrote', args.out, file=sys.stderr)
    con.close()


if __name__ == '__main__':
    main()
