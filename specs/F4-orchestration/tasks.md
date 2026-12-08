# F4 · 原子任务（Router + Plan-Execute-Reflect）

> 版本：v1.0（G3 已批准；T0–T9 已实现）· 最后更新：2026-12-08 · 规范：[spec.md](spec.md) · 方案：[plan.md](plan.md)
> 规则：一次一个任务、一次提交；开工前确认前置；交付必须给"已实现/已验证/未验证"。

## 执行状态（2026-12-08）

| 任务 | 状态 | 证据 |
|:--|:--|:--|
| T0 错误码 | ✅ | `EVIDENCE_INSUFFICIENT` / `EVIDENCE_UNSUPPORTED`；MCP 五码正式入枚举；`test_error_codes.py` |
| T1 测试环境 | ✅ | langgraph / sqlalchemy / aiosqlite 安装并可导入（版本高于项目 pin，见 roadmap R11） |
| T2 能力与信号 | ✅ | `test_capability_routing.py`（16 项） |
| T3 规则规划器 | ✅ | `test_rule_planner.py`（7 项） |
| T4 路由节点与图 | ✅ | `test_graph_topology.py`（2 项）；`retrieve_docs` 已退出空间路径 |
| T5 Reflector | ✅ | `test_reflector.py`（13 项：三成因/动作/终止/不可用/引用保留） |
| T6 拒答与分层 | ✅ | `test_refusal_mapping.py`（7 项：文案、错误码、核验跳过与恰好一次） |
| T7 端到端 | ✅ | `test_orchestration_graph.py`（10 项：AC-1…AC-9 + 规则规划器） |
| T8 台账 | ✅ | 本文、spec、roadmap、tech-stack、error-codes |
| T9 回归 | ✅ | 186 项可运行测试通过；ruff/mypy 干净 |

---

## 0. 任务地图

```
T0 错误码 + 契约文档（EVIDENCE_*）
      │
T1 测试环境（langgraph / sqlalchemy / aiosqlite）
      │
T2 能力与信号提取（capabilities.py）
      │
T3 规则规划器（planner_rules.py）+ 接入 planner 离线路径
      │
T4 路由节点 + 图拓扑 + 状态字段
      │
T5 Reflector 节点（三成因/动作/终止）
      │
T6 拒答文案 + 忠实度守卫 + SSE 事件
      │
T7 端到端集成测试（AC-1…AC-10，真 MCP + OfflineLLM）
      │
T8 台账与文档
      │
T9 回归与交付报告
```

---

## T0 · 编排层错误码与契约文档

- **目标**：把 A/B/C 三种成因变成可区分、可测试的稳定错误码。
- **前置**：G3 批准 Q1。
- **允许修改**：`app/core/error_codes.py`（新增 2 个枚举值）、新建 `specs/shared/error-codes.md`、`tests/unit/test_error_codes.py`（新建）。
- **交付**：`EVIDENCE_INSUFFICIENT`、`EVIDENCE_UNSUPPORTED`；错误码总表（编排层 + 工具层 + 传输层，含 HTTP/文案/触发条件）；既有码不重命名。
- **验收**：`pytest tests/unit/test_error_codes.py -q`；断言新码存在、字符串唯一、现有码未变。
- **回滚**：revert T0。

## T1 · 测试环境

- **目标**：让图与执行节点可导入、可测试。
- **前置**：T0。
- **允许修改**：`pyproject.toml`、`uv.lock`（如可锁）。
- **交付**：安装 `langgraph>=0.2.50,<0.3`、`langchain-core>=0.3.20,<0.4`、`sqlalchemy>=2.0.36,<2.1`、`aiosqlite`；验证 `from app.agents.graph import build_graph` 可导入。
- **验收**：`python -c "from app.agents.graph import build_graph"` 无报错；`pytest -q`（既有 127 项）不回退。
- **风险/回退**：若 3.14 无可用 wheel → 不强行降级 Python；改为"单元全跑 + 集成标记未验证"，在报告说明。

## T2 · 能力枚举与信号提取

- **目标**：把中文问句稳定映射到 `{policy_search, spatial_metrics}` 组合。
- **前置**：T1。
- **允许新增**：`app/agents/capabilities.py`、`tests/unit/test_capability_routing.py`。
- **交付**：
  1. `Capability` 枚举；`Signals`（plot_ids、districts、land_use、thresholds、policy_cues、metric_cues）；
  2. `extract_signals(question)`：正则表（PLOT、区县、比较词、百分号、用地别名）；
  3. `decide_capabilities(signals, intent)`：按 spec §3 / plan §4.1 优先级返回 `(capabilities, rationale)`。
- **验收**：`pytest tests/unit/test_capability_routing.py -q`；覆盖 ≥12 个句式（纯政策、纯指标、双能力、问候、越界、歧义）。
- **回滚**：删除两个文件。

## T3 · 规则规划器

- **目标**：离线模式也能产出正确的工具与参数（spec AC-10）。
- **前置**：T2。
- **允许新增**：`app/agents/planner_rules.py`、`tests/unit/test_rule_planner.py`；修改 `app/agents/nodes/planner.py`。
- **交付**：
  1. `build_rule_plan(question, capabilities, signals) -> AgentPlan`；
  2. 阈值 → 契约字段（`lt/lte/gt/gte`，百分数 ÷100）；用地别名 → 代码列表；`both` 顺序 metrics→policy；
  3. 政策问句在多跳时拼接数值语境；
  4. `Planner.create_plan` 在 `OfflineLLMProvider` 时走规则计划；在线路径增加"能力集合校验 + 缺失补步"。
