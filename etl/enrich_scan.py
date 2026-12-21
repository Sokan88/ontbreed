"""R6 统计计算层（gap4）：GO / KEGG 超几何富集 + 候选基因打分。

输入二选一：
  --assoc-tsv <assoc_scan 输出>：取 p 最小的前 N 个标记 -> 每个标记的最近基因 -> 基因集
  --genes / --genes-file：直接给基因列表（gap7“列表→转换→富集”的接口雏形）
输出：GO(经 IPR->GO) 与 KEGG 通路的超几何过表达（BH-FDR），以及每个输入基因的候选打分。

语义纪律：enrichment_not_cause —— 过表达=统计富集，非因果/功能验证；annotation≠function；
背景限于有该注释的基因集；GO 无术语名表时仅报 go_id。hypergeometric 自实现(lgamma)，无 scipy 依赖。
"""
import csv
import math
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db
from math import lgamma, exp


def log_comb(a, b):
    return lgamma(a + 1) - lgamma(b + 1) - lgamma(a - b + 1)


def hyper_pmf(k, N, K, n):
    # P(X=k) 超几何；保底 0
    lo = max(0, n + K - N)
    hi = min(K, n)
    if k < lo or k > hi:
        return 0.0
    la = log_comb(K, k) + log_comb(N - K, n - k) - log_comb(N, n)
    return exp(la)


def hyper_tail(k0, N, K, n):
    lo = max(0, n + K - N)
    hi = min(K, n)
    if k0 > hi:
        return 1.0
    if k0 <= lo:
        return 1.0
    # 求和 k0..hi（项数通常不大；对超大范围做上限保护）
    s = 0.0
    for k in range(k0, hi + 1):
        s += hyper_pmf(k, N, K, n)
    return min(1.0, s)


def bh_fdr(pvals):
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    fdr = [0.0] * m
    prev = 1.0
    for rank in range(m - 1, -1, -1):
        i = order[rank]
        val = pvals[i] * m / (rank + 1)
        prev = min(prev, val)
        fdr[i] = min(1.0, prev)
    return fdr


def nearest_gene(con, marker_id):
    m = con.execute('SELECT landmark,pos_start FROM genotype_marker WHERE marker_id=?', (marker_id,)).fetchone()
    if not m or not m['landmark'] or m['pos_start'] is None:
        return None
    g = con.execute('SELECT gene_id FROM gddh13_gene WHERE chr=? AND start<=? AND end>=? ORDER BY abs(start-?) LIMIT 1',
                    (m['landmark'], m['pos_start'], m['pos_start'], m['pos_start'])).fetchone()
    return g['gene_id'] if g else None


def genes_from_assoc(con, path, top_n, pmid_cut):
    head = open(path, encoding='utf-8').readline()
    delim = '\t' if '\t' in head else ','
    rows = list(csv.DictReader(open(path, encoding='utf-8'), delimiter=delim))
    rows = [r for r in rows if r.get('p') not in (None, '', 'NA')]
    rows.sort(key=lambda r: float(r['p']))
    sel = [r for r in rows if float(r['p']) <= pmid_cut][:top_n]
    genes = []
    for r in sel:
        g = nearest_gene(con, r['marker_id'])
        if g and g not in genes:
            genes.append(g)
    return genes


def build_term_maps(con):
    # GO: gene_domain(ipr) join ipr_go(go_id)
    go_genes = defaultdict(set)
    for r in con.execute('SELECT DISTINCT gd.gene_id AS g, ig.go_id AS t FROM gene_domain gd JOIN ipr_go ig ON ig.ipr=gd.ipr'):
        go_genes[r['t']].add(r['g'])
    kegg_genes = defaultdict(set)
    for r in con.execute("SELECT DISTINCT gene_id AS g, pathway_id AS t FROM gene_kegg WHERE pathway_id IS NOT NULL AND pathway_id!=''"):
        kegg_genes[r['t']].add(r['g'])
    return go_genes, kegg_genes


