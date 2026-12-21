# 干净机器验收协议（Round 29 候选）

目的：证明别人在自己的 Windows 上按文档能装好、启动插件并用合法资源构建可复现的科研能力，而不是作者机器能跑。不要跳过步骤，失败也留证据。

## 记录环境（先做）

PowerShell 里执行，输出贴回来：

```powershell
$PSVersionTable.PSVersion.ToString()
(Get-CimInstance Win32_OperatingSystem).Caption
node --version; python --version
dsh --version
```

## 第 1 步：取发布包或代码（全新目录）

```powershell
mkdir C:\accept\ob
cd C:\accept\ob
# 发布包解压，或：
git clone https://github.com/Sokan88/ontbreed-v2-plugin.git .
dir docs\install.md, package.json
```

期望：`package.json` 的 `version` 与发布包一致；不要在文档里假定旧版本号。

## 第 2 步：装插件

在 DSH 对话里让 Agent 执行：

```
plugin_manager action=install_bundle target=link:C:/accept/ob
```

期望返回 `installed: true`。然后完全退出 DSH 再启动（托盘也退出）。左侧栏应出现 **OntBreeding v2**。

记录：入口是否出现（是/否）、首屏徽章文字（截图）。若没有入口，执行 `plugin_manager action=list_bundles` 并贴出 `dsh-ontbreed-v2` 片段。

## 第 3 步：安装前自检（数据未装）

```powershell
python scripts\clean_install_check.py
```

期望：`result: PASS_NO_DATA (exit 2)`；文件完整性、cordis 配置可移植性为 PASS。保留 `clean_install_report.json`。

## 第 4 步：用 Resource Manager 安装合法资源

用户数据放在插件目录之外，例如：

```powershell
$env:ONTBREED_DB = "$env:LOCALAPPDATA\OntBreeding\ontbreed.sqlite"
python -m resource_manager list
python -m resource_manager plan --capability qtl
```

按 recipe 安装你自己合法取得的源文件，并提供 typed 许可记录；示例见 [install.md](install.md)。不要使用未经许可核实的完整生产库快照，也不要让安装器替你创建空库。

期望：安装输出包含资源版本、来源哈希、表行数；`python -m resource_manager status --db $env:ONTBREED_DB` 显示 ACTIVE 资源；`.rm_integrity.json` 侧车文件存在。

## 第 5 步：装后自检

```powershell
python scripts\clean_install_check.py
python scripts\installation_selfcheck.py --db $env:ONTBREED_DB
```

期望：软件自检与资源能力分开报告；缺资源是 `BLOCKED`/`DATA_GAP`，不是伪造的 PASS。

## 第 6 步：界面与宿主验收

1. 顶部徽章显示实际知识包版本与图谱计数；无资源时数据页返回空/`BLOCKED`。
2. 科学研究 → 关系图谱：用已安装资源中的真实实体查询。
3. 种质与数据 → 检索：有资源时返回记录；无资源时明确 `UNRESOLVED`。
4. 打开 `/network_ui` 与 `/breeding_ui`：页面由解耦动态 API 读取，不能加载内嵌大数据 HTML。
5. 宿主 Agent：发一个真实科研问题，确认返回带条目的答案，而不是只显示工具调用/HTTP 200。

如果当前 DeepSeekHarness 自动安装或浏览器自动化在干净 runner 上不可用，必须记录为 `NOT_TESTED`/`BLOCKED`，不能用单独运行 Python 程序代替宿主验收。

## 第 7 步：失败包（有失败就做）

```powershell
$out="$env:USERPROFILE\Desktop\ob-accept.zip"
Compress-Archive -Path .\clean_install_report.json, .\installation_report.json, .\capability_manifest.json -DestinationPath $out -Force
```

再加：截图、各步完整文本输出、`plugin_manager action=list_bundles` 片段。

## 判定

| 结果 | 含义 |
|---|---|
| 所有期望满足 | 干净机验收通过（仅限所测范围） |
| 软件 PASS 但资源 `BLOCKED` | 软件可启动，科研数据能力未完成；不能宣称全功能通过 |
| 入口不出现 | 阻塞，属安装机制缺陷 |
| 下载/校验失败 | 记录网络与许可环境，允许重试一次；不要上传受限资源 |

绿色 CI 或 Python 自检通过不等于完整宿主/科研 Action 验收；发布仍需许可/IP 审查与独立验收。
