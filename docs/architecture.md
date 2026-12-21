# 架构

```
DSH Web UI
   └─ client.js  (Client half, Web)
        ├─ sidebar.panellist  id=ontbreed-v2
        └─ main               key=ontbreed-v2
             └─ fetch → /plugin/ontbreed-v2/*   (同源，只读)
                  └─ index.js (Host half)
                       ├─ pack_publish/        知识包（kb/ ontology/ rules/ procedures/）
                       ├─ pack_publish/graph-data.js 物化图谱
                       ├─ data-query.py (子进程) → 用户数据目录中的 ontbreed.sqlite（插件目录之外）
                       └─ 桥接已注册工具 ont_task / ont_search（不调模型）
```

## 边界
- **Harness 是唯一 Agent Controller**：插件不持 key、不调模型 API、无第二个 Agent 循环。
- 所有数据接口 **只读**；唯一写路径是 `POST /mapping_review`（审核裁决），双写 `mappings.json` + `mappings_audit.jsonl`，带 mtime 乐观锁。
- 前端不直接读文件，只经同源 HTTP 前缀；Host 进程内完成查询与聚合。

## 关系契约
`/relations` 返回 `edges[]`，每条含：
```
relationship_id  subject_id  subject_type  predicate  object_id  object_type
source  source_version  evidence_type  generation_method  semantic_status
source_record_ids[]  taxon  assembly
```
`semantic_status` 是**语义承诺**，UI 必须按它渲染（虚线/警告/过滤），不得提升为因果。

## 性能
| 接口 | 典型耗时 | 说明 |
|---|---|---|
| `/meta` `/graph` `/node` | <50 ms | 内存/文件 |
| `/relations` `/entity` | 0.5–3 s | SQLite 查询 |
| `/region_candidates` | 3–8 s | GDDH13 区间扫描 |
| `/graph_overview` | 首次 ~16 s（冷）、缓存后 0.2 s | 全表聚合，`ONTBREED_QCACHE_TTL` 控制 |
