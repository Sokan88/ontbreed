# OntBreeding RC8 在线完整安装版（唯一发行形态）

本发行版只有**一个**安装形态：在线完整安装版。离线导师版、离线数据包、双发行并存方案均已取消。

## 一次 YES 安装

1. 解压 `OntBreeding_RC8_Online_Software.zip`。
2. 双击 `installer\安装_在线完整版.cmd`（或在 PowerShell 中运行 `install_online.ps1`）。
3. 阅读三项说明后输入 **YES**。
4. 安装器自动完成：官方公开数据下载 → SHA-256/字节校验 → 本地 ETL 建库 → 索引 → DSH 档案注册 → 25/26 工具/P7R/本体验收 → 启动 `http://127.0.0.1:62960/`（Genesys 无凭据时唯一声明缺口）。

全程无需注册、无需账号、无需手工选择资源。默认参数：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File installer\install_online.ps1 -Yes
```

可选参数：`-DataDir`、`-InstallDir`、`-Profile`、`-Port`、`-SkipPpi`、`-SkipLiterature`、`-SkipGenesys`、`-GenesysLegacyDb`、`-SkipAcceptance`、`-NoStart`。

## 资源访问等级

| 等级 | 资源 | 行为 |
|---|---|---|
| 1 无注册官方数据 | GDR（QTL/种质/标记/出版物表型）、GDDH13、Ensembl Plants、STRING、GO/TAIR、GEO、CropOntology CO_370、Europe PMC OA | 自动下载/官方表单导出/官方 API，逐项回执与哈希 |
| 2 已授权公开快照 | P7R 10 个第一方资产；Europe PMC OA JATS 兜底快照 | 按 pin 安装/补缺，回执标注 |
| 3 账号、付费或权限门控 | Genesys 护照 | 先自动读 `<DataDir>\genesys_token.txt` 或 `ONTBREED_GENESYS_TOKEN_FILE`；401/缺失时默认 `SKIPPED_ACCOUNT_REQUIRED`，不阻塞；仅显式传 `-GenesysLegacyDb` 才导入原 RC8 快照 |
| 禁止 | 任何令牌写入仓库、安装包、日志、清单、对话或 GitHub | 只从文件/进程环境变量读取，值从不落盘 |

Genesys 缺失不会关闭 GDR 种质/基因/QTL/表型/图谱能力。原 token 文件 `D:\harness\ontbreed-v2-data\genesys_token.txt` 已实测返回 **401**，默认安装因此记录 `SKIPPED_ACCOUNT_REQUIRED`，不伪造、不自动读旧库。若你要求本地复现旧数据，可显式传 `-GenesysLegacyDb 'D:\path\ontbreed.sqlite'`：安装器只读导入 10 张 `genesys_*` 表（206,590 行），功能实测 26/26 工具、39/39 表，但该快照明确标注为历史数据、非实时 API。若把新 token 放到 `<DataDir>\genesys_token.txt`，安装器会优先尝试官方 API；失败不会被写成成功。

## 验收与状态

- `ONLINE_READY_WITH_DECLARED_GAPS`（本次默认结果）：建库完成，**25/26 工具、29/39 表、23 本体工具、19 dossier、12 GUI** 均真实通过；唯一工具缺口是 `ont_get_accession`（Genesys 未安装），另有**声明行数漂移**（GDR 活库、REFPOP/SRR 快照、11 篇额外 OA 全文），总行数 15,485,858 ≠ 2025 基线 15,023,160。
- 显式 `-GenesysLegacyDb` 模式实测 **26/26 工具、39/39 表**，但总行数 15,692,503，仍不能写 FULL。
- 只有全部原基线功能与行数精确通过时才允许 `ONLINE_FULL_PARITY_READY`；本结果不冒充。
- `FAILED`：安装或验收失败，见 `install.log`。

### 数据版本漂移

GDR 是活的策展库，2026-12 的导出与 2025 基线行数不同（QTL 66,819 行、Malus 种质 43,870、GDDH13 定位标记 975,605 原始行）。安装器不截断、不回填旧行来“凑”基线；报告同时给出基线、当前值和差异原因。

默认安装不包含 Genesys 十表；显式 `-GenesysLegacyDb` 时导入的 206,590 行来自原 RC8 **legacy 快照**，回执 `genesys_legacy_receipt.json` 记录源库路径/SHA-256/逐表行数，并声明“非实时 API 响应”、`redistribution=DENY`。

## 权利边界

- 本安装包的 owner 授权范围：导师非公开评审 + 指定接收人机器安装；`public_release=false`。
- 第三方数据（GDR、Genesys、GDDH13、STRING、KEGG、Europe PMC、Ensembl、GO）仍受各自原始条款约束；owner 授权不能重新许可第三方数据。
- 禁止把受限数据或任何个人令牌上传到公共 GitHub。
- `NOTICE`、`LICENSE`、`ontology\licenses`、每资源回执保留来源与许可证字段。

## 目录

```
plugin\              DSH 插件（含 online_acquire、ETL、资源管理器、工具）
ontology\            MCP、pack_publish、UI、skills、licenses
vendor\pylibs\       openpyxl、yaml 等纯 Python 依赖
installer\           install_online.ps1、register_profile.py、acceptance_probe.py
docs\                本文件、构建/验收/API 文档
VERSION.json         唯一发行标识（online_only=true，offline_data_pack=false）
SOFTWARE_MANIFEST.json
```

## 故障处理

- 网络失败：资源级重试；GDR 一次性导出链接失败会重新提交官方表单；Europe PMC 失败超过 20% 时使用声明过的 OA 快照并在回执标注。
- 中断恢复：`python -m online_acquire --data-dir <dir> --build-only --resume` 保留已完成基础库，仅重跑缺失 ETL；全量重跑会重建数据库。
- 删除重装：仅删除安装器打印的 `DataDir` 与 `InstallDir`；不要删除原始 RC8 实例目录。
