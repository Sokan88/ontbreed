# 发行权利审查结论 — OntBreeding v3.0.0-rc.1

审查对象：`OntBreeding-v3.0-source`（发行目录 = `release/OntBreeding`）。逐文件清单见 `manifests/SOURCE_REVIEW_LIST.json`。

## 结论（申请负责人批准）
- **批准准备公开发布**：作者权利清晰的软件源码 + 作者整理的知识包 + 项目文档/清单。
- **继续阻断（权利不明/owner_pending）**：`breeding_runtime/breeding_graph.json`、`breeding_runtime/route_dossiers.json`（文件自标 `owner_pending` / `OWNER_REVIEW_REQUIRED`）。不随包，待负责人明确权利后再定。
- **不随包、不代授**：第三方原始数据（GDR/Ensembl/STRING/GEO/Genesys/Howard/KEGG 等）——仓库不分发，用户自取并遵守各自条款。

## 分组权利依据

| 组 | 范围 | 权利依据 | 决定 |
|---|---|---|---|
| 软件源码 | `index.js`/`client.js`/`*.py`/`*.mjs`/`engine`/`scripts`/`resource_manager`/`workbench_runtime`/`network_runtime`/`breeding_runtime`(代码)/`data_recipes`(逻辑) | 作者原创，MIT | **PUBLISH_CLEARED** |
| 安装/诊断/依赖 | `install.ps1`/`doctor.ps1`/`requirements.txt` | 作者原创，MIT | **PUBLISH_CLEARED** |
| 知识包 | `pack_publish/**`（ontology/rules/procedures/kb/evidence/coverage/subgraph/graph-data/manifest） | 作者整理与表述，CC BY 4.0（**仅作者贡献部分**） | **PUBLISH_CLEARED（含引文边界）** |
| 包内第三方短引文 | `pack_publish/kb/*.jsonl` 的 `evidence_refs[].quote`（教材/课程/论文短句） | 第三方出版方/作者；**不随 CC BY 再授权**，仅供研究与引用（NOTICE 已声明） | **CARRYOUT_QUOTATION_ONLY** |
| 项目文档/清单 | README/LICENSE/NOTICE/docs/manifests/SHA256SUMS | 作者原创，MIT/项目 | **PUBLISH_CLEARED** |
| 内部 enriched 图谱 | `breeding_runtime/breeding_graph.json` | 自标 `release: enriched_research_reference_owner_pending`；引用 gene/marker/品类实体 | **BLOCKED_OWNER_PENDING** |
| 内部路线档案 | `breeding_runtime/route_dossiers.json` | 每项 `binding_status: OWNER_REVIEW_REQUIRED_NOT_EXECUTED`；引用 PMC 文献/证据链 | **BLOCKED_OWNER_PENDING** |
| 第三方原始数据 | 未在发行树 | 各自许可，仓库不分发 | **NOT_SHIPPED** |
| KEGG | 未在发行树 | KEGG 学术条款；商用需授权 | **NOT_SHIPPED** |
| 盲测金标/S8 | 未在发行树 | 受限评测内容 | **NOT_SHIPPED** |

## 关键事实核查（本轮实测）
1. **代码许可 MIT**：`LICENSE` 为 MIT（作者可授）。未对第三方资产声明 MIT。
2. **知识包 CC BY 4.0**：仅覆盖作者整理；**第三方短引文不在此授权内**（NOTICE 增补“Rights boundary inside the knowledge pack”）。
3. **无私有数据库**：发行树 0 个 `.sqlite/.db`（实测）。
4. **无受限数据/密钥/Token/个人路径/盲测**：0 处开发机绝对路径；`GITHUB_TOKEN` 仅取自环境变量（无硬编码）；`client.js` 的 “token” 为请求序号变量；`Math.random` 仅用于请求 ID，非科研结果。
5. **无伪造科学审批**：`approved_by` 出现于模板（`"template; not an approval"`）、测试（`"SYNTHETIC FIXTURE"/"TEST ONLY"`）、作者整理标注（`"user"`），无冒充真实专家/PEER 审批。
6. **正式科研链不含合成/mock**：合成/fixture 仅存在于 `tests/**` 与 `breeding_runtime/test_projection.mjs`（测试文件）；`data-query.py`/`engine`/`index.js` 运行链无 synthetic/mock/预设答案。

## 待负责人确认事项
- 是否批准将 **PUBLISH_CLEARED** 组公开（本 Agent 不推送，由你本人上传）。
- 是否批准 **BLOCKED_OWNER_PENDING** 两文件（需你确认其 gene/marker/文献引用的权利后另行处理）。
- LICENSE/NOTICE 的最终权利人署名（“OntBreeding contributors”）是否采纳。
