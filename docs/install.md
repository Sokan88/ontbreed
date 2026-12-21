# 安装与使用

本插件是 **DSH（DeepSeekHarness）profile 插件包**，不是 npm 包。安装 = 把本目录登记为 DSH 的一个 profile bundle。

- 仓库：https://github.com/Sokan88/ontbreed-v2-plugin
- 版本：以 [package.json](../package.json) 的 `version` 为准；本文件不硬编码版本号
- 依赖：DSH 桌面版或 `dsh web`；Python 3.9+（数据查询只用标准库）
- **本发布包不包含数据库、原始资源或带数据的知识页面**。科学本体、规则、科研路径框架和程序可立即使用；科研数据由用户按合法来源通过 Resource Manager 安装到自己的数据目录。

> **发布纪律**：未经许可的 GDR、KEGG、文献全文及衍生数据不得再分发、服务化或用于外部模型传输。`route_projection` 在真实审批前保持 `BLOCKED`，`reviewed_mapping_count=0`。`release_validate.py` 的 PASS 只是打包/合规卫生门，不是数据许可或科学认证。

## 1. 获取代码或解压发布包

```bash
git clone https://github.com/Sokan88/ontbreed-v2-plugin.git
```

放到一个**没有空格、长期不变**的路径，例如 `C:\opt\ontbreed-v2-plugin` 或 `~/ontbreed-v2-plugin`。

发布包解压到同一位置即可；不要把数据库放进插件源码目录。

## 2. 安装插件（任选其一）

### A. DSH 工具（推荐）

在 DSH 的对话里让 Agent 执行：

```
plugin_manager action=install_bundle target=link:C:/opt/ontbreed-v2-plugin
```

`target` 使用 `link:` 前缀 + **绝对路径**（正斜杠）。返回 `installed:true` 即成功。

### B. 设置界面

DSH → 设置 → 插件 → 安装本地 bundle，选择本目录。等价于 A。

### C. 手工登记（A/B 都失败时）

```powershell
python scripts/link_plugin.py --repo "C:/opt/ontbreed-v2-plugin" --profile desktop
```

可先加 `--dry-run` 查看要改什么。只有确认 bundle 登记不生效时，才加 `--with-cordis-patch`；重复登记可能造成双挂载。

## 3. 重启 DSH 并确认入口

完全退出 DSH（不是关窗口，托盘也退出）再启动。左侧栏出现 **OntBreeding v2** 图标。

若没有：刷新页面（Ctrl+Shift+R）；仍没有则查看 `dsh web` 控制台是否有 `dsh-ontbreed-v2` 加载错误。

## 4. 数据目录（在插件目录之外）

推荐把用户数据放在插件源码目录之外，升级、卸载或删除插件目录时不会误删科研数据库：

- Windows：`%LOCALAPPDATA%\OntBreeding\ontbreed.sqlite`
- Linux/macOS：`~/OntBreeding/ontbreed.sqlite`

显式覆盖：

```powershell
$env:ONTBREED_DB = "$env:LOCALAPPDATA\OntBreeding\ontbreed.sqlite"
```

或：

```bash
export ONTBREED_DB="$HOME/OntBreeding/ontbreed.sqlite"
```

自定义数据目录必须保持可写；插件对主库只做只读打开，会拒绝不存在的数据库而不是创建空库。

## 5. 用 Resource Manager 安装资源

不要下载或手工替换未经许可的完整生产库快照。资源安装统一走 Resource Manager：recipe + 合法来源 + typed 许可记录。

```bash
# 查看可安装配方及当前状态（不需要数据库也可运行 list）
python -m resource_manager list

# 查看某能力所需资源
python -m resource_manager plan --capability qtl

# 安装：recipe、真实来源、自己的数据库路径、许可记录
python -m resource_manager install \
  --recipe data_recipes/gdr_qtl_apple.json \
  --source /path/to/your/legally-obtained/gdr_qtl_gwas_all_rosaceae.tsv \
  --db "$HOME/OntBreeding/ontbreed.sqlite" \
  --license-record /path/to/license_record.json

# 查询资源登记、版本、完整性和表哈希
python -m resource_manager status --db "$HOME/OntBreeding/ontbreed.sqlite"
python -m resource_manager verify --db "$HOME/OntBreeding/ontbreed.sqlite"
```

