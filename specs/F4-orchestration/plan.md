# F4 · 技术方案（Router + Plan-Execute-Reflect）

> 版本：v0.1（G3 待批）· 规范：[spec.md](spec.md) · 任务：[tasks.md](tasks.md)
> 上位文档：[tech-stack.md](../../.sdd/tech-stack.md)、[global-standards.md](../../.sdd/global-standards.md)、[tool-contract.md](../shared/tool-contract.md)

---

## 1. 技术目标与约束

1. **离线可复现**：无 LLM key 时，路由/规划/反思全部走规则，结果确定；LLM 只参与生成。
2. **有界循环**：反思轮次 ≤2、工具调用 ≤6、每轮必须改变参数或计划，否则立即终止。
3. **不重复拒答**：反思判不足 → 跳过答案级核验；反思判足够 → 核验照旧。
4. **只消费现有契约**：不改 F1/F2 的输入输出形状；新增错误码属于编排层语义。
5. **可观测**：每次路由/计划/反思都写结构化日志与 SSE 节点事件。

## 2. 编排拓扑（改造后）

```
START → apply_guardrail ─┬─► refuse_answer
                         └─► classify_intent → route_capabilities
                                                  │
        ┌───────────────┬────────────────────────┼─────────────────────┐
        ▼               ▼                        ▼                     ▼
   generate_answer  plan_tasks ──► execute_tools ──► reflect ──► generate_answer
        ▲               ▲                        │        │
        │               │                        │        └─► refuse_answer
        │               └──── replan ◄───────────┤
        │                                        └──── retry ◄── execute_tools
        └──────────── check_faithfulness ◄── （仅在 sufficient 时执行）
```

新增节点：`route_capabilities`（替换原 `route_complexity` 的语义）、`reflect`。
条件边：`reflect → {generate_answer, retry_execute, replan, refuse_answer}`；`refuse_answer → compact_memory`。
`check_faithfulness` 入口增加守卫：`state["reflection"]["status"] != "sufficient"` 时**不执行**。

## 3. 文件清单

| 文件 | 类型 | 说明 |
|:--|:--|:--|
| `app/agents/capabilities.py` | 新增 | 能力枚举、信号提取、阈值/用地/地块解析（纯函数） |
| `app/agents/nodes/route.py` | 新增 | `route_capabilities` 节点（规则 + 可选 LLM 覆盖） |
| `app/agents/planner_rules.py` | 新增 | 离线规划器：能力集合 + 实体 → `PlanStep[]` |
| `app/agents/nodes/reflect.py` | 新增 | Reflector 节点：三成因判定、动作、终止条件 |
| `app/schemas/agent.py` | 修改 | `Capability`、`ReflectionVerdict`、`ReflectionAction` |
| `app/agents/state.py` | 修改 | `required_capabilities`、`reflection`、`reflection_rounds`、`tool_attempts`、`refusal_reason` |
| `app/agents/graph.py` | 修改 | 新节点/条件边/守卫 |
| `app/agents/nodes/planner.py` | 修改 | 离线走 `planner_rules`；在线计划按能力集合校验，违规回落规则计划 |
| `app/agents/nodes/generate.py` | 修改 | 拒答文案按 `refusal_reason` 区分；部分答案标注缺失能力 |
| `app/core/error_codes.py` | 修改 | 新增 `EVIDENCE_INSUFFICIENT`、`EVIDENCE_UNSUPPORTED` |
| `app/services/chat_service.py` | 修改 | SSE 增加 `reflect` 事件；响应带 `error_code`/`refusal_reason` |
| `specs/shared/error-codes.md` | 新增 | 错误码总表（G2 欠账补齐） |
| `tests/unit/test_capability_routing.py` | 新增 | 信号提取与能力判定 |
| `tests/unit/test_rule_planner.py` | 新增 | 参数生成（阈值/用地/地块/组合） |
| `tests/unit/test_reflector.py` | 新增 | 三成因判定、动作、终止 |
| `tests/integration/test_orchestration_graph.py` | 新增 | 真 MCP 服务 + OfflineLLM 的端到端 |

## 4. 核心问题一：离线模式如何选工具

### 4.1 信号提取（`app/agents/capabilities.py`）

