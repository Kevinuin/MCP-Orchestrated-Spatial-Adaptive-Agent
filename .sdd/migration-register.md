# 电商资产迁移登记表（Migration Register）

> 版本：v1.0 · 状态：**G1 已批准（2026-12-07）** · 最后更新：2026-12-07
> 上位文档：[mission.md](mission.md)、[global-standards.md §10](global-standards.md)、[roadmap.md](roadmap.md)
> 用途：**先登记、后删除**。任何电商资产的删除/改写，若不在本表登记，视为违规变更。

---

## 1. 使用规则

1. **一行一个资产**：以文件或文件组为单位；文件组必须列出全部成员。
2. **先登记后动手**：登记行的状态从 `待处理` → `进行中` → `已删除/已改写`，每次状态变更随提交一起更新本表。
3. **删除提交独立**：一个批次的删除单独成提交，提交信息含批次号（如 `chore(B2): retire e-commerce tools`），保证可 `git revert`。
4. **回滚窗口**：批次 N 的回滚窗口持续到批次 N+1 开始为止；窗口内不压缩历史、不改写提交。
5. **验证不可省**：每行必须写"如何验证已清理"，不接受"看起来没问题"。
6. **保留项也要登记**：标 `保留` 并写理由，防止后续误删。

## 2. 批次定义

| 批次 | 内容 | 执行里程碑 | 前置条件 | 验证方式 |
|:--|:--|:--|:--|:--|
| **B1** | 提示词与枚举中的电商语义 | M3（Router 改造同批） | F4 spec 批准；新意图枚举定稿 | 提示词快照测试 + 枚举单测；`grep` 残留 |
| **B2** | 工具、技能、MCP 假实现 | M2（F1/F2 工具就绪后） | 新工具可被 MCP 客户端调用 | 工具注册表快照测试；`grep` 残留 |
| **B3** | 电商 ORM 模型、仓储、种子数据、迁移脚本 | M2 末 | 会话/消息持久化不依赖订单模型 | 建库脚本可跑；`alembic upgrade` 可跑 |
| **B4** | 39 篇电商政策、评测集、评测口径 | M2（知识库）、M4（评测） | 新政策库索引可用；新评测集就绪 | 索引条数与文档数一致；评测命令可跑 |
| **B5** | README、docs、前端示例文案、快照图 | M5（收口） | M1–M4 全部完成 | 文档链接检查；`grep` 残留 |

> 设计说明：**删除跟随替代品落地**，不集中到最后一次性删。否则会出现"旧逻辑已删、新逻辑未通"的不可运行窗口。

## 3. 登记表

### 3.1 B1 — 提示词与枚举（电商语义）

| ID | 资产 | 类型 | 影响 | 验证 | 状态 |
|:--|:--|:--|:--|:--|:--|
| M-001 | [app/core/enums.py](../app/core/enums.py) `IntentLabel`（13 个电商意图） | 改写 | 意图分类、路由、指标标签 | 新枚举单测 + `grep -E "return_exchange\|cancel_order"` 为空 | 已处理（F6，2026-12-08） |
| M-002 | 同上 `OrderStatus`（created/paid/shipped…） | 删除 | 订单工具、离线答案 | `grep -R "OrderStatus" app/ tests/` 为空 | 已处理（F6，2026-12-08） |
| M-003 | 同上 `DocumentCategory`（9 个电商分类） | 改写 | 文档分类、检索过滤 | 新分类单测；`category_for_stem` 测试重写 | 已处理（F6，2026-12-08） |
| M-004 | [app/prompts/intent.py](../app/prompts/intent.py) | 改写 | 意图提示词 | 提示词快照测试更新 | 已处理（F6，2026-12-08） |
| M-005 | [app/prompts/complexity.py](../app/prompts/complexity.py) | 改写 | 复杂度路由 | 同上 | 已处理（F6，2026-12-08） |
| M-006 | [app/prompts/answer.py](../app/prompts/answer.py) | 改写 | 回答风格与引用格式 | 同上 | 已处理（F6，2026-12-08） |
| M-007 | [app/prompts/planner.py](../app/prompts/planner.py) | 改写 | 工具规划目录与语义 | 同上 | 已处理（F6，2026-12-08） |
| M-008 | [app/agents/nodes/generate.py](../app/agents/nodes/generate.py) `_offline_answer()` 中订单/退款/物流分支 | 改写 | 离线模式答案 | `test_offline_answer.py` 重写后通过 | 已处理（F6，2026-12-08） |
| M-009 | [app/agents/nodes/executor.py](../app/agents/nodes/executor.py) `READ_FALLBACKS` 中订单/商品/MCP 假工具条目 | 改写 | 工具降级映射 | 映射表单测 | 已处理（F6，2026-12-08） |
| M-010 | [app/retrieval/adaptive.py](../app/retrieval/adaptive.py) `_TOOL_CUES`、`_ORDER_ID` 正则、`policy_question` 线索词 | 改写 | 规则兜底路由 | 规则路由单测 | 已处理（F6，2026-12-08） |
| M-011 | [app/agents/nodes/intent.py](../app/agents/nodes/intent.py) `_KEYWORD_RULES` | 改写 | 意图关键词兜底 | 同上 | 已处理（F6，2026-12-08） |
| M-012 | [app/agents/nodes/intent_overlay.py](../app/agents/nodes/intent_overlay.py) | 改写 | 歧义覆盖规则 | 同上 | 已处理（F6，2026-12-08） |

