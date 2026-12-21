> Data-Complete candidate: normal install now targets the independent REFPOP default task. See [DATA_COMPLETE.md](DATA_COMPLETE.md). The legacy/manual research asset setup below remains optional and does not establish default product readiness.

# OntBreeding v3.0 — 全新 Windows 安装指南

面向：**已安装 DeepSeek Harness、从未接触本项目**的 Windows 用户。无需成为 GitHub 协作者，无需旧电脑数据。

## 0. 先决条件（只检查，不安装）
- Windows 10/11（x64）。
- DeepSeek Harness 已安装并**至少启动过一次**（生成 `%USERPROFILE%\.dsh\profiles\desktop`）。
- Python 3.9+（安装时勾选 “Add python.exe to PATH”）。`py --version` 或 `python --version` 能看到版本即可。

## 1. 获取源码（二选一，均无需协作者身份）
- **A. 直接下载 ZIP**：在 GitHub 仓库页 `Code ▸ Download ZIP`，解压到例如 `%USERPROFILE%\OntBreeding`。
- **B. git**：在选定目录下 `git clone <repo-url> OntBreeding`。

> 仓库只含**代码 + 知识包（pack_publish/，CC BY 4.0）**。不含数据库、原始科研数据、第三方全文、密钥。数据在安装时按许可自行获取/构建。

## 2. 一键安装
在解压目录打开 PowerShell：
```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```
它会：检测 Windows/Python/DSH/磁盘/网络 → 建独立 `.venv` → 装 `openpyxl` → `scripts/bootstrap.py fetch` 自动下载**可公开直连**的数据（STRING CC-BY-4.0、Ensembl Plants、GO/TAIR）→ 用 Raw 建库（`ONTBREED_DB`，默认 `%LOCALAPPDATA%\OntBreeding\ontbreed.sqlite`）→ `scripts/link_plugin.py` 注册到 DSH profile → 自检。全程写 `install.log`，幂等可重跑。

可选参数：
- `-SkipData`：只装插件与环境，不建库（随后用 Resource Manager 合法安装资源）。
- `-Minimal`：跳过较重的表加载。
- `-Profile web`：注册到别的 profile。

## 3. 诊断（随时）
```powershell
powershell -ExecutionPolicy Bypass -File .\doctor.ps1
```
打印 PASS/WARN/FAIL 表与总体结论。WARN（如无网络、无库）属正常缺口，会如实说明，不造假。

## 4. 重启并打开
完全退出 DeepSeek Harness 再启动 → 左侧栏出现 **OntBreeding v2** → 打开「科学图谱 / 知识探索」。

## 5. 真实数据：自动 + 手动清单
- **自动已下载**：STRING（蛋白功能关联，CC BY 4.0）、Ensembl Plants（桃参考蛋白/GFF，开放）、GO/TAIR（CC BY 4.0）。
- **需你按官方来源手动获取**（`bootstrap.py check` 会逐项列出，`place --from <目录>` 放入即可）：
  - GDR / GDDH13 苹果基因组、QTL/GWAS、Marker（受 GDR 使用条款约束）。
  - Genesys/FAO 种质护照（护照数据）。
  - Howard et al. 2021 系谱（CC BY 4.0 开放获取原文）。
  - GEO 表达（GSE345841，NCBI，需自浏览器/`ftp.ncbi.nlm.nih.gov` 取）。
  - **KEGG 通路不随仓库分发**；如需，须你自行接受 KEGG 学术条款（商用需授权）。
- 放入后重跑 `python scripts/bootstrap.py verify` 与 `scripts/verify_db.py` 核验记录数。

> 全部清单与许可出处见仓库 `NOTICE` 与 `scripts/bootstrap.py` 的 `FILES` 表（含真实 URL/登录号/DOI，未虚构）。

## 6. 使用你自己的模型
插件**不持**任何模型 key/Token/Cookie。研究能力来自你已在 DeepSeek Harness 中配置的模型。打开一个会话，直接用自然语言提科研问题；宿主（Harness）是唯一 Agent 控制器，插件提供只读数据 API + 薄 UI + 结构化校验入口。

## 7. 一次真实科研操作示例（未预置答案）
1. 科学研究提问：“桃果实可溶性固形物（SSC）在 CAP 群体中的遗传基础是什么？给我候选区间与基因。”
2. Agent 组织科学对象（性状/群体/位点）→ 真实外部检索（Europe PMC，返回真实 DOI/PMID，**只作元数据，非语义证据**）→ 计划 → 本地真实数据查询（QTL/关联/表达/注释）→ 证据门禁复验。
3. 改变条件（换性状/换阈值/换群体）重跑，观察结果与证据随之改变。
4. 所有边带 `semantic_status`（`orthology_not_identity` 等），`*_not_*` 仅候选线索，非因果结论。

## 8. 卸载
删除插件目录 + 从 profile 移除 link（`scripts/link_plugin.py --unlink`），数据目录 `%LOCALAPPDATA%\OntBreeding` 独立保留，不受影响。
