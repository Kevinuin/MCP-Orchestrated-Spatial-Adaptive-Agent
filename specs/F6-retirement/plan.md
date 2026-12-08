# F6 · 技术方案（退役执行）

> 版本：v0.1 · 规范：[spec.md](spec.md) · 任务：[tasks.md](tasks.md)

## 1. 批次与顺序

```
B1  语料 + 文档            （纯删除，无代码耦合）
B2  工具 + ORM + 路由契约   （改 container/registry/deps/repositories/schemas）
B3  旧检索 + 技能 + 提示词  （改 container/chat_service/capabilities/prompts）
B5  编排残留 + 测试清理 + 扫描（executor/planner/guardrail/intent/tests）
```

每批一个提交，批后跑 `pytest` 与 `mypy`，失败不进入下一批。

## 2. 关键改造点

### 2.1 容器

`build_container` 去掉 `build_retrieval`、`seed_demo_data`、`vector_store`、`reranker`；`AppContainer` 字段收敛为 `settings/llm/chat_service/engine/session_factory/redis/mcp_clients`。
`build_tool_registry` 只保留 `ToolRegistry()` 空注册 + MCP 适配器注入；删除 `app/tools/factory.py`。

### 2.2 ChatService

构造参数去掉 `retriever/reranker`；`_initial_state` 不再依赖检索器；`pending_action` 逻辑保留（协议通用），但移除订单缺参分支。

### 2.3 图与节点

- 删除 `nodes/retrieval.py`、`nodes/intent_overlay.py`。
- `executor.py` 的 `READ_FALLBACKS` 清空（仅 MCP 工具）。
- `planner.py` 删除 `match_skill/skill_to_plan`；离线只走规则规划器，在线只走 LLM + 能力校验。
- `guardrail.py` 的电商关键词表删除，保留通用越界/注入检测。
- `generate.py` 删除 `missing_order_id` 与电商离线答案 `_offline_answer`；只保留空间路径与拒答。
- `IntentLabel` 改为：`policy_question / spatial_query / greeting / out_of_scope`；分类提示词同步。

### 2.4 提示词

`answer/intent/planner/faithfulness/summary/complexity` 重写为空间领域、短小、无电商词；删除 `query_rewrite`、`self_rag` 提示词（对应节点已删）。

### 2.5 契约与健康

- `schemas/order.py` 删除；`schemas/retrieval.py` 保留 `Citation/RetrievedChunk`（被 chat/faithfulness 使用），字段名与前端一致。
- `/api/v1/capabilities` 只报告 `database/cache/llm/degraded`；`CapabilitiesResponse` 其余字段默认 "n/a" 或删除（前端未消费）。

## 3. 残留扫描

`scripts/check_legacy.py`：
- 扫描 `app/ frontend/src/ knowledge/ specs/ README.md eval/ scripts/ mcp_servers/ mosaa_core/ mosaa_contracts/`；
- 关键词：`OrderRepository|OrderItem|TrackShipmentTool|ReturnPolicy|aftersale|logistics|优惠券|退货|订单|物流|电商`；
- 白名单：`specs/F6-retirement/`、`.sdd/migration-register.md`、`scripts/check_legacy.py` 自身、`tests/` 中"已删除"断言；
- 命中即打印 `file:line` 并退出 2；无命中打印 `legacy scan clean`。

## 4. 测试与回滚

- 删除测试前先记录文件名与理由（tasks.md 表格），保证"少了的测试"可审计。
- 每批提交独立，可单独 revert；语料/文档删除不涉及运行时代码，风险最低，先做。
- 最终验证：`pytest`（可运行集）、`mypy`、`ruff`、`npm test`、`npm run build`、`python -m eval.runner --task all`（抽查 routing/retrieval 不回归）。
