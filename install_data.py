#!/usr/bin/env python3
"""OntBreeding v2 数据安装脚本（与插件本体分离发布）

插件本体（本目录）不含数据。本脚本把空库建成与本项目当前一致的 2.5 GB / 39 表知识库。

使用：
    python install_data.py            # 全量：检查 → 下载可自动化源 → 引导手动源 → ETL → 自检
    python install_data.py --check    # 只做环境检查
    python install_data.py --skip-download   # 数据已就位（raw/ 齐全）只跑 ETL

数据来源分三类：
  A. 可脚本化下载（Europe PMC 摘要/全文、GEO 表达矩阵、TAIR GAF、CropOntology）
  B. 需用户自行下载（GDR publication_datasets 的 xlsx/基因模型——网站无稳定直链，
     请在 https://www.rosaceae.org/publication_datasets 检索后放进对应 raw/ 目录；
     清单见下 MANUAL_SOURCES）
  C. 需个人令牌（Genesys PGR 护照数据——向 helpdesk@genesys-pgr.org 申请，
     把 token 写入 ../ontbreed-v2-data/genesys_token.txt）

许可纪律：GDR/KEGG/REFPOP/文献全文各有学术使用条款（见 etl/sources.json），
仅本地学术研究；不得二次分发数据文件本身。
"""
import os, sys, json, time, urllib.request, hashlib, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.environ.get('ONTBREED_DATA', os.path.join(os.path.dirname(HERE), 'ontbreed-v2-data'))
RAW = os.path.join(DATA, 'raw')
DB = os.path.join(DATA, 'ontbreed.sqlite')
ETL = os.path.join(HERE, 'etl')

# A 类：可脚本化下载（url, 落盘相对 raw/ 的路径）
AUTO_SOURCES = [
    ('https://www.ebi.ac.uk/europepmc/webservices/rest/search', None),  # 走 API，不落单文件
    ('https://ftp.ebi.ac.uk/pub/databases/GO/goa/Arabidopsis_thaliana/goa_arabidopsis.gaf.gz',
     'gaf/goa_arabidopsis.gaf.gz'),
    ('https://cropontology.org/ontology/CO_370/traits', 'cropontology/CO_370-traits.json'),
]

# B 类：手动下载清单（在 GDR 站内搜索后下载到 raw/ 对应目录）
MANUAL_SOURCES = [
    ('GDR → publication_datasets → "Howard 2021 apple pedigree/genotype"',
     ['raw/phenotype/Howard_2021_Horticulture_Research.xlsx',
      'raw/phenotype/Phenotypic_and_Genotypic_data_Stijn_Vanderzande.xlsx']),
    ('GDR → publication_datasets → "Crump cherry"',
     ['raw/phenotype/Crump_frontiers_supplementary_phen_gen_data_v2.xlsx']),
    ('GDR → publication_datasets → NIAB apple multiparental',
     ['raw/publication_datasets/mcl_template_genotype NIAB apple pop.xlsx',
      'raw/publication_datasets/map(qtl)_data_template NIAB V2.xlsx',
      'raw/publication_datasets/phenotype_data_NIAB_apple V2.xlsx']),
    ('GDR → GDDH13 v1.1 下载页（基因模型/InterPro/KEGG）',
     ['raw/gdr/GDDH13_v1.1_gene_models_20170612.gff3.gz',
      'raw/gdr/GDDH13_v1.1_interpro.txt.tar.gz',
      'raw/gdr/GDDH13_v1.1_KEGG-orthologs.txt.gz',
      'raw/gdr/GDDH13_v1.1_KEGG-pathways.txt.gz',
      'raw/gdr/GDDH13_v1.1_mrna.fasta.gz',
      'raw/gdr/GDDH13_v1.1_prot.fasta.gz']),
    ('GDR → QTL/marker/germplasm 数据导出（经 GDR 网站下载）',
     ['raw/gdr/gdr_qtl.tsv', 'raw/gdr/gdr_marker.tsv', 'raw/gdr/gdr_germplasm.tsv']),
]

