# 自建数据库：拿到「全貌」

仓库只带**代码 + 知识包**。数据库由你在本机构建——用官方源、同一套 ETL、同一 schema，构建结果与作者看到的功能**完全一致**（表、字段、语义状态都一样）。

## 0. 你需要付出什么

| 项 | 参考值 |
|---|---|
| 磁盘 | 原始数据约 1.3 GB + 数据库约 2.5 GB（峰值 5 GB） |
| 下载 | 1–2 小时（EBI 单连接限速约 16 KB/s；脚本已做 8 路并发） |
| 建库 | 20–40 分钟（genotype 12M 行最慢） |
| Python | 3.9+，`pip install openpyxl` |

## 1. 目录与环境变量

```
ontbreed-v2/
├─ assets/raw/                 # 原始数据（下面每步的输入）
│  ├─ gdr/  genesys/  string/  orthologs/
│  ├─ cropontology/  publication_datasets/
   ├─ phenotype/  literature/  expression/
```

```bash
export ONTBREED_DB=$HOME/OntBreeding/ontbreed.sqlite
export ONTBREED_RAW=$PWD/assets/raw
mkdir -p assets/raw
```
（Windows PowerShell：`$env:ONTBREED_DB="..."; $env:ONTBREED_RAW="..."`）

## 2. 一键补齐（推荐）

```bash
python scripts/bootstrap.py check                 # 现状：ready / missing 清单
python scripts/bootstrap.py fetch                 # 自动下载可脚本化的源（约 120 MB）
python scripts/bootstrap.py place --from ~/Downloads   # 你手动下载的文件按文件名归位
python scripts/bootstrap.py check                 # 直到 "All required files are in place"
```

| 自动化程度 | 文件 | 说明 |
|---|---|---|
| 自动（直接下载） | STRING 三个文件（links/aliases/sequences）、桃 pep/GFF3、`tair.gaf.gz` | 官方直链，支持断点续传 |
| 半自动（手动下载 + place） | GDR 三表、GDDH13 注释五件、Genesys 10 表、Ensembl BioMart 两个 TSV、表型/基因型 xlsx、CropOntology JSON | 官方站点需要接受条款/登录/选择导出；下载后 `place` 按名归位 |
| 构建时生成 | Europe PMC 缓存、全文 XML、STRING API 缓存 | 由 `etl/load_*` 运行时抓取，无需你准备 |
| 可选 | KEGG 两文件、REFPOP 表型、480K 标记坐标、salmon quant.sf | 缺失不影响核心功能 |

`place` 会忽略文件名不匹配的文件；`check` 只把**必需**文件缺失算失败（可选/生成类不计）。



| # | 来源 | 下载到 | 许可 |
|---|---|---|---|
| 1 | GDR：苹果种质 `gdr_germplasm_malus_x_domestica.tsv`、QTL `gdr_qtl_gwas_all_rosaceae.tsv`、标记 `gdr_markers_malus_x_domestica.tsv` | `assets/raw/gdr/` | GDR 学术使用 |
| 2 | GDR：GDDH13 v1.1 基因模型 `GDDH13_v1.1_gene_models_20170612.gff3.gz`、蛋白 `GDDH13_v1.1_prot.fasta.gz`、SwissProt 比对 `GDDH13_v1.1_vs_swissprot.xlsx`、InterPro `GDDH13_v1.1_interpro.txt.tar.gz` | `assets/raw/gdr/` | GDR / InterPro |
| 3 | KEGG 注释 `GDDH13_v1.1_KEGG-orthologs.txt.gz` + `-pathways.txt.gz` | `assets/raw/gdr/` | **KEGG 学术非商用**；可跳过 |
| 4 | CropOntology CO_370 `CO_370-variables.json` | `assets/raw/cropontology/` | CC BY |
| 5 | Genesys 护照（10 个 genus 的 MCPD 导出 `genesys_passport_*.tsv`） | `assets/raw/genesys/` | Genesys 条款，需自行接受 |
| 6 | Ensembl BioMart 苹果↔桃/拟南芥同源导出 `ensembl_mdgolden_genes.tsv`、`ensembl_mdgolden_homologs.tsv` | `assets/raw/` | Ensembl 开放 |
| 7 | STRING v12.0 taxid 3750：`3750.protein.links/aliases/sequences.v12.0` | `assets/raw/string/` | CC BY 4.0 |
| 8 | GDR publication_datasets：Howard 2021、Vanderzande 8K、Crump 樱桃、NIAB、桃 FQ `tfGDR1048_FQ.xlsx` | `assets/raw/publication_datasets/`（部分 xlsx 放 `assets/raw/`） | GDR 学术使用 |
| 9 | Europe PMC REST（按脚本自动抓取，缓存在 `assets/raw/literature/`） | 自动 | 开放 API |
| 10 | GO/TAIR `tair.gaf.gz` | `assets/raw/orthologs/` | CC BY 4.0 |
| 11 | NCBI GEO `GSE345841_GDDH13_featureCounts_raw_counts_21libraries.tsv.gz` | `assets/raw/expression/` | GEO 公开 |
| 12 | REFPOP 品质表型 `P8_OOF_PREDICTIONS_v1.tsv` | `assets/raw/phenotype/refpop/` | **未再分发**，需向作者获取；可跳过 |

