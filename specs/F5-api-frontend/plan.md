# F5 · 技术方案（API/SSE + 前端 + 评测）

> 版本：v0.1（G3 待批）· 规范：[spec.md](spec.md) · 任务：[tasks.md](tasks.md)
> 上位文档：[tool-contract.md](../shared/tool-contract.md)、[error-codes.md](../shared/error-codes.md)、[tech-stack.md](../../.sdd/tech-stack.md)

---

## 1. 技术目标

1. **结构化透传**：图里已有的 `tool_results`（含 envelope 输出）与 `reflection` 原样变成 API 字段，不在装配层重新推断。
2. **纯增量**：旧字段不变，新字段全可选；旧前端不升级也不会崩。
3. **前端可解释**：轨迹、证据、地块、拒答、降级五块信息都能看见。
4. **评测可复现**：数据集 + runner + 口径进仓库；数字必须来自实际运行，并标注环境。

## 2. 后端改造

### 2.1 文件清单

| 文件 | 变更 |
|:--|:--|
| `app/schemas/agent.py` | `ToolResult` 增加 `degraded: bool = False`（由适配器从 `ToolOutcome.meta.degraded` 写入） |
| `app/schemas/chat.py` | 新增 `EvidenceOut / SpatialFactOut / SpatialResultOut / ReflectionOut / ToolTraceOut`；`ChatResponse` 增加 8 个可选字段 |
| `app/services/response_builder.py` | **新增纯函数**：从 `AgentState` 抽取结构化字段（可单测，不依赖 FastAPI） |
| `app/services/chat_service.py` | `_to_response` 改用 builder；`stream()` 为每个工具结果发 `tool` 事件 |
| `app/mcp/tools.py` | 适配器把 `meta.degraded` 写入 `ToolResult` |
| `app/api/routes/chat.py` | 无需改（响应模型自动扩展） |
| `tests/unit/test_response_builder.py` | 新增：抽取、截断、降级、空结果 |
| `tests/unit/test_chat_schema.py` | 新增：旧响应载荷仍可校验（向后兼容） |
| `tests/integration/test_chat_api_structured.py` | 新增：TestClient 走真实图 + 两个 MCP 服务 |

### 2.2 抽取规则（response_builder）

```python
MAX_SPATIAL_ROWS = 20

def build_structured_payload(state) -> dict:
    tools = [ToolTraceOut(name=r.name, success=r.success, error=r.error,
                          summary=_summary(r), degraded=r.degraded)
             for r in state.get("tool_results") or []]
    evidences = [EvidenceOut(**item) for r in results if r.name == POLICY_TOOL
                 for item in (r.output or {}).get("evidences", [])][:5]
    spatial = _spatial(results)        # rows[:20], truncated |= len(rows) > 20
    reflection = state.get("reflection")
    index_version = first non-null output.get("index_version")
    degraded = any(tool.degraded for tool in tools)
```

`summary` 规则：政策 → `"{n} 条证据"`；指标 → `"{matched} 个地块"`；失败 → 错误码。

### 2.3 SSE

```
started → node(route_capabilities, capabilities 可见)
        → node(plan_tasks) → node(execute_tools) + tool 事件（每个工具一条）
        → node(reflect, reflection) [→ node(execute_tools)+tool … 重试时重复]
        → node(generate_answer) → token* → answer(完整 ChatResponse) → done
```

- `tool` 事件只携带摘要，不重复大字段；完整数据在 `answer` 中。
- 顺序保证：`answer` 仍在图完成后发送（现有实现不变）。

### 2.4 兼容与体积

- `evidences ≤5`、`spatial.rows ≤20`；`excerpt` 已在服务端截断 800。
- 新字段默认 `[]` / `null` / `false`；Pydantic 模型保证旧 JSON 可校验。

## 3. 前端改造

| 文件 | 变更 |
|:--|:--|
| `frontend/src/types.ts` | 新增 `Evidence`、`SpatialFact`、`SpatialResult`、`Reflection`、`ToolTrace`；`ChatResponse` 扩展；`StreamEvent` 增加 `tool` |
| `frontend/src/components/EvidenceList.tsx` | 证据卡片（折叠、章节、分数口径） |
| `frontend/src/components/SpatialTable.tsx` | 地块表（版本/截面/截断提示） |
| `frontend/src/components/ToolTrace.tsx` | 能力 → 工具 → 反思 轨迹条 |
| `frontend/src/components/RefusalBanner.tsx` | 拒答原因 + 错误码 |
| `frontend/src/components/MessageView.tsx` | 组合上述组件；降级徽标 |
| `frontend/src/lib/sse.ts` | 解析 `tool` 事件并回调 |
| `frontend/src/hooks/useChat.ts` | 汇总 tool 事件到消息 |
| `frontend/src/App.tsx` | 示例问题改为空间领域三条；透传新字段 |
| `frontend/src/styles.css` | 新组件样式（沿用现有暗色主题变量） |

