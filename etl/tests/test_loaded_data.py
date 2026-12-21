"""实例层扩展数据的自检：行数 + 抽样断言 + 引用完整性。
运行：python etl/tests/test_loaded_data.py（只读，不写入）。"""
import os
import sqlite3
import sys

DB = os.environ.get('ONTBREED_DB', '')

CHECKS = []


def check(name, cond, extra=''):
    CHECKS.append((name, bool(cond)))
    print(('PASS' if cond else 'FAIL') + '  ' + name + ('  | ' + str(extra) if extra else ''))


def main():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    one = lambda q, a=(): con.execute(q, a).fetchone()[0]

    # 行数断言
    check('gene_domain > 100k', one('SELECT COUNT(*) FROM gene_domain') > 100000, one('SELECT COUNT(*) FROM gene_domain'))
    check('ipr_go > 1000', one('SELECT COUNT(*) FROM ipr_go') > 1000)
    check('gene_kegg > 10k', one('SELECT COUNT(*) FROM gene_kegg') > 10000)
    check('kegg_pathway = 410', one('SELECT COUNT(*) FROM kegg_pathway') == 410)
    check('gene_exon > 100k', one('SELECT COUNT(*) FROM gene_exon') > 100000)
    check('transcript_structure = 52741 (全基因)', one('SELECT COUNT(*) FROM transcript_structure') == 52741)
    check('trait_term = 53 (CO_370)', one('SELECT COUNT(*) FROM trait_term') == 53)
    check('literature_edge > 0', one('SELECT COUNT(*) FROM literature_edge') > 0)

    # 引用完整性：新表 gene_id 必须落在 gddh13_gene
    check('gene_domain.gene_id 全部已知', one('SELECT COUNT(*) FROM gene_domain WHERE gene_id NOT IN (SELECT gene_id FROM gddh13_gene)') == 0)
    check('gene_kegg.gene_id 全部已知', one('SELECT COUNT(*) FROM gene_kegg WHERE gene_id NOT IN (SELECT gene_id FROM gddh13_gene)') == 0)
    check('gene_exon.gene_id 全部已知', one('SELECT COUNT(*) FROM gene_exon WHERE gene_id NOT IN (SELECT gene_id FROM gddh13_gene)') == 0)
    check('ipr_go 有对应 gene_domain', one('SELECT COUNT(*) FROM ipr_go WHERE ipr NOT IN (SELECT DISTINCT ipr FROM gene_domain)') == 0)

    # 格式断言
    check('ipr_go.go_id 均为 GO: 格式', one("SELECT COUNT(*) FROM ipr_go WHERE go_id NOT LIKE 'GO:%'") == 0)
    check('gene_kegg.ko 均为 K 编号或为空', one("SELECT COUNT(*) FROM gene_kegg WHERE ko IS NOT NULL AND ko NOT LIKE 'K%'") == 0)
    check('trait_term 全部 candidate', one("SELECT COUNT(*) FROM trait_term WHERE status != 'candidate'") == 0)
    # R2_04：允许功能性方法标注（abstract_cooccurrence_functional / fulltext_functional），
    # 二者也必须带非共现语义后缀，不得退回裸 cooccurrence 之外的未标注方法
    check('literature 方法均标注语义（cooccurrence 或 functional 后缀）',
          one("SELECT COUNT(*) FROM literature_edge WHERE method NOT LIKE 'abstract_cooccurrence%' AND method NOT LIKE '%_functional'") == 0)

    # 抽样一致性：外显子坐标落在基因坐标内（抽 500 条）
    bad = one('''SELECT COUNT(*) FROM (
                   SELECT e.rowid AS rid FROM gene_exon e JOIN gddh13_gene g ON g.gene_id=e.gene_id
                   WHERE e.start < g.start OR e.end > g.end LIMIT 500)''')
    check('抽样 500 外显子均在基因坐标内', bad == 0, 'bad=' + str(bad))

    # 语义字段：source_version 必填
    check('gene_domain.source_version 非空', one("SELECT COUNT(*) FROM gene_domain WHERE source_version IS NULL") == 0)

    # ---- R2 扩展层：同源 / PPI / 表型 ----
    check('ortholog > 10k', one('SELECT COUNT(*) FROM ortholog') > 10000, one('SELECT COUNT(*) FROM ortholog'))
    check('ortholog 物种为桃/拟南芥', one("SELECT COUNT(*) FROM ortholog WHERE species NOT IN ('Prunus persica','Arabidopsis thaliana')") == 0)
    check('ortholog.type 保留 Ensembl orthology_type', one("SELECT COUNT(*) FROM ortholog WHERE type NOT LIKE 'ortholog_%'") == 0)
    check('ortholog.source_version 非空', one("SELECT COUNT(*) FROM ortholog WHERE source_version IS NULL") == 0)
    check('ortholog.gene_id 全部已知', one('SELECT COUNT(*) FROM ortholog WHERE gene_id NOT IN (SELECT gene_id FROM gddh13_gene)') == 0)
    check('ensembl_bridge > 10k', one('SELECT COUNT(*) FROM ensembl_bridge') > 10000, one('SELECT COUNT(*) FROM ensembl_bridge'))
    check('bridge 重叠 bp > 0', one('SELECT COUNT(*) FROM ensembl_bridge WHERE overlap_bp IS NULL OR overlap_bp <= 0') == 0)
    check('protein_interaction > 500', one('SELECT COUNT(*) FROM protein_interaction') > 500, one('SELECT COUNT(*) FROM protein_interaction'))
    check('PPI 不含自互作', one('SELECT COUNT(*) FROM protein_interaction WHERE gene_a = gene_b') == 0)
    check('PPI 基因全部已知', one('SELECT COUNT(*) FROM protein_interaction WHERE gene_a NOT IN (SELECT gene_id FROM gddh13_gene) OR gene_b NOT IN (SELECT gene_id FROM gddh13_gene)') == 0)
    check('PPI source_version 区分直连/转移', one("SELECT COUNT(*) FROM protein_interaction WHERE source_version NOT LIKE '%transferred%' AND source_version NOT LIKE '%direct%'") == 0)
    check('PPI 直连边为苹果 taxid 3750', one("SELECT COUNT(*) FROM protein_interaction WHERE source_version LIKE '%direct%' AND source_version NOT LIKE '%3750%'") == 0)
    check('PPI 直连边规模', one("SELECT COUNT(*) FROM protein_interaction WHERE source_version LIKE '%direct%'") > 200000, one("SELECT COUNT(*) FROM protein_interaction WHERE source_version LIKE '%direct%'"))
    check('phenotype > 10k', one('SELECT COUNT(*) FROM phenotype') > 10000, one('SELECT COUNT(*) FROM phenotype'))
    check('phenotype 物种非空', one('SELECT COUNT(*) FROM phenotype WHERE species IS NULL') == 0)
    check('phenotype.value 非空', one('SELECT COUNT(*) FROM phenotype WHERE value IS NULL') == 0)
    check('phenotype.source 非空', one('SELECT COUNT(*) FROM phenotype WHERE source IS NULL') == 0)
    # 桥-同源一致性：有 ortholog 的本地基因必须过 bridge
    check('ortholog 基因均过坐标桥', one('SELECT COUNT(*) FROM ortholog WHERE gene_id NOT IN (SELECT gene_id FROM ensembl_bridge)') == 0)
    # 系谱
    check('pedigree >= 502 (Howard 2021 + 扩展)', one('SELECT COUNT(*) FROM pedigree') >= 502, one('SELECT COUNT(*) FROM pedigree'))
    check('pedigree 为苹果材料', one("SELECT COUNT(*) FROM pedigree WHERE genus != 'Malus'") == 0)
    check('pedigree.source 非空', one('SELECT COUNT(*) FROM pedigree WHERE source IS NULL') == 0)

    con.close()
    fails = sum(1 for _, ok in CHECKS if not ok)
    print('\n== %d/%d passed ==' % (len(CHECKS) - fails, len(CHECKS)))
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()