```python
PLOT_ID = r"\bPLOT-\d{4}\b"
DISTRICT = r"[\u4e00-\u9fff]{2,4}(?:新区|区|县)"          # 杨浦区、浦东新区
NUM = r"\d+(?:\.\d+)?"
POLICY_CUES = {"政策", "规定", "条文", "第", "条", "办法", "细则", "依据", "义务",
               "要求", "允许", "禁止", "应当", "不得", "适用范围", "时限"}
METRIC_WORDS = {"面积", "绿地率", "容积率", "far", "地块", "地块清单"}
COMPARATORS = [("不低于", "gte"), ("不小于", "gte"), ("高于", "gt"), ("大于", "gt"),
               ("超过", "gt"), (">", "gt"), ("不超过", "lte"), ("不高于", "lte"),
               ("低于", "lt"), ("小于", "lt"), ("不足", "lt"), ("<", "lt"),
               ("至少", "gte"), ("最多", "lte")]
LAND_USE_ALIASES = {"居住": ["R1", "R2"], "住宅": ["R1", "R2"], "商业": ["B1"],
                    "工业": ["M0"], "公共绿地": ["G1"], "绿地": ["G1"], "公共设施": ["C2"]}
```

判定规则（**优先级从高到低**）：

| 优先级 | 条件 | 能力集合 | 说明 |
|--:|:--|:--|:--|
| 1 | 护栏已拦截 / 明确的越界话题 | ∅ | 走现有 refuse |
| 2 | 只有问候/闲聊词且无实体 | ∅（direct） | 不检索 |
| 3 | 出现 `PLOT-####` 或"面积/绿地率/容积率 + 数字/比较词" | `spatial_metrics` | 纯数值问题 |
| 4 | 出现政策线索词且无数值条件 | `policy_search` | 纯条文问题 |
| 5 | 同时出现数值条件 + 政策线索（"义务/要承担/依据/怎么规定"） | `both`（顺序：metrics → policy） | 多跳 |
| 6 | 有政策线索 + 数值但没有"义务类"词（如"绿地率低于30%有什么规定"） | `policy_search` | 条文优先，数值只作问句成分 |
| 7 | 兜底（有实体但无明确线索） | `policy_search` | 召回优先，低置信标记 |

> 规则的可测试性：每个判定都返回 `(capabilities, signals, rationale)`，单测直接断言 rationale，不需要模型。

### 4.2 参数生成（`app/agents/planner_rules.py`）

| 目标工具 | 参数来源 |
|:--|:--|
| `query_spatial_metrics` | `plot_ids` = 提取到的 PLOT；`filters.district_in` = 区县名；`filters.land_use_in` = 别名映射；`filters.green_ratio` / `far` = 比较词 + 数字（百分数 ÷100）；`limit` = 5 |
| `search_urban_policy` | `query` = 原问句（多跳时追加数值语境，如"绿地率低于30% 补建义务"）；`top_k` = 5；`filters.jurisdiction` = 若问题只涉及一个区则传入 |

**阈值解析规则**（必须与契约开闭语义一致）：

| 输入片段 | 解析结果 |
|:--|:--|
| 绿地率低于 30% | `green_ratio={"lt": 0.30}` |
| 绿地率不超过 30% | `green_ratio={"lte": 0.30}` |
| 容积率大于 2.0 / 超过 2 | `far={"gt": 2.0}` |
| 面积不小于 5000 | `area_m2={"gte": 5000}` |

- 百分号：仅对 `green_ratio` 生效；`0.30` 与 `30%` 归一化为 `0.30`。
- 无法解析出的数字（如"第 3 条"）**不得**当作阈值。
- 同一字段出现两个比较词 → 取第一个并在计划 `rationale` 标注歧义（不静默叠加）。

### 4.3 在线路径（有 LLM 时）

沿用现有 `Planner.create_plan`，但增加两道校验：
1. 提示词新增"本轮允许使用的能力集合"；
2. 计划产出后核对：计划里出现的工具必须属于允许集合；缺失的能力若属 `both`，自动补一步规则计划（避免 LLM 漏步骤）。

## 5. 核心问题二：Reflector 与三类成因

### 5.1 输入/输出模型（`app/schemas/agent.py`）

