# F5 · 原子任务（API/SSE + 前端 + 评测）

> 版本：v1.0（G3 已批准；T0–T9 已实现）· 规范：[spec.md](spec.md) · 方案：[plan.md](plan.md)
> 规则：一次一个任务、一次提交；开工前确认前置；交付必须给"已实现/已验证/未验证"。

## 执行状态（2026-12-08）

| 任务 | 状态 | 证据 |
|:--|:--|:--|
| T0 后端依赖 | ✅ | `fastapi==0.115.14` + starlette 0.46.2；`app.main` 可导入；既有 186 项不回退 |
| T1 schema/builder | ✅ | `test_response_builder.py`（6）+ `test_chat_schema.py`（3） |
| T2 装配与 SSE | ✅ | `test_chat_api_routes.py`（2）+ `test_chat_service_structured.py`（4） |
| T3 前端组件 | ✅ | 5 个组件；`StructuredSurfaces.test.tsx`（4） |
| T4 前端状态 | ✅ | SSE `tool` 事件、进度条、结构化字段填充；`npm test` 7 passed |
| T5 数据集替换 | ✅ | 4 套数据集 + `build_eval_sets.py --check`；旧三套已删除并登记 |
| T6 runner/MEASURED | ✅ | routing 100% / retrieval 95·100·97.5% / spatial 100% / e2e 100% |
| T7 端到端 | ✅ | 真实 API + Vite 代理实测：200、5 条证据、5 行地块（共 18） |
| T8 台账 | ✅ | roadmap / migration-register / tech-stack / 本文 |
| T9 回归 | ✅ | 后端 201 项通过；前端 7 项 + `npm run build` 通过 |

---

## 0. 任务地图

```
T0 后端依赖（fastapi）
      │
T1 响应 schema + builder（纯函数 + 单测）
      │
T2 ChatService 装配 + SSE tool 事件 + API 测试
      │
T3 前端类型与展示组件
      │
T4 前端 SSE/状态装配 + 示例问题 + 构建
      │
T5 评测数据集替换（4 套 + 生成脚本 + 删除旧集）
      │
T6 runner/metrics 重写 + MEASURED 实测
      │
T7 端到端结构化链路（API + SSE + 真服务）
      │
T8 台账与文档
      │
T9 回归与报告
```

---

## T0 · 后端 API 依赖

- **目标**：让 `app.main`、`TestClient` 可导入运行。
- **前置**：G3 通过。
- **允许修改**：无代码；仅环境（`pip install "fastapi==0.115.14"`）。
- **交付**：fastapi 与现有 starlette 0.46.2 / sse-starlette 2.4.1 兼容；`python -c "from app.main import create_app"` 成功。
- **验收**：`pytest` 既有 186 项不回退；`create_app()` 可构造（不启动 lifespan）。
- **回退**：卸载 fastapi；不影响既有功能。

## T1 · 响应 schema 与装配函数

- **目标**：把 `tool_results`/`reflection` 变成稳定的 API 字段，且不依赖 FastAPI。
- **前置**：T0。
- **允许修改**：`app/schemas/chat.py`、`app/schemas/agent.py`（`ToolResult.degraded`）、`app/mcp/tools.py`；新增 `app/services/response_builder.py`、`tests/unit/test_response_builder.py`、`tests/unit/test_chat_schema.py`。
- **交付**：
  1. 五个新模型 + `ChatResponse` 8 个可选字段；
  2. builder：证据 ≤5、地块 ≤20、`truncated` 合并、`degraded` 聚合、`index_version`；
  3. 旧载荷兼容测试（只含旧字段的 JSON 仍可 `model_validate`）。
- **验收**：`pytest tests/unit/test_response_builder.py tests/unit/test_chat_schema.py -q`；断言三种场景（政策/指标/拒答）。
- **回退**：revert T1。

## T2 · ChatService 装配与 SSE

- **目标**：真实响应带结构化字段；流式能看到工具进度。
- **前置**：T1。
- **允许修改**：`app/services/chat_service.py`、`tests/integration/test_chat_api_structured.py`（新增）。
- **交付**：
  1. `_to_response` 使用 builder；
  2. `stream()` 在工具节点后发 `tool` 事件（name/success/summary/degraded），顺序为 `started → node* → tool* → answer → done`；
  3. 依赖覆盖式 API 测试：stub container 验证序列化与事件，真实图验证字段。
- **验收**：`pytest tests/integration/test_chat_api_structured.py -q`；断言 AC-1/AC-2/AC-4/AC-8。
- **回退**：revert T2（响应回到只有旧字段）。

## T3 · 前端类型与展示组件