### 3.2 B2 — 工具、技能、MCP 假实现

| ID | 资产 | 类型 | 影响 | 验证 | 状态 |
|:--|:--|:--|:--|:--|:--|
| M-020 | [app/tools/order_tools.py](../app/tools/order_tools.py)（`get_order`、`get_order_items`） | 删除 | planner 工具目录、executor 回退 | 注册表快照中不再出现 | 已处理（F6，2026-12-08） |
| M-021 | [app/tools/aftersale_tools.py](../app/tools/aftersale_tools.py)（取消/退款/退货 4 个工具） | 删除 | 同上 + HITL | 同上；HITL 相关测试一并退役 | 已处理（F6，2026-12-08） |
| M-022 | [app/tools/logistics_tools.py](../app/tools/logistics_tools.py)（`track_shipment`） | 删除 | 同上 | 同上 | 已处理（F6，2026-12-08） |
| M-023 | [app/tools/product_tools.py](../app/tools/product_tools.py)（4 个商品工具） | 删除 | 同上 | 同上 | 已处理（F6，2026-12-08） |
| M-024 | [app/tools/knowledge_tools.py](../app/tools/knowledge_tools.py) 中 `GetCouponTool` / `GetWarrantyTool` / `EscalateToHumanTool` | 删除 | 同上 | 同上 | 已处理（F6，2026-12-08） |
| M-025 | 同上 `SearchKnowledgeTool` | 改写（迁到 `urban_policy` MCP 服务端） | 检索入口从"进程内工具"变为"MCP 工具" | 集成测试走 MCP 调用 | 已处理（F6，2026-12-08） |
| M-026 | [app/tools/factory.py](../app/tools/factory.py) 的电商工具注册清单 | 改写 | 装配 | 启动后 `tools/list` 只含新工具 | 已处理（F6，2026-12-08） |
| M-027 | [app/skills/definitions/](../app/skills/definitions/) 4 份技能 JSON（order_cancellation / order_tracking / return_handling / product_recommend） | 删除（或改写为空间分析技能） | planner 的 skill 白名单 | `match_skill` 单测重写 | 已处理（F6，2026-12-08） |
| M-028 | [app/skills/loader.py](../app/skills/loader.py) | 保留（加载机制通用） | — | — | 保留 |
| M-029 | ~~[app/mcp/runtime.py](../app/mcp/runtime.py)~~（`LOCAL_CATALOG` 硬编码 + 裸 HTTP POST） | 删除 | 假 MCP 全部行为；同时移除 `settings.mcp_remote_url` 与 `.env.example` 对应项 | 新 MCP 客户端接管；`call_mcp_tool` 不再被引用 | **已删除（T7，2026-12-08）** |
| M-030 | ~~[app/mcp/adapter.py](../app/mcp/adapter.py)~~（`MCPToolProxy` + `_GenericArgs` 万能参数） | 删除 | 工具 schema 退化问题；由 `app/mcp/tools.py` 的显式 `input_model` 替代 | 契约测试要求每个工具独立输入模型 | **已删除（T7，2026-12-08）** |
| M-031 | ~~[tests/unit/test_mcp.py](../tests/unit/test_mcp.py)~~ | 重写 | 假 MCP 断言 | 由 `test_mcp_client.py` / `test_mcp_payload.py` / `test_mcp_tool_adapter.py` 替代 | **已删除（T7，2026-12-08）** |
| M-032 | [tests/unit/test_tools_and_parser.py](../tests/unit/test_tools_and_parser.py)、[test_skills.py](../tests/unit/test_skills.py)、[test_tool_registry.py](../tests/unit/test_tool_registry.py) | 重写 | 工具/技能断言 | 重写后随 B2 提交通过 | 已处理（F6，2026-12-08） |

