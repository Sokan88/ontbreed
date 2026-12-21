# 最终交付状态与未完成阻断（诚实清单）

本轮以 **rc29_p7b_batch5b3r1_candidate / R1** 为基线做产品化打包。以下区分「已真实完成并验证」与「未完成、需外部条件」，不夸大、不伪造。

## 已完成并本机实测

| 项 | 状态 | 证据 |
|---|---|---|
| 完整合法发行源码树 | 完成 | `manifests/SOURCE_REVIEW_LIST.json`（随包 321 / 剔除 12，逐文件 sha+status） |
| 开发机私有路径剔除 | 完成 | 全树 `DEV-PATH SCAN CLEAN`（0 处开发机绝对路径） |
| 一键安装 `install.ps1` | 编写并可执行 | 幂等；venv+openpyxl+bootstrap fetch+build+link+自检 |
| 环境诊断 `doctor.ps1` | 实测通过 | 本机 PASS/WARN 表 + VERDICT，真实探测 DSH/Python/网络/插件链接 |
| 真实数据自动获取入口 | 已有且真实 | `scripts/bootstrap.py`（STRING/Ensembl/GO 直连 URL，真实），GDR/Genesys/GEO 列为 manual 并给官方来源 |
| 本地建库 | 已有 | `build_engine.py` + `etl/*` + `builder/build_data.py`（写 db_sha256 + manifest） |
| Resource Manager 合法安装 | 已有 | `python -m resource_manager list/plan/install/verify` |
| 插件注册 | 已有且实测 | `scripts/link_plugin.py`（DSH profile junction），doctor 显示 Plugin link PASS |
| 知识包许可 | 明确 | LICENSE=MIT（代码）；NOTICE=第三方来源+KEGG 不分发；pack_publish=CC BY 4.0 |
| 依赖清单 | 明确 | `requirements.txt`（openpyxl）+ 全脚本标准库 |
| 跨设备依赖 | 审计通过 | 见 `docs/CROSS_DEVICE_AUDIT.md`（无开发机 DB 哈希/绝对路径硬编码） |
| 真实 Europe PMC 检索 | 本机实测 | 真实 DOI `10.3390/plants15020189`，8 条记录（仅元数据，非语义证据） |

## 未完成 / 受外部条件阻断（不得冒充）

1. **全新 Windows 机器独立复现**：本 Agent 无法在“另一台全新机器”上执行验收。install.ps1/doctor.ps1 已在本机实跑，但 **fresh-machine 一键安装-建库-启动-研究闭环仍需你在目标电脑上真实跑一次**并回执。
2. **真实模型科研回合 + 原生 preset 活体挂载 + 禁止工具 exec=0**：需在**已配置 provider 的真实工作台**里由真实模型执行；沙箱内不得用模拟 proposal 冒充。见 `RUNBOOK_LIVE_ACCEPTANCE`（上一轮结果包）。
3. **GDR/Genesys/GEO/phenotype/expression 全自动下载**：这些来源需浏览器/账号/许可确认，脚本列为 `manual` 并给出真实官方地址；**未虚构下载链接**。自动部分（STRING/Ensembl/GO）可直连。
4. **KEGG**：不随仓库分发；商用需 KEGG 授权。默认 `-Minimal` 不含 KEGG 加载。
5. **GitHub 公开发行**：本 Agent **未创建/未推送**仓库。需：(a) 负责人确认 LICENSE/NOTICE 权利（尤其第三方资产不可由本项目授予开源许可）；(b) 逐文件权利审查（已给 `SOURCE_REVIEW_LIST.json`）；(c) 负责人明确批准后才解除 `public_release=BLOCKED`。仓库内含作者本人的 `github.com/Sokan88/ontbreed-v2-plugin` 引用，推送目标须负责人定。
6. **科学接受度 / S8 评测**：`scientific_acceptance=0`、S8 协议未动；本轮不声称科研系统“完整验收通过”。
7. **T01 任务范围**：是有限任务能力，非“完整自主科研系统”。

## 权利边界（必须由负责人裁定）
- 代码：MIT（作者所有，可授）。
- 知识包 `pack_publish/`：CC BY 4.0（作者蒸馏，含 evidence_refs）。
- 第三方数据/全文：**各自许可**，仓库不分发原始数据；用户自行获取并遵守。
- 私有路径字面量：已从 `providers.lock.json` / `clean_install_check.py` 净化为通用标记。
