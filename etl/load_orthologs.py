"""R2-2 同源关系：Ensembl Plants BioMart（苹果 GDDH13 ASM211411v1 → 桃/拟南芥）。

ID 兼容性试点结论（先行验证，见 data_plan.md R2 记录）：
- Ensembl Plants 苹果数据集 mdgolden_eg_gene 的 GDDH13 基因 ID（MD16G0001xxx 段）
  与 GDR GDDH13 v1.1 本地 ID（MD16G1000xxx 段）编号空间不重叠（抽样 200/200 无交集），
  不能直接 join；
- 两套注释坐标在同一组装（chr16 最大 ~41.4Mb 一致），用坐标重叠建桥；
- 抽样 300：92 单命中 / 33 多命中（取最大重叠）/ 175 无重叠（注释差异，如实缺失）。

流程：
1. ensembl_mdgolden_genes.tsv（BioMart 全基因坐标）↔ 本地 gddh13_gene 坐标重叠 → ensembl_bridge；
2. ensembl_mdgolden_homologs.tsv（BioMart 同源）经桥映射回本地 gene_id → ortholog。

语义纪律：orthology_not_identity（同源≠相同功能）；type 保留 Ensembl orthology_type（one2one/one2many/...）。
"""
import csv
import os
import sqlite3
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import db_arg_parser, open_db, clear_table, report, fail, stamp_etl

RAW = os.path.join(os.environ.get('ONTBREED_RAW', os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'assets', 'raw')), 'orthologs')
VER_BRIDGE = 'EnsemblPlants BioMart jun2026 rel63 coordinate bridge (GDR GDDH13 v1.1 <-> ASM211411v1)'
VER_ORTHO = 'EnsemblPlants Compara via BioMart jun2026 rel63'
SPECIES = {
    'Prunus persica': {
        'id': 'Prunus persica gene stable ID',
        'type': 'Prunus persica homology type',
        'perc': '%id. target Prunus persica gene identical to query gene',
    },
    'Arabidopsis thaliana': {
        'id': 'Arabidopsis thaliana gene stable ID',
        'type': 'Arabidopsis thaliana homology type',
        'perc': '%id. target Arabidopsis thaliana gene identical to query gene',
    },
}


def nchrom(c):
    c = str(c).replace('Chr', '').replace('chr', '')
    return c.lstrip('0') or '0'


def main():
    ap = db_arg_parser()
    args = ap.parse_args()
    genes_tsv = os.path.join(RAW, 'ensembl_mdgolden_genes.tsv')
    hom_tsv = os.path.join(RAW, 'ensembl_mdgolden_homologs.tsv')
    if not os.path.exists(genes_tsv):
        fail('load_orthologs', 'missing ' + genes_tsv)
    if not os.path.exists(hom_tsv):
        fail('load_orthologs', 'missing ' + hom_tsv)
    con = open_db(args.db)
    con.execute('''CREATE TABLE IF NOT EXISTS ensembl_bridge (
        gene_id TEXT NOT NULL, ensembl_gene_id TEXT NOT NULL,
        overlap_bp INTEGER, n_candidates INTEGER,
        mapping_type TEXT NOT NULL DEFAULT 'coordinate_overlap',
        source_version TEXT NOT NULL)''')
    con.execute('CREATE INDEX IF NOT EXISTS idx_bridge_gene ON ensembl_bridge(gene_id)')
    con.execute('CREATE INDEX IF NOT EXISTS idx_bridge_ens ON ensembl_bridge(ensembl_gene_id)')
    clear_table(con, 'ensembl_bridge')
    clear_table(con, 'ortholog')

    # 1) 坐标桥
    ens = {}
    with open(genes_tsv, encoding='utf-8') as f:
        rd = csv.reader(f, delimiter='\t')
        next(rd)
        for row in rd:
            if len(row) < 4 or not row[2].isdigit():
                continue
            ens.setdefault(str(row[1]), []).append((int(row[2]), int(row[3]), row[0]))
    for v in ens.values():
        v.sort()
    local = con.execute('SELECT gene_id, chr, start, end FROM gddh13_gene').fetchall()
    n1 = nmulti = nzero = 0
    bridge = {}   # ens_id -> local gene_id
    dist = {}
    for r in local:
        chrom = nchrom(r['chr'])
        cands = []
        for a, b, gid in ens.get(chrom, []):
            if b < r['start']:
                continue
            if a > r['end']:
                break
            ov = min(b, r['end']) - max(a, r['start'])
            if ov > 0:
                cands.append((ov, gid))
        dist[len(cands)] = dist.get(len(cands), 0) + 1
        if not cands:
            nzero += 1
            continue
        cands.sort(reverse=True)
        best_ov, best_gid = cands[0]
        if len(cands) == 1:
            n1 += 1
        else:
            nmulti += 1
        con.execute('INSERT INTO ensembl_bridge VALUES (?,?,?,?,?,?)',
                    (r['gene_id'], best_gid, best_ov, len(cands), 'coordinate_overlap', VER_BRIDGE))
        bridge[best_gid] = r['gene_id']
    con.commit()

    # 2) 同源经桥映射
    seen = set()
    n_ortho = 0
    with open(hom_tsv, encoding='utf-8') as f:
        rd = csv.reader(f, delimiter='\t')
        header = next(rd)
        idx = {name: i for i, name in enumerate(header)}
        for row in rd:
            if len(row) < len(header):
                continue
            src = row[idx['Gene stable ID']]
            local_id = bridge.get(src)
            if not local_id:
                continue
            for sp, cols in SPECIES.items():
                tgt = row[idx[cols['id']]] if cols['id'] in idx else ''
                if not tgt:
                    continue
                otype = row[idx[cols['type']]] if cols['type'] in idx else ''
                perc = row[idx[cols['perc']]] if cols['perc'] in idx else ''
                k = (local_id, sp, tgt)
                if k in seen:
                    continue
                seen.add(k)
                try:
                    score = float(perc) if perc else None
                except ValueError:
                    score = None
                con.execute('INSERT INTO ortholog VALUES (?,?,?,?,?,?)',
                            (local_id, sp, tgt, otype or 'ortholog', score, VER_ORTHO))
                n_ortho += 1
    con.commit()

    counts = {
        'ensembl_bridge': con.execute('SELECT COUNT(*) FROM ensembl_bridge').fetchone()[0],
        'ortholog': n_ortho,
        'ortholog_genes_apple': con.execute('SELECT COUNT(DISTINCT gene_id) FROM ortholog').fetchone()[0],
        'ortholog_prunus': con.execute("SELECT COUNT(*) FROM ortholog WHERE species='Prunus persica'").fetchone()[0],
        'ortholog_arabidopsis': con.execute("SELECT COUNT(*) FROM ortholog WHERE species='Arabidopsis thaliana'").fetchone()[0],
    }
    samples = [dict(r) for r in con.execute('SELECT * FROM ortholog LIMIT 3')]
    stamp_etl(con, 'load_orthologs')
    con.close()
    report('load_orthologs', counts, samples,
           warnings=['orthology_not_identity：同源≠相同功能；type=Ensembl orthology_type（one2one/one2many/many2many）；'
                     '桥接为坐标重叠（同一组装 ASM211411v1），多命中取最大重叠；'
                     'bridge 1:1=%d 多命中=%d 无重叠=%d' % (n1, nmulti, nzero)])


if __name__ == '__main__':
    main()