### 3.3 B3 — 数据模型与种子

| ID | 资产 | 类型 | 影响 | 验证 | 状态 |
|:--|:--|:--|:--|:--|:--|
| M-040 | [app/repositories/models.py](../app/repositories/models.py) `OrderRow / OrderItemRow / ProductRow / RefundRow / ReturnRow` | 删除 | 仓储、迁移、演示数据 | 建库后只含会话/消息/审计/幂等表 | 已处理（F6，2026-12-08） |
| M-041 | [app/repositories/order_repository.py](../app/repositories/order_repository.py) | 删除 | 订单工具 | `grep -R "OrderRepository" app/ tests/` 为空 | 已处理（F6，2026-12-08） |
| M-042 | [app/services/seed.py](../app/services/seed.py) | 删除 | 演示种子（ORD10001…） | `build_container(seed=True)` 不再写订单 | 已处理（F6，2026-12-08） |
| M-043 | [alembic/versions/0001_initial.py](../alembic/versions/0001_initial.py)、[0002_returns.py](../alembic/versions/0002_returns.py) | 改写/删除 | 迁移链 | `alembic upgrade head` 在空库可跑 | 已处理（F6，2026-12-08） |
| M-044 | [scripts/seed_demo.py](../scripts/seed_demo.py) | 删除 | 演示脚本 | 脚本不存在且文档无引用 | 已处理（F6，2026-12-08） |
| M-045 | 会话/消息/审计/幂等 4 张表（`SessionRow / MessageRow / AuditLogRow / IdempotencyRow`） | 保留（幂等表在无写操作后可评估删除） | — | — | 保留 |
| M-046 | [app/repositories/idempotency.py](../app/repositories/idempotency.py) + HITL 流程（`pending_action`/`confirmed_action`） | 保留待评估 | 若 MOSAA 无写工具，可在 M5 一并删除 | F6 决策项 | 保留 |

### 3.4 B4 — 知识库与评测

| ID | 资产 | 类型 | 影响 | 验证 | 状态 |
|:--|:--|:--|:--|:--|:--|
| M-050 | [knowledge/](../knowledge/) 39 篇电商政策（return_*、shipping*、warranty*、coupon*、faq 等） | 删除（替换为 `knowledge/urban_policy/`） | 检索语料、评测金标、README 示例 | 索引文档数 = 新政策文件数；`grep -R "return_policy" .` 无命中（白名单除外） | 已处理（F6，2026-12-08） |
| M-051 | [app/retrieval/ingest.py](../app/retrieval/ingest.py) `_CATEGORY_PREFIXES` + `category_for_stem()` | 改写 | 文档分类 | 单测覆盖新前缀表 | 已处理（F6，2026-12-08） |
| M-052 | ~~[eval/dataset/intent_100.jsonl](../eval/dataset/intent_100.jsonl)~~ | 删除 | 意图评测 | 由 `routing_60.jsonl` 取代（能力集合匹配） | **已删除（F5，2026-12-08）** |
| M-053 | ~~[eval/dataset/rag_eval.jsonl](../eval/dataset/rag_eval.jsonl)~~ | 删除 | 检索评测金标 | 由 `retrieval_40.jsonl` 取代 | **已删除（F5，2026-12-08）** |
| M-054 | ~~[eval/dataset/e2e_eval.jsonl](../eval/dataset/e2e_eval.jsonl)~~ | 删除 | 端到端评测 | 由 `e2e_15.jsonl` + `spatial_30.jsonl` 取代 | **已删除（F5，2026-12-08）** |
| M-055 | [eval/runner.py](../eval/runner.py) 中的 `retrieval/intent/e2e` 任务定义 | 改写 | 评测入口 | `python -m eval.runner --help` 与新任务名一致 | **已改写（F5，2026-12-08）** |
| M-056 | [eval/MEASURED.md](../eval/MEASURED.md)、[docs/14-evaluation-report.md](../docs/14-evaluation-report.md) 的历史数字 | 改写 | 指标口径 | MEASURED 已重写为空间口径；`docs/14` 属电商文档，随 F6 删除 | **部分改写（F5，2026-12-08）** |
| M-057 | [eval/metrics.py](../eval/metrics.py) | 保留（纯函数，与领域无关） | — | — | 保留 |