- **目标**：证据、地块、轨迹、拒答、降级五块可渲染。
- **前置**：T1（字段已定）。
- **允许修改**：`frontend/src/types.ts`；新增 4 个组件与样式；`MessageView.test.tsx` 扩展。
- **交付**：`EvidenceList` / `SpatialTable` / `ToolTrace` / `RefusalBanner`；`MessageView` 组合；降级徽标。
- **验收**（取决于工具链）：
  - 能装依赖：`cd frontend && npm test -- --run` 通过；
  - 不能装：逐组件人工核对 + `tsc` 类型审查，报告中标注 `[未验证：前端工具链缺失]`。
- **回退**：revert T3（界面回到只有回答与引用）。

## T4 · 前端 SSE 与状态装配

- **目标**：流式过程中出现路由/工具/反思进度，结束后结构化区域完整。
- **前置**：T3。
- **允许修改**：`frontend/src/lib/sse.ts`、`hooks/useChat.ts`、`App.tsx`、`lib/api.ts`（如需）、`App` 示例问题。
- **交付**：`tool` 事件解析与汇总；答案到达后填充 `evidences/spatial/reflection/degraded`；示例问题改为"政策 / 指标 / 复合"三条。
- **验收**：同 T3 的工具链判定；若可运行，`npm run build` 通过。
- **回退**：revert T4。

## T5 · 评测数据集替换

- **目标**：四套空间领域数据集 + 期望值可复现。
- **前置**：T0（不依赖前端）。
- **允许修改**：新增 `eval/dataset/{routing_60,retrieval_40,spatial_30,e2e_15}.jsonl`、`scripts/build_eval_sets.py`；删除三个旧文件；`.sdd/migration-register.md`（B4 评测行）。
- **交付**：
  1. 数据集规模 60/40/30/15，字段符合 plan §4.1；
  2. `build_eval_sets.py` 从固定夹具重算 `spatial_30` 的期望集合，幂等；
  3. 旧文件删除并单独提交。
- **验收**：`python scripts/build_eval_sets.py --check` 通过；每行可 `json.loads`；`spatial_30` 的期望与 SQLite 实际一致。
- **回退**：`git revert`（旧集在历史中）。

## T6 · runner/metrics 与 MEASURED

- **目标**：一条命令跑四个任务并产出可核对数字。
- **前置**：T5。
- **允许修改**：`eval/runner.py`、`eval/metrics.py`、`eval/MEASURED.md`。
- **交付**：`--task {routing,retrieval,spatial,e2e,all}`；新增 `routing_accuracy / set_equality / refusal_accuracy`；报告写 `eval/reports/`（gitignored）；MEASURED 写清环境与命令。
- **验收**：`python -m eval.runner --task all` 输出四段摘要；MEASURED 数字与输出一致（逐项核对）。
- **回退**：revert T6。

## T7 · 端到端结构化链路

- **目标**：API 返回的结构与前端消费的结构完全一致。
- **前置**：T2、T4、T6。
- **允许修改**：`tests/integration/test_chat_api_structured.py`（补用例）、`frontend/src/lib/sse.test.ts`。
- **交付**：真实图 + 真实 MCP 服务下，`POST /chat` 与 `/chat/stream` 的结构化字段断言；SSE 事件顺序断言；AC-3/AC-5/AC-6/AC-7。
- **验收**：`pytest tests/integration/test_chat_api_structured.py -q` 全绿；前端解析测试（若工具链可用）。
- **回退**：删测试。

## T8 · 台账与文档

- **目标**：M4 状态、评测口径、旧资产登记一致。
- **前置**：T7。
- **允许修改**：`.sdd/roadmap.md`、`.sdd/tech-stack.md`、`.sdd/migration-register.md`、`specs/F5-api-frontend/*`。
- **交付**：F5 状态 → 已实现；roadmap M4 更新；登记表标注旧评测集已替换（B4 评测部分关闭）；tech-stack 状态表补"前端结构化展示"。
- **验收**：文档中的字段名与 `app/schemas/chat.py` 一致（grep 校验）。
- **回退**：revert 文档提交。

## T9 · 回归与交付报告

- **目标**：收口。
- **前置**：T8。
- **交付**：既有 186 项 + F5 新增全绿；ruff/mypy 干净；四态报告；明确列出前端/评测的未验证项。
- **验收**：每条"已验证"附命令与输出；不得以"全量通过"描述子集。

---

## 明确不在本任务集内

| 项 | 归属 |
|:--|:--|
| 删除旧电商知识库/工具 | F6 |
| 登录鉴权、多租户 | 非目标 |
| 地图/GIS 可视化 | 非目标 |
| CI 接入评测 | 后续 |