完整机器可读清单见 [`etl/sources.json`](../etl/sources.json)（含 upstream URL、版本、许可、写入表、入库日期）。

## 3. 构建顺序（实际 etl_stamp 顺序）

```bash
# ① 基础：GDR 三表 + Genesys 护照 + GDDH13 基因模型 + 索引（会新建/覆盖库）
python build_engine.py

# ② 基因注释（SwissProt 比对）
python build_gene_annot.py

# ③ 结构域 / GO / KEGG / 性状词表
python etl/load_interpro.py
python etl/load_kegg.py          # 可跳过：跳过则通路 tab 为空（省略合规风险）
python etl/load_co370.py

# ④ 同源 + 注释移植 + 功能关联
python etl/load_orthologs.py
python etl/load_ortholog_annotation_transfer.py
python etl/load_ppi.py

# ⑤ 表型 / 系谱 / 基因型
python etl/load_phenotype.py
python etl/load_phenotype_refpop.py          # 可选
python etl/load_genotype.py                  # 12M 行，最慢
python etl/load_niab_pheno_pedigree.py

# ⑥ 表达
python etl/load_expression.py
python etl/load_expression_gse.py

# ⑦ 文献（抓取 + 入库，网络操作）
python etl/load_literature.py
python etl/load_literature_expand.py
python etl/load_literature_abstract.py
python etl/load_literature_fulltext.py
```

每个 loader 结束会打印 `{loader, tables, samples, status}`，并写入 `etl_stamp`（版本号递增，查询缓存据此失效）。

## 4. 校验：和参考值对一遍

```bash
python scripts/verify_db.py
```

参考输出（关键行）：

```
gddh13_gene         52741
gdr_qtl             32656
gdr_marker         292269
ortholog            34435
protein_interaction 246495
phenotype           41890
literature_edge      1734
gene_domain        213479
genotype_call    12249048
```

`--strict` 模式下任一必需表缺失或偏离 20% 即退出 1。`gene_kegg`/`kegg_pathway` 缺失会标 `skipped(KEGG)`，不算失败。

## 5. 放进用户数据目录

```bash
# 不要把数据库放进插件源码目录
mkdir -p "$HOME/OntBreeding" && cp <你的库> "$HOME/OntBreeding/ontbreed.sqlite"
```
或 `export ONTBREED_DB=/任意路径/ontbreed.sqlite` 再重启 DSH。用户数据库在插件目录之外，升级或删除插件不会误删。

启动后 `/plugin/ontbreed-v2/meta` 应显示 `dataCoverage` 各项非零；科学图谱「全景总览」应看到 13 类实体计数。

## 6. 常见问题

| 现象 | 处理 |
|---|---|
| `load_genotype` 很慢/内存高 | 正常（1200 万行）；确保 `PRAGMA` 已由 `common.open_db` 设置 |
| GDR 下载需要登录/条款 | 在 GDR 网页接受条款后导出 TSV；文件名保持上表不变 |
| Genesys 无权限 | 跳过 10 个 genesys 表，种质检索仍可用 GDR 45,974 条 |
| KEGG 不想碰 | 跳过 `load_kegg.py`，其余不受影响 |
| 想少占空间 | 删 `genotype_call`（528 MB）、`expression`（52 MB）、`gene_exon`（20 MB）三表，其余功能不变 |
| 校验偏差 20%+ | 多半是源数据版本更新（GDR 会增量），看 `date` 列与 `etl/sources.json` |

## Known gaps（构建后依然存在的研究缺口）
1. 需冷量等 CxF 遗传图 QTL 不在 GDDH13 坐标上（需 liftover）。
2. STRING 只覆盖 12% 苹果蛋白（精确序列桥）。
3. 果实品质大群体评价（糖/酸/硬度）数据不足。
4. 单标记关联未建模群体结构（`association_not_causation`）。
5. 中文性状名不参与 `/resolve`（走 `/search`）。

---

*构建完成后，你与作者看到的是同一套表、同一套语义状态；差异只在「你是否加载了 KEGG / 基因型 / 表达」这几张可选表。*
