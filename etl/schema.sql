-- OntBreeding v2.3 实例层扩展表（P0/P1）
-- 不动原 13 张表；所有新表带 source_version，谓词语义纪律见 data_plan.md / instance_layer_design.md
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS gene_domain (
  gene_id        TEXT NOT NULL,
  ipr            TEXT NOT NULL,
  name           TEXT,                 -- InterPro 条目名（本地文件无则留空，可后续 enrich）
  signature      TEXT,                -- 原始签名 accession（PF/SSF/G3DSA 等）
  method         TEXT,                -- HMMPfam / Gene3D / superfamily ...
  evalue         TEXT,
  source_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gene_domain_gene ON gene_domain(gene_id);
CREATE INDEX IF NOT EXISTS idx_gene_domain_ipr  ON gene_domain(ipr);

CREATE TABLE IF NOT EXISTS ipr_go (
  ipr    TEXT NOT NULL,
  go_id  TEXT NOT NULL,
  UNIQUE(ipr, go_id)
);
CREATE INDEX IF NOT EXISTS idx_ipr_go_go ON ipr_go(go_id);

CREATE TABLE IF NOT EXISTS gene_kegg (
  gene_id        TEXT NOT NULL,
  ko             TEXT,               -- 来自 orthologs 文件；仅通路文件有记录时可为空
  pathway_id     TEXT,               -- 来自 pathways 文件；仅直系同源记录时可为空
  ko_name        TEXT,
  source_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gene_kegg_gene ON gene_kegg(gene_id);
CREATE INDEX IF NOT EXISTS idx_gene_kegg_ko  ON gene_kegg(ko);

CREATE TABLE IF NOT EXISTS kegg_pathway (
  id   TEXT PRIMARY KEY,
  name TEXT
);

CREATE TABLE IF NOT EXISTS gene_exon (
  gene_id        TEXT NOT NULL,
  transcript_id  TEXT NOT NULL,
  exon_no        INTEGER NOT NULL,
  start          INTEGER NOT NULL,
  end            INTEGER NOT NULL,
  source_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_gene_exon_gene ON gene_exon(gene_id);
CREATE INDEX IF NOT EXISTS idx_gene_exon_tx   ON gene_exon(transcript_id);

CREATE TABLE IF NOT EXISTS transcript_structure (
  transcript_id  TEXT PRIMARY KEY,
  gene_id        TEXT NOT NULL,
  chr            TEXT,
  start          INTEGER,
  end            INTEGER,
  strand         TEXT,
  bio_type       TEXT,               -- mRNA / ncRNA / rRNA / tRNA ...
  exon_count     INTEGER,
  source_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ts_gene ON transcript_structure(gene_id);

CREATE TABLE IF NOT EXISTS trait_term (
  term     TEXT NOT NULL,            -- 标准术语（性状描述）
  co_id    TEXT NOT NULL,            -- CO_370:0000xxx（variable id）
  variable TEXT,                     -- 变量名（如 ColorR10_Obser_per）
  unit     TEXT,                     -- 尺度/单位描述
  ontology TEXT NOT NULL DEFAULT 'CO_370',
  status   TEXT NOT NULL DEFAULT 'candidate',   -- candidate / validated（须人工审）
  UNIQUE(co_id)
);
CREATE INDEX IF NOT EXISTS idx_trait_term_term ON trait_term(term);

CREATE TABLE IF NOT EXISTS literature_edge (
  gene_id      TEXT NOT NULL,
  trait_term   TEXT NOT NULL,
  pmid         TEXT NOT NULL,
  sentence     TEXT,
  method       TEXT NOT NULL DEFAULT 'abstract_cooccurrence',
  score        REAL,
  source_version TEXT NOT NULL DEFAULT 'europepmc',
  UNIQUE(gene_id, trait_term, pmid)
);
CREATE INDEX IF NOT EXISTS idx_lit_gene  ON literature_edge(gene_id);
CREATE INDEX IF NOT EXISTS idx_lit_trait ON literature_edge(trait_term);

CREATE TABLE IF NOT EXISTS ortholog (
  gene_id        TEXT NOT NULL,
  species        TEXT,
  ortholog_id    TEXT NOT NULL,
  type           TEXT NOT NULL DEFAULT 'ortholog',   -- ortholog / paralog / ohnolog ...
  score          REAL,
  source_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_ortholog_gene ON ortholog(gene_id);

CREATE TABLE IF NOT EXISTS expression (
  gene_id   TEXT NOT NULL,
  sample    TEXT NOT NULL,
  value     REAL,
  dataset   TEXT NOT NULL,
  UNIQUE(gene_id, sample, dataset)
);

-- R2-2: Ensembl 坐标桥（GDR GDDH13 v1.1 基因 ID <-> Ensembl ASM211411v1 基因 ID）
-- 两套注释同组装但编号空间不重叠，用坐标重叠建桥（多命中取最大重叠）
CREATE TABLE IF NOT EXISTS ensembl_bridge (
  gene_id        TEXT NOT NULL,   -- 本地 gddh13_gene.gene_id
  ensembl_gene_id TEXT NOT NULL,  -- Ensembl mdgolden_eg_gene ID
  overlap_bp     INTEGER,
  n_candidates INTEGER,
  mapping_type   TEXT NOT NULL DEFAULT 'coordinate_overlap',
  source_version TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bridge_gene ON ensembl_bridge(gene_id);
CREATE INDEX IF NOT EXISTS idx_bridge_ens ON ensembl_bridge(ensembl_gene_id);

-- R2-3: STRING 蛋白互作（证据渠道分列，禁止统称物理互作）
CREATE TABLE IF NOT EXISTS protein_interaction (
  gene_a      TEXT NOT NULL,
  gene_b      TEXT NOT NULL,
  experimental   REAL,   -- STRING channel scores 0-1000
  database_annot REAL,
  textmining     REAL,
  coexpression   REAL,
  neighborhood   REAL,
  fusion         REAL,
  combined_score REAL,
  source_version TEXT NOT NULL,
  UNIQUE(gene_a, gene_b)
);
CREATE INDEX IF NOT EXISTS idx_ppi_a ON protein_interaction(gene_a);
CREATE INDEX IF NOT EXISTS idx_ppi_b ON protein_interaction(gene_b);

-- R2-4: 品种表型观测矩阵（GDR 出版物数据集；长表）
CREATE TABLE IF NOT EXISTS phenotype (
  accession TEXT NOT NULL,
  species TEXT,
  trait TEXT NOT NULL,
  value REAL,
  unit TEXT,
  year INTEGER,
  treatment TEXT,
  replicate TEXT,
  method TEXT,
  source TEXT NOT NULL,
  UNIQUE(accession, species, trait, year, treatment, replicate, source)
);
CREATE INDEX IF NOT EXISTS idx_pheno_acc ON phenotype(accession);
CREATE INDEX IF NOT EXISTS idx_pheno_trait ON phenotype(trait);

-- R2-4b: 系谱（Howard 2021 GDR stock 表；苹果育种材料亲本）
CREATE TABLE IF NOT EXISTS pedigree (
  accession TEXT NOT NULL,
  genus TEXT,
  species TEXT,
  maternal_parent TEXT,
  paternal_parent TEXT,
  source TEXT NOT NULL,
  UNIQUE(accession, source)
);
CREATE INDEX IF NOT EXISTS idx_pedigree_acc ON pedigree(accession);

-- R3: 基因型矩阵（GDR 出版物数据集；此前仅入系谱/表型，SNP 基因型被跳过 -> 现补）
-- dosage = 观测判型 homo-A=0 / het=1 / homo-B=2；缺失不插补。A/B 方向按各数据集 reference 基线，跨数据集不可直接合并。
CREATE TABLE IF NOT EXISTS genotype_source (
  dataset TEXT PRIMARY KEY, species TEXT, file TEXT, sheet TEXT,
  n_samples INTEGER, n_markers INTEGER, n_calls INTEGER, n_markers_with_pos INTEGER,
  source_version TEXT
);
CREATE TABLE IF NOT EXISTS genotype_marker (
  marker_id INTEGER PRIMARY KEY, dataset TEXT NOT NULL, marker_name TEXT NOT NULL,
  gdr_name TEXT, landmark TEXT, pos_start INTEGER, pos_stop INTEGER, resolved INTEGER DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_gtmarker_ds_name ON genotype_marker(dataset, marker_name);
CREATE TABLE IF NOT EXISTS genotype_call (
  dataset TEXT NOT NULL, marker_id INTEGER NOT NULL, sample TEXT NOT NULL,
  genotype TEXT, dosage INTEGER
);
CREATE INDEX IF NOT EXISTS idx_gtcall_marker ON genotype_call(dataset, marker_id);
CREATE INDEX IF NOT EXISTS idx_gtcall_sample ON genotype_call(dataset, sample);

-- R4: 文献摘要缓存（Europe PMC core）；abstract_only，非全文断言；pmcid 非空可续取全文
CREATE TABLE IF NOT EXISTS literature_doc (
  pmid TEXT PRIMARY KEY, title TEXT, abstract TEXT, pmcid TEXT, doi TEXT,
  year INTEGER, journal TEXT, cited_by INTEGER, source_version TEXT, fetched_at TEXT
);
