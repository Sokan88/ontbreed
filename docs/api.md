# API 参考（只读）

前缀 `/plugin/ontbreed-v2`。所有响应 `{ ok, op, status, ... , warnings[], _ms }`；`status` 取值 `OK / UNRESOLVED / INSUFFICIENT_INFORMATION / ERROR`。

## 实体检索
| 端点 | 参数 | 说明 |
|---|---|---|
| `GET /search?q=` | `q, scope(pack), limit` | 知识包/实体混合检索 |
| `GET /resolve?q=` | `q, limit` | 统一解析：基因 ID、QTL 标签、标记名、登录号、品种名 |
| `GET /entity?type=&id=` | `type=gene|qtl|marker|accession|cultivar` | 实体详情+1 跳子图 |
| `GET /relations?type=&id=` | `predicate, limit` | **契约关系边**（推荐入口） |

## 图谱
| 端点 | 说明 |
|---|---|
| `GET /graph` | 物化知识图谱（260 节点/452 边，含规则边） |
| `GET /graph_overview` | 宏观聚合（13 类实体 × 11 类关系，缓存） |
| `GET /node?id=` | 知识包条目 + kbRecord |
| `GET /subgraph?id=&depth=&budget=` | 条目邻域子图 |
| `GET /gene_network?id=` | 基因 1 跳 + 2 跳证据路径 |
| `GET /paths?id=` | 基因→QTL→文献路径 |

## 数据
| 端点 | 说明 |
|---|---|
| `GET /q?op=qtl|marker|phenotype|ppi|pedigree|trait_overview|...` | 通用查询入口 |
| `GET /region_candidates?chr=&start=&end=` | GDDH13 区间候选基因（可 `keywords`） |
| `GET /orthologs?id=` | 直系同源（三级置信桥） |
| `GET /ppi?id=` | STRING 功能关联（非物理互作） |
| `GET /phenotype?q=|trait=` | 表型观测 |
| `GET /pedigree?q=` | 系谱 |
| `GET /expression?gene=` | 表达（TPM/CPM，见口径） |
| `GET /genotype?marker=` | 基因型 dosage |
| `GET /annotations?id=` | 结构域/GO/KEGG |
| `GET /mappings?concept=` | 语义映射注册表 |

## 写（唯一）
| 端点 | 说明 |
|---|---|
| `POST /mapping_review` | 审核裁决：`{mapping_id, decision}`；双写 + 审计日志 + mtime 乐观锁（version 冲突拒绝覆盖） |
| `POST /ask` | 桥接已注册的 `ont_task`/`ont_search`，返回契约与检索结果（不调模型） |

## 状态语义
- `OK`：有数据
- `UNRESOLVED`：ID 无法解析（不伪造）
- `INSUFFICIENT_INFORMATION`：能解析但证据不足
- `ERROR`：调用参数/类型不支持（如 `entity?type=method`，方法请走 `/node`）