安装器会为每个资源登记 `resource_id/version/source_sha256/recipe_sha256/assembly_id/taxon/coordinate_system/license_json`，并在同目录写 `.rm_integrity.json` 侧车文件。不同资源可共存、可回滚：

```bash
python -m resource_manager rollback --db "$HOME/OntBreeding/ontbreed.sqlite" \
  --resource gdr_qtl_apple --target-version <version>
```

只读科研 Action 的硬门禁：

- 数据库不存在 → `BLOCKED database not found`，不创建空库；
- 未登记的表 → `BLOCKED resources are not registered`；
- 资源必须 ACTIVE，`assembly_id`、`coordinate_system`、taxon 精确相等；
- 表 owner/version/行数不符、侧车哈希不符或 DB 被改动 → `BLOCKED`；
- `local_display` 不等于 `export`/`model_transfer`/`service`/`redistribute` 许可；
- 区间重叠只表示 `positional_candidate_not_causal`，不是因果或选种结论。

完整资源配方、表状态和缺口见 [resource_implementation_matrix.json](../release_audit/resource_implementation_matrix.json) 与 [RESOURCE_IMPLEMENTATION_MATRIX_R28.md](../release_audit/RESOURCE_IMPLEMENTATION_MATRIX_R28.md)。

## 6. 验证安装

```bash
python scripts/clean_install_check.py
```

输出 `clean_install_report.json`；软件文件、Node 语法、Python 探测、Provider/规则引擎分别报告。数据库存在时，再运行：

```bash
python scripts/installation_selfcheck.py --db "$HOME/OntBreeding/ontbreed.sqlite"
```

浏览器侧自检：

1. 顶部徽章显示知识包版本和实际图谱计数；没有数据库时数据页返回空/`BLOCKED`，不伪造。
2. 科学研究 → 关系图谱：有资源时可查真实实体。
3. 种质与数据 → 检索：有资源时返回记录；无资源时明确 `UNRESOLVED`。
4. 打开 `/network_ui` 或 `/breeding_ui`：由解耦页面从动态 API 读取数据，不加载内嵌大数据页面。

## 7. 升级

```bash
git pull
```

再执行一次第 2 步的 `install_bundle`。升级前后分别运行：

```bash
python -m resource_manager status --db "$HOME/OntBreeding/ontbreed.sqlite"
python -m resource_manager verify --db "$HOME/OntBreeding/ontbreed.sqlite"
```

不要用旧数据库快照覆盖用户库；需要迁移时使用 Resource Manager 的版本登记和回滚，不要直接删除或替换主库。

## 常见问题

| 现象 | 原因 | 处理 |
|---|---|---|
| 左侧没有入口 | 未重启/未登记 | 重启 DSH；`plugin_manager action=list_bundles` |
| “数据 API ✗” | Python 不在 PATH | 设置 `ONTBREED_PYTHON`，重启 DSH |
| 检索全部 `UNRESOLVED` | 没有登记资源 | 用 Resource Manager 安装合法资源，或检查 `ONTBREED_DB` |
| 图谱为空 | 没有 ACTIVE 资源 | 运行 `python -m resource_manager status`；不要回填旧 pack |
| 资源 `BLOCKED` | assembly/taxon/许可/完整性不符 | 查看返回原因；不要用名称或相邻组装拼接数据 |
| 页面 404/请求失败 | Host 进程重启过 | 刷新页面；或重启 DSH |

## 卸载

```
plugin_manager action=set_bundle target=dsh-ontbreed-v2 enabled=false
```

或在设置→插件中移除。用户数据库在插件目录之外，删除插件目录不会删除它；如需删除用户数据，请由用户显式处理。
