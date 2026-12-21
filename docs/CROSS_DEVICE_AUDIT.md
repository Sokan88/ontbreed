# 跨设备运行依赖审计（本轮最大技术风险）

**结论先行**：科研引擎**没有**把开发机数据库哈希或绝对路径硬编码进运行逻辑。DB 路径、Raw 路径、native 快照哈希均为**运行时参数**（环境变量 / 用户目录默认 / 运行时注入的本地指针）。跨设备可直接跑——这是既有设计，并非本轮临时打补丁。绝对路径残留仅存在于**历史验收证据文档**（release_audit 等，已剔除出发行树）和两处**门禁检测常量**（已净化）。

## 证据（源码级，均在 `rc29_p7b_batch5b3r1_candidate` 实测）

### 1. 数据库路径 = 环境变量或用户目录默认（无开发机路径）
- `data-query.py`：`DB = ONTBREED_DB` 或 `ONTBREED_DATA_DB` 或默认 `%LOCALAPPDATA%/OntBreeding/ontbreed.sqlite`（Windows）/`~/OntBreeding/ontbreed.sqlite`。
- `install_data.py` / `installer/install_resource.py` / `resource_manager/__main__.py`：同一默认；注释明确“用户数据在插件树之外，删插件不删数据”。
- `build_engine.py` / `build_gene_annot.py`：`OUT = ONTBREED_DATA_DIR` 或 `~/OntBreeding-user-data/databases`。
- `etl/*.py`：`RAW = ONTBREED_RAW` 或 `assets/raw` 相对路径。

### 2. native 快照哈希 = 运行时注入 + 本地指针（非开发机常量）
- `engine/provider.py`：注册表二分（`ONTBREED_NATIVE_PIN` / `ONTBREED_DEV_GAP_REGISTRY` / `ONTBREED_NATIVE_LOCAL_TEST`）。
- `network_runtime/production_adapter.py`：`ONTBREED_SNAPSHOT_PIN` / `ONTBREED_NATIVE_PIN` / `ONTBREED_NATIVE_SIDECAR`。
- `breeding_runtime/*`：`ONTBREED_NATIVE_PIN`、`ONTBREED_ENGINE_DIR`。
- 即：DB 完整性由**本机构建后生成的 manifest + 本地 pin** 证明，**不**比对某个写死的 912MB 开发库哈希。这正好满足“合法的本机构建证明及密封机制”，且未取消哈希校验（`builder/build_data.py` 仍写 `db_sha256` 并要求 `manifest.hashes.db_sha256 == sha_file(db)`）。

### 3. 已有“干净安装”门禁
- `builder/clean_install_check.py`：检查无开发者路径、无凭据、构建可打开、manifest 有效（本轮已把它对“私有路径”的字面量改为通用标记，保留检测意图）。
- `scripts/release_validate.py`：`private_path_hits`（本轮发行树实测 **0**）、`forbidden_artifacts`（每轮实测 **[]**，即无 .sqlite/.db 残留）、`unlisted_files`（0）。

### 4. 本轮发行树实测
- 结构剔除 + 开发机路径剔除后：随包 321 文件；`DEV-PATH SCAN CLEAN`（全树 0 处开发机绝对路径，除两处已净化的门禁常量）。
- `doctor.ps1` 在本机实测：`Windows PASS / Python PASS / DSH profile PASS / Network PASS / Plugin link PASS`，DB 与 venv 如实 WARN。

## 仍需注意
- 本机 `doctor.ps1` “Database” 一栏 WARN，是因为开发库不在本机 `%LOCALAPPDATA%\OntBreeding`：这是**预期**——新用户按 install.ps1 在本机构建自己的库并生成本地 manifest/pin。作者原开发库哈希门禁**保留未动**，不会去伪造一个匹配旧哈希的文件。
- 少量 UI 模板 HTML（`breeding_runtime/index_decoupled.html` 34KB、`network_runtime/index_decoupled.html` 54KB）为前端模板，`release_validate` 的 “embedded bulk data” 只是启发式提示，非真实大数据内嵌；体积已核实为模板级。