```python
class ReflectionStatus(str, Enum):
    SUFFICIENT = "sufficient"
    EMPTY = "empty"              # A
    UNSUPPORTED = "unsupported"  # B
    OUT_OF_SCOPE = "out_of_scope"# C
    TOOL_UNAVAILABLE = "tool_unavailable"

class ReflectionAction(str, Enum):
    CONTINUE = "continue"; RETRY = "retry"; REPLAN = "replan"; REFUSE = "refuse"

class ReflectionVerdict(BaseModel):
    status: ReflectionStatus
    action: ReflectionAction
    reasons: list[str]
    missing_aspects: list[str] = []
    attempt: int = 0
```

### 5.2 判定算法

```
for capability in required:
    result = tool_results[capability]
    if not result.success:
        if result.error in RETRYABLE and attempt == 0: return RETRY(capability)
        return TOOL_UNAVAILABLE(result.error)
    if result.empty:
        mark empty[capability] = best_evidence_score
    elif not coverage_ok(question, capability, result):
        mark unsupported[capability] = missing_aspects

if only metrics missing and policy present and attempt < 2 and "policy needed by question":
    return REPLAN(add policy)...
```

**C（越界）的判定**（关键：不能把"过滤太窄"误判成"库里没有"）：
- 第 1 轮为空 → 一律先 `RETRY`（放宽：去 `doc_type`/`min_score`、`top_k` 翻倍、去掉最窄过滤）。
- 第 2 轮仍为空：
  - 若**放宽后仍无任何候选**（`total == 0` 且最高分 < `OUT_OF_SCOPE_SCORE_FLOOR=1.0`）→ `OUT_OF_SCOPE`
  - 否则 → `EMPTY`
- 指标为空且原本有区县/阈值过滤 → 同样先放宽一次；仍空且放宽后仍 0 → `EMPTY`（"该条件下没有地块"），**不**判为越界（数据集覆盖全市，不存在"库外主题"）。

**B（不支撑）的覆盖检查**（规则化）：

| 被问方面 | 证据必须包含（任一） | 缺失时 |
|:--|:--|:--|
| 数量/比例（多少、比例、额度、百分之） | 数字 + `%`/`比例`/`额度` 等 | `missing_aspects=["比例"]` |
| 义务/是否允许（要承担、能不能、允许、禁止） | `应当/须/应/不得/禁止/可以` | `missing_aspects=["义务条款"]` |
| 时限（多久、几日、期限） | `日/工作日/个月/年` 等时间量词 | `missing_aspects=["时限"]` |
| 适用对象（哪些地块、居住在…） | 用地代码或"居住/商业"等 | `missing_aspects=["适用范围"]` |

覆盖检查在**拼接后的证据文本**上做；只要有一条证据满足即视为覆盖。该规则故意保守：宁可判"不支撑"并给出已找到的条文，也不让生成环节自由发挥。

### 5.3 动作与终止

| 判定 | 动作 | 具体动作内容 |
|:--|:--|:--|
| `SUFFICIENT` | `CONTINUE` | 进入生成 |
| `EMPTY` 且 `attempt==0` | `RETRY` | 放宽参数（记录 `retry_params`） |
| `EMPTY` 且 `attempt>=1` | `REFUSE` | `EVIDENCE_INSUFFICIENT` |
| `UNSUPPORTED` 且 `attempt==0` | `RETRY` | 用 `missing_aspects` 强化问句（如追加"比例/额度"） |
| `UNSUPPORTED` 且 `attempt>=1` | `REFUSE` | `EVIDENCE_UNSUPPORTED`（附已有引用） |
| 缺少能力（both 只跑了一个） | `REPLAN` | 追加缺失步骤（计入 attempt） |
| `TOOL_UNAVAILABLE` | `REFUSE` | 透传工具错误码（可重试错误先重试一次） |

**终止条件**（节点内强制）：`reflection_rounds < MAX_REFLECTION_ROUNDS(2)`、`tool_calls < max_tool_calls(6)`、且本轮参数/计划与上轮不同；任一不满足 → `REFUSE`（若证据不足）或 `CONTINUE`（若已足够）。

### 5.4 与忠实度核验的分工