- **验收**：`pytest tests/unit/test_rule_planner.py -q`；断言 AC-2 的 `plot_ids`/`filters` 形状、AC-3 的两步顺序、歧义标注。
- **回滚**：revert T3。

## T4 · 路由节点与图拓扑

- **目标**：把"需要哪些能力"变成图上的显式决策与可观察状态。
- **前置**：T3。
- **允许新增**：`app/agents/nodes/route.py`；修改 `app/agents/state.py`、`app/agents/graph.py`、`app/agents/nodes/router.py`（保留旧节点供回退）。
- **交付**：
  1. `route_capabilities` 节点：规则判定 + 可选意图覆盖；写入 `required_capabilities`；
  2. 状态字段：`required_capabilities / reflection / reflection_rounds / tool_attempts / refusal_reason`；
  3. 图：`route_capabilities → {generate, plan, refuse}`；`execute_tools → reflect`；`reflect → {generate, execute, plan, refuse}`。
- **验收**：`pytest tests/unit/test_graph_topology.py -q`（新建，断言节点集合与条件边存在）；`build_graph(...)` 可编译。
- **回滚**：revert T4（图回到 F1/F2 之前形状）。

## T5 · Reflector

- **目标**：判定三类成因并在有界轮次内决定 retry/replan/refuse。
- **前置**：T4。
- **允许新增**：`app/agents/nodes/reflect.py`、`tests/unit/test_reflector.py`；修改 `app/schemas/agent.py`（`ReflectionStatus/Action/Verdict`）。
- **交付**：
  1. `evaluate(question, required, tool_results, attempt) -> ReflectionVerdict`；
  2. 判定：不可用优先；空→放宽重试→越界/不足；覆盖检查→不支撑；
  3. 终止：轮次 ≤2、调用 ≤6、参数必须变化；
  4. `reflect_node` 写状态与日志。
- **验收**：`pytest tests/unit/test_reflector.py -q`：A/B/C/不可用/终止/参数未变化六组矩阵。
- **回滚**：revert T5。

## T6 · 拒答与核验分层

- **目标**：三种成因对应不同文案与错误码；不与忠实度核验重复拒答。
- **前置**：T5。
- **允许修改**：`app/agents/nodes/generate.py`、`app/agents/nodes/faithfulness.py`、`app/services/chat_service.py`、`tests/unit/test_refusal_mapping.py`（新建）。
- **交付**：
  1. 拒答文案与 `error_code` 映射（A/B/C/不可用）；
  2. B 场景保留已找到的 `citations`；不可用场景标注缺失能力；
  3. `faithfulness_node` 首行守卫：`reflection.status != sufficient` → 直接返回；
  4. SSE 增加 `reflect` 事件。
- **验收**：`pytest tests/unit/test_refusal_mapping.py -q`；断言 A/B/C 三文案不同、错误码正确、"反思拒答时 checker 调用 0 次"。
- **回滚**：revert T6。

## T7 · 端到端集成（离线）

- **目标**：AC-1…AC-10 在真实 MCP 服务 + OfflineLLM 下成立。
- **前置**：T6。
- **允许新增**：`tests/integration/test_orchestration_graph.py`；如需，扩展 `tests/conftest.py`（构建临时语料与 SQLite、生成图）。
- **交付**：
  - 构建临时政策语料 + SQLite（复用脚本），通过 `MCPClient` 注册两个工具；
  - 用 `build_graph` + `OfflineLLMProvider` 跑 10 条 AC；
  - AC-8 注入"永远为空"假工具，断言 ≤2 轮终止；
  - AC-9 断言拒答路径 checker 调用 0 次。
- **验收**：`pytest tests/integration/test_orchestration_graph.py -q -m mcp` 全绿。
- **回滚**：删除测试文件。

## T8 · 文档与台账

- **目标**：M3 进度、错误码表、技术栈状态同步。
- **前置**：T7。
- **允许修改**：`.sdd/roadmap.md`、`.sdd/tech-stack.md`、`specs/F4-orchestration/*`、`specs/shared/error-codes.md`。
- **交付**：F4 状态 → 已实现；roadmap M3 行更新；tech-stack 状态表补"编排闭环"；错误码表与代码一致。
- **验收**：`grep` 校验错误码在三处（枚举、文档、测试）一致。
- **回滚**：revert 文档提交。

## T9 · 回归与交付报告

- **目标**：收口。
- **前置**：T8。
- **交付**：F1/F2 的 127 项 + F4 新增测试全绿；ruff/mypy 干净；四态报告；明确列出未验证项（如在线 LLM 路径、PDF、全量套件）。
- **验收**：报告每条"已验证"附命令与输出；不得以"全量通过"描述子集。

---

## 明确不在本任务集内

| 项 | 归属 |
|:--|:--|
| 前端展示反思轨迹/错误码 | F5 |
| 评测集替换与指标 | F5 |
| 在线 LLM 反思增强 | M4 之后评估 |
| 删除旧电商工具与语料 | F6 |