约束：
- 不引入新 UI 框架/依赖（避免锁文件与安装风险）。
- 组件纯展示，数据从 props 来；便于用 vitest 快照/断言测试。
- 所有中文文案集中在组件内，不散落在 App。

## 4. 评测替换

### 4.1 数据集

| 文件 | 结构 | 生成方式 |
|:--|:--|:--|
| `eval/dataset/routing_60.jsonl` | `{query, expected_capabilities[]}` | 人工编写（5 类 ×12） |
| `eval/dataset/retrieval_40.jsonl` | `{query, expected_policy_id, expected_section_contains?}` | 人工编写，覆盖 3 份政策的主要条款 |
| `eval/dataset/spatial_30.jsonl` | `{query, expected_plot_ids[], expected_matched_count}` | 人工写查询，`scripts/build_eval_sets.py` 用固定夹具计算期望值 |
| `eval/dataset/e2e_15.jsonl` | `{query, expect_refused, expect_error_code?, expect_tools[], must_contain[], min_evidence}` | 人工编写 |

旧文件 `intent_100 / rag_eval / e2e_eval` 在 T5 删除并登记（B4 评测部分提前）。

### 4.2 runner / metrics

| 任务 | 做法 | 指标 |
|:--|:--|:--|
| `routing` | 调 `decide_capabilities`（纯函数） | `accuracy`、混淆矩阵（打印） |
| `retrieval` | 起 `PolicyIndex` + `PolicySearcher` | `P@1`、`R@3`、`section_hit` |
| `spatial` | 调真实 `PolicyIndex`? 否：直接用 `build_plan` + SQLite | `set_match`、`count_match` |
| `e2e` | 跑真实图（离线 LLM + 真实 MCP 服务） | `pass_rate`、`refusal_accuracy` |

`eval/metrics.py` 增补纯函数：`set_equality`、`refusal_accuracy`、`routing_accuracy`。
`eval/runner.py` 重写入口：`--task {routing,retrieval,spatial,e2e,all}`，输出 JSON 到 `eval/reports/<date>-<task>.json`（gitignored）并打印摘要。

### 4.3 口径

`eval/MEASURED.md` 必须写清：数据来源（示例语料/合成数据）、环境（无向量模型 → BM25 降级）、命令、日期、不可复现说明。**不复制旧电商数字。**

## 5. 测试策略

| 层 | 内容 | 依赖 |
|:--|:--|:--|
| 单元 | builder 抽取/截断/降级；旧载荷兼容；refusal 字段映射 | 无 |
| API 集成 | `TestClient` + 依赖覆盖（stub container）→ 断言 200/字段/SSE 事件序列 | `fastapi`、`httpx` |
| 图集成 | 真实图 + 真实 MCP（沿用 F4 环境）→ 断言结构化字段 | 已有 |
| 评测 | `python -m eval.runner --task all` 在示例语料上跑出数字 | 已有 |
| 前端 | `npm test`（vitest）：组件渲染 + SSE 解析 | **node/npm**（见风险） |

## 6. 风险

| 风险 | 影响 | 缓解 |
|:--|:--|:--|
| 前端工具链缺失：`node` 不在 PATH，`frontend/node_modules` 不存在 | `npm run build` / vitest 可能跑不了 | 先探测；能装则装，不能则**明确标注前端未验证**，不伪造构建结果 |
| fastapi 版本与 starlette 0.46.2 的兼容 | API 测试可能装不上 | 先装 `fastapi==0.115.14` 验证导入；失败则记录并降级为"schema 单测" |
| SSE 事件顺序 | 前端轨迹错乱 | 顺序断言测试（started/node/tool/answer/done） |
| 响应体积 | 大结果拖慢前端 | rows ≤20、evidences ≤5、excerpt ≤800 |
| 评测数字被误读 | 面试翻车 | MEASURED.md 写明口径与"示例数据"边界；拒绝与旧电商数字混用 |
| 旧评测删除不可逆 | 回滚困难 | 删除单独提交；保留 git 历史；migration-register 登记 |

## 7. 未决问题

| # | 问题 | 建议 |
|:--|:--|:--|
| P1 | 是否给前端加"复制证据"按钮？ | 不加；演示不需要，避免额外测试面 |
| P2 | SSE 是否发 `evidence` 细粒度事件？ | 不发；`answer` 一次给全，避免重复与顺序问题 |
| P3 | 评测是否纳入 CI？ | 本期只提供命令；CI 接入留给后续（需模型/服务依赖） |