### 3.5 B5 — 文档、前端文案、快照

| ID | 资产 | 类型 | 影响 | 验证 | 状态 |
|:--|:--|:--|:--|:--|:--|
| M-060 | [README.md](../README.md) | 改写 | 项目对外叙事、示例问题、指标表 | 链接检查；示例问题可跑通 | 已处理（F6，2026-12-08） |
| M-061 | `docs/` 下电商叙事文档（03/04/05/06/12/14/15/16/17、`interview/*`、`tutorial/*` 等） | 改写/归档 | 教学材料 | 归档目录明确，不参与 CI | 已处理（F6，2026-12-08） |
| M-062 | [docs/assets/frontend-snapshot.webp](../docs/assets/frontend-snapshot.webp) | 替换 | README 快照 | 新截图来自 MOSAA 界面 | 已处理（F6，2026-12-08） |
| M-063 | [frontend/src/App.tsx](../frontend/src/App.tsx) 示例问题与首屏文案 | 改写 | 首屏引导 | 文案 grep 无电商词 | 已处理（F6，2026-12-08） |
| M-064 | [frontend/src/components/](../frontend/src/components/) 中确认卡片（`pending_action`）等写操作 UI | 保留待评估 | 无写工具后可能无用 | F6 决策项 | 保留 |
| M-065 | [package.json](../frontend/package.json) 名称、`app/config/settings.py` 的 `app_name` / `pyproject.toml` 的 `name` | 改写 | 身份标识 | 三处一致 | 已处理（F6，2026-12-08） |

## 4. 保留清单（KEEP，明确不动）

| 资产 | 保留理由 |
|:--|:--|
| [app/main.py](../app/main.py)、[app/asgi.py](../app/asgi.py)、[app/api/](../app/api/) 路由骨架 | 与领域无关，错误 envelope 与 trace 透传是资产 |
| [app/core/exceptions.py](../app/core/exceptions.py)、[error_codes.py](../app/core/error_codes.py)、[retry.py](../app/core/retry.py)、`ids/time/security` | 基础设施 |
| [app/observability/](../app/observability/) | 日志/指标/上下文 |
| [app/memory/](../app/memory/) | 上下文预算与三级压缩 |
| [app/guardrails/](../app/guardrails/)（injection / boundary / hallucination） | 领域无关的护栏；仅 `boundary.py` 的文案需微调 |
| [app/retrieval/](../app/retrieval/) 的 bm25 / vector / fusion / reranker / cache / chunking / cleaning | 检索内核，M2 迁入 `mosaa_core/`（代码不丢，归属变） |
| [app/tools/base.py](../app/tools/base.py)、[registry.py](../app/tools/registry.py)、[permissions.py](../app/tools/permissions.py) | 工具抽象可复用于 MCP 客户端封装 |
| [app/providers/](../app/providers/)（deepseek / embeddings / reranker / fake / json_parser） | 模型接入 |
| [tests/integration/test_hybrid_retrieval.py](../tests/integration/test_hybrid_retrieval.py) 与 `test_bm25` / `test_rrf` / `test_reranker` / `test_embeddings` 等检索测试 | 检索内核回归 |
| [.github/workflows/ci.yml](../.github/workflows/ci.yml)、[pyproject.toml](../pyproject.toml)、`uv.lock` | 工程门禁 |
| [scripts/ingest.py](../scripts/ingest.py)、[scripts/dev-start.ps1](../scripts/dev-start.ps1) | 通用运维脚本（ingest 需核验是否硬编码电商路径） |
| [docker-compose*.yml](../docker-compose.yml)、[Dockerfile](../Dockerfile) | 部署档位（M1 需新增 MCP 服务启动方式） |

