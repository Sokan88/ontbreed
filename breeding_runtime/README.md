# OntBreeding 育种目标驱动多尺度科学图谱 · 完整包

先解压整个 ZIP，打开 index.html。主图与旧分类/资料库共享浅色视觉体系；点击节点聚焦科研链，共享节点在侧栏选择路径。主图支持网状/多尺度视图、来源筛选、实际研究表格与科研上下文导出。独立模式不需要模型、token 或 CDN。

- 主图：280对象、378关系、19路径、48来源、25原始研究表格、19独立路径档案。106条研究关系是限定来源的研究记录，不是专家签批的权威事实。
- 旧知识分类树及资料库：legacy/（733对象、1522关系；保留数据、操作、论文索引和许可允许的正文检索内容）。
- **接入入口：PRODUCTION_INTEGRATION.md 第8节**，含 Windows 命令、真实数据库资产转换、逐表绑定、待审核路径映射、宿主路由和验收。
- `prepare_integration.py`：实际快照结构/主键审计、参数文件查询、待审核映射生成。`legacy/production_adapter.py`：只读查询和已登记关系。`route_projection.mjs`：经审核语境投影；`host_chain.mjs`：宿主接口。所有绑定默认关闭，所有路径映射默认空。不会自动按名合并、生成因果或正式发布。
- 测试：node test_chain.mjs；node test_projection.mjs；python legacy/test_production.py；python test_browser.py（需 Playwright/Chromium）；python legacy/test_browser_network.py。`verify_package.py` 校验本包文件哈希。
- 重新渲染：python render.py；python legacy/render.py。不要在已扩充成品目录直接运行旧 build.py，它生成旧基线；ui_enhance.py 是一次性历史变换源码，不重复运行。若需重建科学扩充数据，需用户先前提供的原始 `ontbreed_literature_fulltext_297.zip` 及 lxml：python enrich_routes.py --xml 路径，然后 python render.py。原始全文包未重复分发；当前可运行成品和许可允许的检索索引已包含。

生产SQLite、私有绑定、审批证据及真实Harness会话未提供，本包是完整可运行参考交付，不是已完成本地生产部署。实际生产映射、复杂身份连接、QTL区间provider、Agent闭环及独立科学审查尚待实施。不能用结构/fixture测试替代科学正确性。不得自动将候选命题转为权威事实。