- `reflect` 输出 `SUFFICIENT` → 图进入 `generate_answer` → `check_faithfulness`（原逻辑）。
- `reflect` 输出任何拒答 → 直接 `refuse_answer`，并置 `state["reflection"]["status"]`；`faithfulness_node` 首行检查该状态，非 sufficient 直接返回 `{}`（不调用 checker）。
- 单测断言：拒答路径上 checker 调用次数为 0；正常路径上恰好 1 次。

## 6. 错误码

新增两个编排层错误码（`app/core/error_codes.py`），并补齐 `specs/shared/error-codes.md`：

| 错误码 | HTTP | 用户文案（中文） | 触发 |
|:--|:--:|:--|:--|
| `EVIDENCE_INSUFFICIENT` | 200（`refused=true`） | 按现有资料没有找到足够信息（已尝试放宽条件） | A |
| `EVIDENCE_UNSUPPORTED` | 200（`refused=true`） | 找到相关资料，但不足以支持对该问题的结论 | B |
| `QUERY_OUT_OF_SCOPE`（沿用） | 400 | 超出当前政策库覆盖范围 | C |
| 工具错误码（沿用） | 503/502 | 明确说明哪个能力不可用 | 能力故障 |

响应仍走现有 `ChatResponse`：`refused=true`、`error_code`、`citations`（B 场景保留已找到的引用）。

## 7. 状态与可观测

`AgentState` 新增：`required_capabilities`、`reflection`、`reflection_rounds`、`tool_attempts`（按能力计数）、`refusal_reason`、`retry_history`。
日志：`route_decided`、`plan_built`、`reflection_verdict`（status/action/reasons/round）、`refusal`（error_code）。
SSE：新增 `{"event": "reflect", "status": ..., "action": ...}`，前端 F5 再消费。

## 8. 测试策略

| 层 | 内容 | 依赖 |
|:--|:--|:--|
| 单元 | 信号提取（10+ 句式）、阈值解析（含百分号/中文比较词）、用地别名、能力判定表全部分支 | 无 |
| 单元 | 规则规划器：参数形状、both 顺序、歧义标注 | 无 |
| 单元 | Reflector：三成因 × 两轮动作矩阵、终止条件、不可用透传 | 无（构造工具结果） |
| 集成 | 真 MCP 服务（政策语料 + 临时 SQLite）+ OfflineLLM：AC-1/2/3/4/5/6/7/8/9/10 | `langgraph`、`sqlalchemy`、`aiosqlite`（需安装） |
| 回归 | F1/F2 既有 127 项不得回退 | 环境 |

**环境说明**：当前 venv 缺 `langgraph`、`sqlalchemy`、`aiosqlite`。F4 T1 需先安装（纯 Python / 有 3.14 wheel），否则图与执行节点无法导入。若安装失败，退化方案：单测全跑 + 集成测试标注 `[未验证]`，并在报告中如实说明。

## 9. 风险

| 风险 | 缓解 |
|:--|:--|
| 反思循环死锁/无限重试 | 最大轮次 + 参数必须变化 + 单测注入"永远为空"的假工具 |
| 规则规划器覆盖不到真实问法 | 判定表 + rationale 可测；兜底走政策检索；在线 LLM 路径补位 |
| 覆盖检查误判（B 过于保守） | 只做"明显缺失"判定；允许拒答时保留已找到引用；不阻断 sufficient |
| 与旧 faithfulness 重复拒答 | 状态守卫 + 调用次数断言 |
| 反思引入延迟 | 每次重试只放宽参数，不再加载模型；上限 2 轮 |
| 代码仍依赖电商工具（registry 里 15 个） | 规划器只允许白名单能力对应的两个工具；其余工具在 F6 删除 |

## 10. 未决问题

| # | 问题 | 建议 |
|:--|:--|:--|
| P1 | 是否把反思轨迹写进 `ChatResponse` 供前端展示？ | 本期只写 SSE `reflect` 事件；响应字段留给 F5 |
| P2 | 越界判定是否需要维护"已知越界主题词表"？ | 本期不用词表，靠"放宽后无候选 + 分数地板"；词表容易误伤 |
| P3 | 多跳时政策问句如何拼装数值语境？ | 采用"原问句 + 空格 + 关键数值短语"；不做模板改写 |