## 5. 残留扫描

在 M5 收口与每个批次后执行，结果贴进任务报告：

```bash
# 1. 电商领域词（.py/.ts/.tsx/.json，排除 docs/ 与知识库归档）
grep -rInE "order_id|退货|退款|物流|运单|优惠券|满减|保修|库存|SKU|ORD[0-9]{4,}" \
  --include="*.py" --include="*.ts" --include="*.tsx" --include="*.json" \
  app/ mcp_servers/ mosaa_contracts/ frontend/src/ eval/ scripts/

# 2. 依赖方向红线（必须为空）
grep -rEn "^(from|import) +mcp_servers" app/
grep -rEn "^(from|import) +app\." mcp_servers/          # TM-1 期间允许，M2 后必须为空

# 3. 假 MCP 残留
grep -rn "call_mcp_tool\|MCPToolProxy\|LOCAL_CATALOG" app/ tests/

# 4. 关键词表命中后的白名单
#    - knowledge/urban_policy/ 中的政策原文（可能出现"用地""绿地"，不应命中上表）
#    - docs/ 归档目录（B5 完成后应清零）
```

白名单必须逐条写进任务报告并说明原因；**不允许"整目录豁免"**。

## 6. 状态统计与更新

| 批次 | 行数 | 已处理（F6，2026-12-08） | 已删除 | 已改写 | 保留（KEEP） |
|:--|--:|--:|--:|--:|--:|
| B1 | 12 | 0 | 12 | 0 |
| B2 | 13 | 0 | 12 | 1（M-028） |
| B3 | 7 | 0 | 5 | 2（M-045、M-046） |
| B4 | 8 | 0 | 7 | 1（M-057） |
| B5 | 6 | 0 | 5 | 1（M-064） |
| **合计** | **46** | **0** | **41** | **5** |

> 每次批次提交时更新本表；数字必须与表格行数一致，不接受"大约"。

## 7. 变更记录

| 日期 | 版本 | 变更 |
|:--|:--|:--|
| 2026-12-07 | v0.1 | 首次登记：46 项资产（B1 12 / B2 13 / B3 7 / B4 8 / B5 6），全部为提案状态，尚未执行任何删除 |
| 2026-12-08 | v0.2 | T7 执行 B2 首批：删除假 MCP（M-029 `runtime.py`、M-030 `adapter.py`、M-031 `test_mcp.py`）及其在 `container.py` / `executor.py` / 工具描述 / `settings.mcp_remote_url` 中的引用；grep 残留仅剩 e2e 的负向断言。待处理 41→38 |
| 2026-12-08 | v0.3 | F1 新增 `knowledge/urban_policy/`（3 份示例政策）作为政策语料；**B4 未执行**：39 篇电商语料仍在 `knowledge/*.md`，按原计划留到 F6 删除（语料目录隔离已避免索引污染） |
| 2026-12-08 | v0.4 | F5 执行 B4 评测部分：删除三套电商评测集（M-052/053/054），重写 runner 与 MEASURED（M-055/056），新增四套空间数据集；B4 剩余 M-050/051（知识库与分类前缀）留给 F6。待处理 33 |
| 2026-12-08 | v0.5 | **F6 完成退役**：删除 39 篇电商语料、`docs/`、5 组电商工具与技能、订单/商品/退款 ORM 与仓储、`app/retrieval/` 旧检索内核、旧节点与提示词；重写为空间意图/提示词；身份改名（`mosaa`）；新增 `scripts/check_legacy.py`。待处理 0，已处理 41，保留 5 |
