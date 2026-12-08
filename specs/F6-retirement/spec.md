# F6 · 旧项目退役（知识库、文档、工具、ORM、检索）

> 版本：v1.0（G3 已批准并执行完成，2026-12-08）· 所属里程碑：M5 · 最后更新：2026-12-08
> 上游：[mission.md](../../.sdd/mission.md)（非目标：不保留电商业务）、[migration-register.md](../../.sdd/migration-register.md)（B1/B3/B4/B5）
> 下游：[plan.md](plan.md)、[tasks.md](tasks.md)

---

## 1. 目标

把 fork 来的电商项目真正清空，只留 MOSAA 的空间政策能力：**语料、文档、工具、ORM、路由、检索内核、技能与提示词**六类旧资产全部下线，残留扫描可复核。

**完成定义**：`python -m pytest`（可运行集）全绿；`python scripts/check_legacy.py` 通过；API/前端仍可用；迁移登记表 B1/B3/B4/B5 全部关闭或注明保留理由。

## 2. 范围

### 2.1 删除

| 类别 | 资产 |
|:--|:--|
| 语料 | `knowledge/*.md` 39 篇电商政策 |
| 文档 | `docs/` 20 篇（含 14-evaluation-report、教学与面试稿） |
| 工具 | `aftersale_tools` / `logistics_tools` / `order_tools` / `product_tools` / `knowledge_tools`；`factory.py`、`deps.py`、电商技能 `skills/definitions/*` + `loader.py` |
| ORM | `Order*` 模型、`order_repository.py`、`seed.py`（演示订单种子） |
| 路由/契约 | `schemas/order.py`；`admin.py` 中的订单示例；`/orders` 相关端点（若有） |
| 检索内核（旧） | `app/retrieval/*`（bm25/vector/hybrid/ingest/reranker/cache/query_rewrite/self_rag/adaptive 等）；`providers/embeddings.py`、`reranker.py`、`device.py` |
| 编排残留 | `nodes/retrieval.py`、`nodes/intent_overlay.py`、executor 的电商 fallback、planner 的技能匹配、guardrail 的电商关键词 |
| 测试 | 被删能力的旧测试（订单、技能、检索、意图覆盖、离线电商答案等） |

### 2.2 保留

| 资产 | 理由 |
|:--|:--|
| `mosaa_contracts`、`mosaa_core`、`mcp_servers` | MOSAA 核心 |
| `app/agents`（F4 图）、`app/mcp`、`app/services/chat_service.py` | 编排与工具接入 |
| `app/repositories/{db,session_repository,idempotency}.py` | 会话持久化与幂等 |
| `app/infra/{rate_limit,redis_client}.py` | 通用限流/缓存，非电商语义 |
| `app/guardrails/hallucination.py`、`app/memory/*` | 通用质量机制 |
| `app/prompts/*` | **重写**为空间领域（不是删除） |

### 2.3 明确不做

- 不改 F4 图拓扑与 F5 契约字段（除移除 `retriever/reranker` 形参）。
- 不改前端交互结构；仅清理引用旧类型处（若存在）。
- 不追回 git 历史：删除可 revert，历史保留。

## 3. 业务规则

| ID | 规则 |
|:--|:--|
| BR1 | 删除前先登记（migration register），删除后同一次提交更新状态。 |
| BR2 | 一次提交只做一个批次（B1 语料/文档 → B2 工具/ORM → B3 检索/提示词 → B5 清理），每批后测试必须绿。 |
| BR3 | 任何"删除后仍被引用"的符号必须同步改调用方，不允许用 try/except 吞 ImportError。 |
| BR4 | 保留文件不得含电商领域词（订单/物流/退货/优惠券等）；提示词重写后仍要能跑离线路径。 |
| BR5 | 残留扫描白名单只允许：迁移登记表、本规范、历史提交说明、`scripts/check_legacy.py` 自身。 |
| BR6 | 删除后 API 行为等价：F4 的 AC-1…AC-10、F5 的结构化字段仍成立。 |

## 4. 验收标准

**AC-1 语料**：`knowledge/` 只剩 `urban_policy/`（3 篇）；`ls knowledge/*.md` 为空。
**AC-2 文档**：`docs/` 不存在；README 不再链接旧文档。
**AC-3 工具**：工具注册表只含 `query_spatial_metrics`、`search_urban_policy`（+ MCP `health` 适配器除外）；`grep -rn "OrderRepository\|TrackShipmentTool\|ReturnPolicy" app` 为空。
**AC-4 ORM**：数据库仅剩 `sessions/messages/idempotency` 三表；订单模型与种子删除。
**AC-5 检索**：`app/retrieval/` 不存在；`mosaa_core` 仍是唯一检索实现；容器不再构建 hybrid/reranker。
**AC-6 编排**：`/chat` 与 `/chat/stream` 仍返回 F5 字段；拒答三类不变。
**AC-7 扫描**：`python scripts/check_legacy.py` 退出码 0，输出 `legacy scan clean`。
**AC-8 测试**：可运行测试全绿；删除的旧测试在 tasks 中逐项列出，不静默消失。
**AC-9 台账**：B1/B3/B4/B5 状态全部为已删除/已改写/保留，统计数字与行数一致。
**AC-10 前端**：`npm test` 与 `npm run build` 仍通过（前端无旧业务耦合）。

## 5. 待 Owner 裁定

> 本轮 Owner 已授权"直接开工"，默认：Q1 删除 `app/retrieval` 全部；Q2 重写而非删除 `app/prompts`；Q3 保留 `redis_client`（通用基础设施）；Q4 旧测试随能力删除。