# ETL 执行序（依赖在前）
ETL_ORDER = [
    'schema.sql', 'load_gff3.py', 'load_interpro.py', 'load_kegg.py',
    'load_co370.py', 'gen_co370_mappings.py',
    'load_phenotype.py', 'load_genotype.py', 'load_niab_pheno_pedigree.py',
    'load_phenotype_refpop.py', 'load_peach_fq_geno.py', 'load_peach_fq_pheno.py',
    'load_expression.py', 'load_expression_gse.py',
    'load_orthologs.py', 'load_ortholog_annotation_transfer.py',
    'load_literature.py', 'load_literature_abstract.py', 'load_literature_expand.py',
    'load_literature_fulltext.py', 'load_ppi.py',
]

def log(msg):
    print('[%s] %s' % (time.strftime('%H:%M:%S'), msg))

def check():
    ok = True
    log('Python: %s' % sys.version.split()[0])
    for mod in ('openpyxl', 'sqlite3'):
        try:
            __import__(mod); log('  module %s: OK' % mod)
        except ImportError:
            log('  module %s: MISSING (pip install %s)' % (mod, mod)); ok = False
    log('DATA dir: %s' % DATA)
    log('DB exists: %s' % os.path.exists(DB))
    return ok

def download(url, rel, tries=3):
    dst = os.path.join(RAW, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst) and os.path.getsize(dst) > 0:
        log('  已有 %s，跳过' % rel); return True
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'ontbreed-install/2.3 (academic)'})
            with urllib.request.urlopen(req, timeout=300) as r, open(dst, 'wb') as f:
                f.write(r.read())
            log('  下载完成 %s (%d bytes)' % (rel, os.path.getsize(dst))); return True
        except Exception as e:
            log('  重试 %d/%d %s: %s' % (i + 1, tries, rel, str(e)[:100])); time.sleep(5 * (i + 1))
    return False

def run_etl():
    for step in ETL_ORDER:
        p = os.path.join(ETL, step)
        if not os.path.exists(p):
            log('  ! 缺 ETL 步骤 %s，跳过' % step); continue
        log('ETL: %s' % step)
        if step.endswith('.sql'):
            import sqlite3
            con = sqlite3.connect(DB)
            con.executescript(open(p, encoding='utf-8').read())
            con.commit(); con.close()
            continue
        r = subprocess.run([sys.executable, p, '--db', DB], cwd=ETL,
                           capture_output=True, text=True, encoding='utf-8')
        if r.returncode != 0:
            log('  ! %s 失败（非致命，继续后续步骤）：%s' % (step, (r.stderr or r.stdout)[-300:]))
    # derived 工件（全文索引/命题，不写权威库）
    log('ETL: build_fulltext_index.py (derived)')
    subprocess.run([sys.executable, os.path.join(ETL, 'build_fulltext_index.py')],
                   capture_output=True, text=True, encoding='utf-8')

def selftest():
    r = subprocess.run([sys.executable, os.path.join(ETL, 'tests', 'test_loaded_data.py')],
                       capture_output=True, text=True, encoding='utf-8')
    print(r.stdout[-800:])
    return r.returncode == 0

def main():
    if '--check' in sys.argv:
        sys.exit(0 if check() else 1)
    check()
    os.makedirs(RAW, exist_ok=True)
    if '--skip-download' not in sys.argv:
        log('== A 类自动下载 ==')
        for url, rel in AUTO_SOURCES:
            if rel is None:
                continue
            download(url, rel)
        log('== B 类手动下载引导 ==')
        missing = []
        for hint, files in MANUAL_SOURCES:
            for f in files:
                if not os.path.exists(os.path.join(RAW, f)):
                    missing.append((hint, f))
        if missing:
            log('以下文件需手动下载（来源提示 → 落盘路径）：')
            for hint, f in missing:
                log('  %s\n    → %s' % (hint, os.path.join(RAW, f)))
            if input('raw/ 未齐，仍继续 ETL 吗？缺数据的表将为空 [y/N] ').strip().lower() != 'y':
                log('中止。补齐 raw/ 后加 --skip-download 重跑。'); return
    log('== C 类 Genesys 令牌 ==')
    tok = os.path.join(DATA, 'genesys_token.txt')
    if not os.path.exists(tok):
        log('无 genesys_token.txt：Genesys 护照数据将缺省（向 helpdesk@genesys-pgr.org 申请后写入该文件）')
    log('== ETL 全序 ==')
    run_etl()
    log('== 自检 ==')
    selftest()
    log('完成。DB: %s (%d bytes)' % (DB, os.path.getsize(DB) if os.path.exists(DB) else 0))

if __name__ == '__main__':
    main()
