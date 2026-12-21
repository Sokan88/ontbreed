# 数据来源与适用许可（WP11-G；当前 UNVERIFIED，禁止再分发）

| 来源 | 获取方式 | 许可状态 | 本仓库处理 |
|---|---|---|---|
| Europe PMC OA 全文 | 文章级 OA | 逐篇许可（CC BY / CC BY-NC 等） | 不随包分发；按文章校验 |
| KEGG | 官方下载 | 学术非商用 | 不在发行白名单 |
| GDR / GDDH13 | 官方站点 | UNVERIFIED | 仅本地构建，不再分发 |
| Genesys | 官方站点 | UNVERIFIED | 仅本地构建，不再分发 |
| 第三方模型快照 | 上游 | UNKNOWN | 已隔离（quarantine） |
| 用户自备数据 | 用户导入 | USER_GRANTED 才可构建 | 只读导入 |

原则：
1. 无数据库模式必须可运行（本体、路径、文献入口），数据 Action 如实报不可用。
2. 下载失败不得替换为合成数据。
3. 构建产物含 providers 表的 SHA256 与许可状态；activate 前必须 manifest PASS。
4. 未确认所有权前，本仓库不授予任何整体开源许可（不得加 MIT/Apache 根 LICENSE）。