def enrich(gene_list, term_genes, label):
    background = set().union(*term_genes.values()) if term_genes else set()
    N = len(background)
    list_in_bg = [g for g in gene_list if g in background]
    n = len(list_in_bg)
    out = []
    if n == 0 or N == 0:
        return out, N, n
    for term, gs in term_genes.items():
        K = len(gs)
        k = sum(1 for g in list_in_bg if g in gs)
        if k == 0:
            continue
        expected = n * K / N
        if k < expected:  # 只报过表达
            continue
        p = hyper_tail(k, N, K, n)
        out.append({'axis': label, 'term': term, 'K': K, 'k': k, 'n': n, 'N': N, 'expected': round(expected, 2), 'p': p})
    return out, N, n


def main():
    ap = db_arg_parser()
    ap.add_argument('--assoc-tsv', default='')
    ap.add_argument('--genes', default='')
    ap.add_argument('--genes-file', default='')
    ap.add_argument('--top-n', type=int, default=30)
    ap.add_argument('--p', type=float, default=2.4e-5, help='assoc p cutoff (default ≈ Bonferroni for ~2094 tests)')
    ap.add_argument('--out', default='')
    args = ap.parse_args()
    con = open_db(args.db)

    gene_list = []
    if args.genes:
        gene_list = [g.strip() for g in args.genes.split(',') if g.strip()]
    elif args.genes_file:
        gene_list = [ln.strip() for ln in open(args.genes_file, encoding='utf-8') if ln.strip()]
    elif args.assoc_tsv:
        gene_list = genes_from_assoc(con, args.assoc_tsv, args.top_n, args.p)
    gene_list = [g for g in dict.fromkeys(gene_list)]  # 去重保序
    if not gene_list:
        print('ERROR empty gene list', file=sys.stderr)
        sys.exit(1)
    print('input genes=%d' % len(gene_list), file=sys.stderr)

    go_genes, kegg_genes = build_term_maps(con)
    go_res, goN, gon = enrich(gene_list, go_genes, 'GO')
    kg_res, kgN, kgn = enrich(gene_list, kegg_genes, 'KEGG')
    allres = go_res + kg_res

    # 注释该输入基因的富集结果（BH 分开做）
    for res in (go_res, kg_res):
        if res:
            fdr = bh_fdr([r['p'] for r in res])
            for r, f in zip(res, fdr):
                r['fdr'] = f

    kegg_names = {r['id']: r['name'] for r in con.execute('SELECT id,name FROM kegg_pathway')}
    allres.sort(key=lambda r: r['p'])

    print('\n=== enrichment (genes=%d; GO bg N=%d n=%d | KEGG bg N=%d n=%d) ===' % (len(gene_list), goN, gon, kgN, kgn))
    print('  %-5s %-22s %-6s %-5s %-8s %-10s %s' % ('axis', 'term', 'K', 'k', 'exp', 'p', 'fdr'))
    for r in allres[:15]:
        name = kegg_names.get(r['term'], '') if r['axis'] == 'KEGG' else ''
        print('  %-5s %-22s %-6d %-5d %-8.2f %-10.2e %.2e  %s' % (
            r['axis'], r['term'][:22], r['K'], r['k'], r['expected'], r['p'], r['fdr'], name))

    # 候选基因打分：注释丰富度 + 是否命中关联
    score = []
    for g in gene_list:
        n_go = sum(1 for t, gs in go_genes.items() if g in gs)
        n_kg = sum(1 for t, gs in kegg_genes.items() if g in gs)
        # 该基因作为“最近基因”被多少关联标记指向（若来自 assoc）
        score.append({'gene': g, 'n_go_terms': n_go, 'n_kegg_pathways': n_kg,
                      'annotation_score': n_go + 2 * n_kg})
    score.sort(key=lambda r: r['annotation_score'], reverse=True)
    print('\n=== candidate gene scoring (top by annotation richness) ===')
    for r in score[:10]:
        print('  %-18s GO=%-3d KEGG=%-3d score=%d' % (r['gene'], r['n_go_terms'], r['n_kegg_pathways'], r['annotation_score']))

    if args.out:
        with open(args.out, 'w', newline='', encoding='utf-8') as f:
            w = csv.writer(f)
            w.writerow(['axis', 'term', 'K', 'k', 'n', 'N', 'expected', 'p', 'fdr', 'name'])
            for r in allres:
                w.writerow([r['axis'], r['term'], r['K'], r['k'], r['n'], r['N'], r['expected'],
                            r['p'], r['fdr'], kegg_names.get(r['term'], '')])
        print('wrote', args.out, file=sys.stderr)
    con.close()


if __name__ == '__main__':
    main()
