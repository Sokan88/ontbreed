# OntBreeding v3.0 — 果树育种科研工作台（DSH 插件）

> 把果树育种的真实数据、本体知识与证据链放进 DeepSeekHarness：**三层视角**看知识——全景看版图 → 主题进问题 → 单实体查证据。
> Harness 是唯一 Agent Controller；插件不持模型 key、不做第二个 Agent 循环，只做**只读数据 API + 薄 UI + 结构化校验入口**。

> **v3.0.0-rc.1 状态（2026-12-19）**：候选发行版，供下载/安装/科研测试。**尚待完成**：全新 Windows 独立安装验收；真实模型回合/原生隔离活体验收（须在目标机器与已配置 provider 的工作台完成，另行回执）。代码 MIT；知识包含作者整理（CC BY 4.0）与第三方短引文（仅供引用、不随包再授权，见 [NOTICE](NOTICE)）。内部 enriched 图谱/路线档案（owner_pending）暂不随包。

[![License: MIT](https://img.shields.io/badge/code-MIT-blue.svg)](LICENSE)
[![Knowledge pack: CC BY 4.0](https://img.shields.io/badge/knowledge%20pack-CC%20BY%204.0-green.svg)](NOTICE)

---

## 快速开始：Windows 默认真实科研（Data-Complete 候选）

本候选内附 Zenodo 14191209 三份原始工作簿（CC BY 4.0，见 NOTICE），无需等待 Dataverse 或 Zenodo 在线下载。安装器真实解析并注册表型、气象与土壤数据；核验原始字节、逐行入库与科研计算。Windows DSH 实际界面仍需验收。

1. 已安装 DeepSeek Harness 并启动过一次，Python 3.10+（建议 3.12）。解压 GitHub 发行源码到永久目录。
2. 执行 `powershell -ExecutionPolicy Bypass -File .\install.ps1`。如使用非 desktop profile，附 `-Profile <实际名称>`。默认科研数据保存在用户目录的 `OntBreeding/DataComplete/` 下，不覆盖既有科研库。
3. 只有日志显示 `INSTALL_PASS` 且 `DEFAULT_RESEARCH_DATA_AND_TASK_READY` 才说明默认数据及实际计算通过；重启 DSH，点击 OntBreeding 的“默认真实科研”，选择数据中真实存在的国家/年份范围，设置 SSC 阈值，执行计算，打开源树观测及复现回执。
4. `-SkipData` 仅装软件；`-LegacyFullData` / `-Minimal` 保留旧版资源流程。其他历史图谱、QTL、基因型、表达库及真实模型研究仍需各自的数据和权限；不冒充已接入。默认任务不需要模型 key。

详细见 [Data-Complete 实施说明](docs/DATA_COMPLETE.md)。

## 模型配置（用你自己的模型）
插件**不持**任何模型 key/Token/Cookie，不做第二 Agent 循环。研究智能来自你已在 DeepSeek Harness 中配置的模型：
1. 在 DeepSeek Harness 设置中配置你的 provider（API Key 只填在你自己的 Host 配置里，仓库不含任何密钥）。
2. 新建会话直接提科研问题；Harness 是唯一 Agent Controller，插件提供只读数据 API + 薄 UI + 结构化校验入口。
3. 真实公开文献检索走 Europe PMC，返回为**元数据匹配，非语义证据**；结论须回到原始数据与人工裁决。

## 数据：自动 vs 需人工（不做“全部自动接入”的宣称）
- **自动可直连**：STRING(CC BY 4.0)、Ensembl Plants(开放)、GO/TAIR(CC BY 4.0)。
- **需按官方来源人工获取**：GDR/GDDH13、Genesys 种质护照、Howard 2021 系谱、GEO 表达；`python scripts/bootstrap.py check` 逐项列出，`place --from <目录>` 放入即可。**KEGG 不随包分发**（商用需授权）。
- 未接入的资源不会伪造；缺口如实显示（BLOCKED/空），你能提出新问题、改条件重算并查看真实证据。

## 它能做什么

| 视图 | 你得到什么 | 数据来源 |
|---|---|---|
| **科学图谱 · 全景总览** | 13 类实体 × 11 类关系的宏观数据地图（计数实时聚合）；点节点看规模+样本，点边看语义状态 | 本地 SQLite 实时聚合 |
| **科学图谱 · 主题导航** | 六个科学主题（育种目标/种质资源/遗传基础/育种方法/分子育种/育种评价），每个主题只发真实查询，缺口如实显示 | QTL/GWAS、种质、方法知识包 |
| **科学图谱 · 关系图谱** | 以任意实体为中心的关系网络；真实契约边（谓词/证据类型/生成方法/语义状态/置信度/来源版本），点边看证据与限制，可展开第二环 | `/relations` 契约 |
| **科研数据** | 种质检索→护照/系谱/表型；QTL/GWAS 位点清单；性状概念展开；区间候选基因表 | GDR、Genesys、Howard 2021 |
| **知识探索** | 本体条目浏览（知识体系 / 科学机制）、育种方法专业知识页（原理/条件/过程/限制） | `pack_publish/` 知识包 |
| **列表分析** | 自有基因列表 → 表达汇总 + GO/KEGG 富集 + 导出 TSV | 本地表达矩阵 |
| **设置 → 开发者调试** | 本体全图（力导向）、映射审核（通过/拒绝/撤销，双写+审计日志+mtime 乐观锁）、规则登记 | 知识包 + `mappings.json` |

**语义纪律**（写进数据契约，不是口号）：同源 ≠ 同功能（`orthology_not_identity`）；统计关联 ≠ 因果（`association_not_causation`）；STRING 是功能关联网络 ≠ 物理互作（`functional_association_not_physical_interaction`）；注释 ≠ 功能验证（`annotation_not_function`）；区间重叠 ≠ 同一基因（`candidate_interval_overlap_not_causal`）；文献共现 ≠ 结论（`cooccurrence_not_claim`）。

## 安装

完整步骤见 [docs/INSTALL_GUIDE.md](docs/INSTALL_GUIDE.md)，这里是最短路径（仓库：https://github.com/Sokan88/ontbreed ）：

```powershell
git clone https://github.com/Sokan88/ontbreed.git OntBreeding   # 或 GitHub 页 Code ▸ Download ZIP
cd OntBreeding
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

`install.ps1` 默认安装 REFPOP 并运行实际计算门禁，注册插件，并打印明确状态（INSTALL_PASS / INSTALLED_NEED_DATA / DATA_BUILD_FAILED / HOST_NOT_REGISTERED / FAIL）；任何关键步骤失败都不会显示成功。等价手工注册：`python scripts/link_plugin.py --repo <目录>`。

**依赖**：DSH（已启动过一次以生成 profile）；Python 3.9+（建库用 openpyxl，数据查询全本地）。旧版全量建库（显式 `-LegacyFullData`）需获取其他资源；默认 REFPOP 不依赖全量库。

> 数据获取与本地构建：[docs/INSTALL_GUIDE.md](docs/INSTALL_GUIDE.md)。全新 Windows 安装与真实模型验收仍待完成（见 docs/LIMITATIONS_AND_BLOCKERS.md）。

## 拿到「全貌」：资源管理器，不是快照下载

装好插件后，**知识包（本体条目、方法页、规则）立即可用**；真实的基因 / QTL / 种质 / 表型 / 文献需要数据库。仓库和发布包**不含**数据库、原始资源或内嵌大数据页面（许可，见 [NOTICE](NOTICE)）。Round 28 起，`/knowledge_tree_data`、`/breeding_graph_data`、`/knowledge_tree_passages` 不再回退到旧 `research_tree.json` / `research_graph.json` / `literature_passages.json`，而是从用户已安装的 `rm_*` 资源注册表和实际表按需生成；没有资源时如实返回 `BLOCKED` / 空 passages。

### 推荐：Resource Manager + 合法来源

用户数据放在插件目录之外，例如 `%LOCALAPPDATA%\OntBreeding\ontbreed.sqlite`（Windows）或 `~/OntBreeding/ontbreed.sqlite`。不要把数据库放进插件源码目录，避免升级或删除插件时误删。

```bash
python -m resource_manager list
python -m resource_manager plan --capability qtl
python -m resource_manager install \
  --recipe data_recipes/gdr_qtl_apple.json \
  --source /path/to/your/legally-obtained/gdr_qtl_gwas_all_rosaceae.tsv \
  --db "$HOME/OntBreeding/ontbreed.sqlite" \
  --license-record /path/to/license_record.json
python -m resource_manager status --db "$HOME/OntBreeding/ontbreed.sqlite"
python -m resource_manager verify --db "$HOME/OntBreeding/ontbreed.sqlite"
```

**不要**把未经许可核实的旧完整快照作为默认安装路径。历史兼容脚本 `scripts/install_data.py` 现在默认拒绝运行；只有显式 `--legacy-snapshot` 且用户已独立核实权利时才可用。

### 方式 2：自己构建（全量，可含 KEGG）

需要下载约 1.3 GB 源数据、20–40 分钟建库；构建结果与作者一致；所有资源仍受各自许可约束。

```bash
# 1) 准备
pip install -r scripts/requirements.txt          # 仅需 openpyxl
export ONTBREED_DB=$HOME/OntBreeding/ontbreed.sqlite      # Windows: $env:ONTBREED_DB="..."
export ONTBREED_RAW=$PWD/assets/raw

# 2) 补齐源数据（约 1.3 GB）
python scripts/bootstrap.py fetch                  # 自动下载 STRING/Ensembl/GO（约 120 MB）
python scripts/bootstrap.py place --from ~/Downloads  # 手动下载的 GDR/Genesys/表型文件按名归位
python scripts/bootstrap.py check                  # 缺什么一目了然

# 3) 按顺序建库（20–40 分钟）
python build_engine.py && python build_gene_annot.py
for s in load_interpro load_kegg load_co370 load_orthologs \
         load_ortholog_annotation_transfer load_ppi load_phenotype \
         load_genotype load_niab_pheno_pedigree load_expression \
         load_expression_gse load_literature load_literature_expand \
         load_literature_abstract load_literature_fulltext; do
  python "etl/$s.py" || echo "skip $s"
done

# 4) 校验：与参考计数逐表对比
python scripts/verify_db.py
```

参考值（`verify_db.py` 内置，属于**旧生产快照/全量构建**，不是 Round 28 资源管理器的安装计数）：基因 52,741 · QTL 32,656 · 标记 292,269 · 同源 34,435 · PPI 246,495 · 表型 41,890 · 文献边 1,732 · 基因型 12,249,048。

> Round 28 实际安装的是 **QTL 苹果子集 9,035 / 标记严格 taxon 277,626 / 文献元数据 298**，不能把上面的旧参考值当作本轮完成度。资源管理器的 39 表矩阵与缺口见 [release_audit/resource_implementation_matrix.json](release_audit/resource_implementation_matrix.json)。

> 只需核心功能：可跳过 `load_kegg`（通路页空）、`load_genotype`（省 528 MB）、`load_expression`（省 52 MB）。
> 完整清单（每个 loader 的输入文件、官方 URL、许可、预计耗时、故障排查）见 **[docs/data-build.md](docs/data-build.md)**，机器可读版为 [etl/sources.json](etl/sources.json)。

## Round 28：本地资源管理器（非破坏性）

资源按 `staging → validation → BEGIN IMMEDIATE activation` 安装；不删除已有数据库、不覆盖未登记表、不默认接管旧表。每个资源登记 `resource_id/version/source_sha256/recipe_sha256/assembly_id/taxon/coordinate_system/license_json`；每张表登记 owner、version 和内容哈希。安装后写同目录 `.rm_integrity.json` 侧车文件，绑定数据库文件大小、mtime 与 SHA-256。

```bash
# 安装（示例；需要合法获得的源文件与 typed 许可记录）
python -m resource_manager install \
  --recipe data_recipes/gddh13_genome.json \
  --source /path/GDDH13_v1.1_gene_models_20170612.gff3.gz \
  --db /path/ontbreed.sqlite --license-record /path/license_gddh13.json

python -m resource_manager status --db /path/ontbreed.sqlite
python -m resource_manager action --db /path/ontbreed.sqlite --qtl-id GDR:7372 --limit 5
python -m resource_manager marker --db /path/ontbreed.sqlite --marker-id GDRM:1 --limit 5
python -m resource_manager sequence --db /path/ontbreed.sqlite --gene-id MD15G1000200 --kind cds
python -m resource_manager region --db /path/ontbreed.sqlite --chr Chr16 --start 1 --end 60
python -m resource_manager annotations --db /path/ontbreed.sqlite --gene-id MD00G1000100
python -m resource_manager rollback --db /path/ontbreed.sqlite --resource-id gdr_qtl_apple --target-version <version>
```

科研 Action 的硬门禁：

- 数据库文件不存在 → `BLOCKED database not found`，**绝不创建空库**；
- 未登记的 `apple_qtl` / `gddh13_gene` → `BLOCKED resources are not registered`，不因“两张表存在”而返回 `OK`；
- 资源必须是 `ACTIVE`，且 `assembly_id`、`coordinate_system`、taxon **精确相等**（不是字符串包含）；任一表 owner/version/行数不符或 DB 文件被改动 → `BLOCKED`；
- `local_display` 只表示本地只读展示；`export`、`model_transfer`、`service`、`redistribute` 分别独立判定，typed 记录只证明本地研究访问，不能推定再分发权；
- 返回 `count`（本次行数）、`count_total`（全命中）、`truncated`；区间重叠是 `positional_candidate_not_causal`，不是因果或选种结论。

`resources` 不完整时 Action / 动态图谱会如实 `BLOCKED`，不会回退到作者预生成数据或合成数据。正式发布、服务、再分发和外部模型传输仍由 [release_audit/round28_evidence.json](release_audit/round28_evidence.json) 标记为 BLOCKED。

宿主闭环已实测：`POST /research` 使用 Harness Agent Controller，在 145 秒内完成 19 次本地工具调用并返回 6,133 字、带条目的答案（`done reason=completed`），答案保存在 [release_audit/R28_HOST_AGENT_ANSWER.md](release_audit/R28_HOST_AGENT_ANSWER.md)。此前中文损坏是 `readBody` 按 chunk 拼字符串造成的；已改为 `Buffer.concat(...).toString("utf8")`。发布 tarball 已在独立目录和 **GitHub 托管干净 Windows runner** 上完成真实资源安装（后者为 1 条 OA JATS 元数据、61,440 字节 DB）；一个独立的人类 Windows 账户仍未创建。

资源管理器规范化后的 `apple_qtl` 与 `gdr_marker` 通过连接级只读 TEMP VIEW 兼容到既有 `gdr_qtl`/`gdr_marker` 查询列；`data-query` 与 `Provider` 均已实测 QTL 584 条、marker 名称/区间、InterPro/GO/KEGG 注释，且不创建 WAL/SHM 或修改主库。该兼容层只映射列名和身份，不增加记录、因果边或审批。

## WP12 安装与功能一致性验收

- **固定基线**：`baseline/` 保存 151 个功能入口、19 条科研路径、14 个 Action、Provider 契约、科学规则、前端和知识包哈希。入口数不等于独立科研能力数。
- **安装自检**：`python scripts/installation_selfcheck.py --db <user-data>/databases/ontbreed.sqlite` 输出 `installation_report.json` 与 `capability_manifest.json`；插件内也有 `GET /selfcheck` 和“安装自检”按钮。软件一致与资源缺失分开报告，缺数据不等于删除功能。
- **功能一致性**：`python scripts/parity_compare.py --env-b <独立解压目录> --db-a <A库> --db-b <B库>` 比较文件/注册表、科学表规范行哈希、稳定 ID 和 Action 输出；明确不做 SQLite 逐字节比较。本地 A/B（GDR 苹果 QTL 9,035、基因 52,741、mRNA 45,116）已 PASS。
- **发布包门禁**：`python scripts/release_validate.py --package <解压目录>` 检查基线、151/19/14 计数、私有无路径、DB/备份/`__pycache__` 残留。
- **自动化工作流**：`ci_workflows/*.yml` 是四个 GitHub Actions 文件（clean install、functional parity、resource build/rollback、release validation）。2026-12-11 已在 GitHub `windows-latest` **实际全部跑通**：clean install `48764581664`、functional parity `48763566837`、resource build `48763566842`、release validation `48763566770`。云端只下载一篇 Europe PMC OA JATS，不上传 GDR/KEGG/作者数据库。仓库 token 仍是 `repo` scope；本轮用临时 deploy key 推送 `.github/workflows`，随后已删除该 key。证据与运行记录在 `release_audit/ci_runs/` 与 `release_audit/round28_evidence.json`。
- **本机隔离状态**：这台 Windows 11 家庭版 `WindowsSandbox.exe` 不存在，虚拟化支持为 False，无法启用 Windows Sandbox；未修改系统设置、未重启。因此 **A59 Windows Sandbox 宿主/界面测试仍 BLOCKED**。A55 的干净主机安装已由 GitHub 托管 runner 完成（`PASS_GITHUB_CLEAN_RUNNER`）；它不等于一个独立的人类 Windows 账户，不能把两者混为一谈。

## 配置

全部可选，默认值指向插件目录自身：

| 环境变量 | 默认 | 说明 |
|---|---|---|
| `ONTBREED_REPO` | 插件目录 | 插件根（`pack_publish/` 所在） |
| `ONTBREED_DB` | `%LOCALAPPDATA%/OntBreeding/ontbreed.sqlite`（Windows）或 `~/OntBreeding/ontbreed.sqlite` | SQLite 路径（别名 `ONTBREED_DATA_DB`；不要放在插件目录） |
| `ONTBREED_RAW` | `<根>/assets/raw` | 原始下载数据 |
| `ONTBREED_ASSETS` | `<根>/assets` | 资产目录 |
| `ONTBREED_PYTHON` | `python`（Win）/ `python3` | Python 解释器 |
| `ONTBREED_GRAPH_FILE` | `<根>/pack_publish/graph-data.js` | 物化图谱脚本 |

## 同源 API（前缀 `/plugin/ontbreed-v2`，全部只读）

```
GET /health /meta /graph /graph_overview /node?id= /subgraph?id= /search?q=
    /resolve?q= /entity?type=&id= /relations?type=&id=&predicate=
    /q?op=… /trait_overview?q= /region_candidates?chr=&start=&end=
    /orthologs?id= /ppi?id= /phenotype?q= /pedigree?q=
    /expression?gene= /genotype?marker= /annotations?id= /mappings
POST /ask {question}     # 仅桥接已注册的 ont_task / ont_search，不调模型
GET  /resource_manifest /resource_tree
GET  /knowledge_tree_data /breeding_graph_data /knowledge_tree_passages   # Round 28: generated from installed resources
POST /breeding_data {op:"qtl_interval_genes",params:{qtl_id,limit}}
POST /breeding_data {op:"marker_interval_genes",params:{marker_id,limit}}
POST /breeding_data {op:"sequence_record",params:{gene_id,kind:"cds"|"protein"}}
POST /breeding_data {op:"genome_region",params:{chr,start,end}}
POST /breeding_data {op:"gene_annotations",params:{gene_id}}
```

**关系契约**（`/relations` 每条边）：`relationship_id, subject_id, subject_type, predicate, object_id, object_type, source, source_version, evidence_type, generation_method, semantic_status, source_record_ids, taxon, assembly`。

## 反馈与贡献

- **Bug / 数据错误 / 功能建议**：请开 Issue（模板见 `.github/ISSUE_TEMPLATE/`），附上：`/meta` 输出、复现路径、截图、你的 DSH 版本。
- 数据类问题请注明**实体 ID**（如 `MD01G1181700`、`qRVI.DT-ch1(T).4`、`USA167:PI 344547`），便于定位。
- 已知缺口清单见 [docs/data-build.md#known-gaps](docs/data-build.md#known-gaps)，欢迎认领。

## 许可

- 代码：**MIT**（[LICENSE](LICENSE)）
- 知识包 `pack_publish/`：**CC BY 4.0**
- 第三方数据：见 [NOTICE](NOTICE)。**KEGG 数据不随本仓库分发**；使用者须自行接受 KEGG 学术使用条款，商用需 KEGG 授权。

## 科学声明

本插件是**研究辅助工具**：所有关系边携带语义状态与来源版本；`*_not_*` 状态边只能作为候选线索，不能表述为已验证的因果结论。任何育种决策需回到原始数据与人工裁决。

---

*OntBreeding project · 2026 · 为果树育种科研而建*

## RC4 默认真实科研（离线数据包）

本候选版包含 Zenodo 14191209 的六个未改动表型/环境/PLINK 文件。正常安装模式会自动建立两个版本化资源库并执行真实科研门禁，无需用户手动下载这六个文件。Python 依赖可能仍需联网。原科研、数据及图谱入口均可进入实际 REFPOP 科研操作。历史受限资产不会自动发布或覆盖。详见 [REFPOP Integrated RC4](docs/REFPOP_INTEGRATED_RC4.md)。真实 Windows DSH、真实模型及公开发行仍需独立验收。

### Full Asset Integration (FA1, local-only historical workspace)

RC4 default public REFPOP remains installed by the normal installer. The separate historical resource inventory, private kit, actual registered build, local result queries and bounded parity commands are documented in [docs/FULL_ASSET_INTEGRATION.md](docs/FULL_ASSET_INTEGRATION.md). Historical assets are not included in the public software candidate; full replica and third-party rights are not established.

## RC6 永久科研资产仓库

正常安装继续自动验证并使用随包 REFPOP，新增永久资源登记、历史资产快照、独立图谱选择和持久启动。详情见 [PSAS 操作说明](docs/PERSISTENT_ASSET_STORE.md)。默认数据与历史私有工作空间保持分离；原科研数据不会因软件升级被删除。
