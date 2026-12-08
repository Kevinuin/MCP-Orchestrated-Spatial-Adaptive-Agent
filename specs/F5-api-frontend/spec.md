# F5 · 对外契约与前端展示（API/SSE + Web 工作台 + 评测替换）

> 版本：v1.0（G3 已批准；T0–T9 已实现）· 所属里程碑：M4 · 最后更新：2026-12-08
> 上位文档：[mission.md](../../.sdd/mission.md)（S1–S6）、[tool-contract.md](../shared/tool-contract.md)、[error-codes.md](../shared/error-codes.md)、[global-standards.md](../../.sdd/global-standards.md)
> 下游文档：[plan.md](plan.md)、[tasks.md](tasks.md)

---

## 1. 目标与范围

**目标**：把 M3 已经算出来的东西（证据、地块、反思、工具轨迹、降级）**完整、诚实地送达用户**；同时把评测从电商语料换成空间语料，让"系统好不好"第一次有可复现的数字。

**范围内**：`ChatResponse` 字段扩展、SSE 新事件、响应装配、React 展示（证据/数据/轨迹/拒答/降级）、示例问题、评测数据集与 runner/metrics 替换、口径文档。
**范围外**：新的检索/规划能力（F1–F4 已完成）、删除旧电商语料与工具（F6）、登录鉴权（mission 非目标 4）、地图/GIS（mission 非目标 1）。

## 2. 用户故事

| 角色 | 想要的体验 | 验收点 |
|:--|:--|:--|
| 演示者 | 一眼看出"它调了什么工具、引了哪条法条" | 消息下方有工具轨迹与证据卡片 |
| 研究者 | 数值可核对、可复制 | 地块表含 `plot_id`、字段、`dataset_version` |
| 面试官 | 答不出来时明确说明原因 | 拒答横幅显示三类成因之一 + 错误码 |
| 运维 | 降级时看得见 | 界面标出"仅关键词检索"等降级提示 |

## 3. 业务规则

| ID | 规则 |
|:--|:--|
| BR1 | **回答与证据分离**：`answer` 只放自然语言，结构化证据放在 `evidences` / `spatial`，前端不得把证据拼进正文。 |
| BR2 | **每条证据可追溯**：展示 `doc_title` + `section`（有则显示）+ `excerpt` + 分数口径（`score_kind`）；PDF 才显示页码，缺失不补造。 |
| BR3 | **数值必带版本**：地块表必须显示 `dataset_version` 与 `as_of`；`truncated=true` 时提示"仅展示前 N 条，共 M 条"。 |
| BR4 | **拒答要说原因**：`refused=true` 时展示 `error_code` 与中文原因（A/B/C/不可用四类），不显示"暂无结果"这种含糊文案。 |
| BR5 | **降级要显式**：任一工具 `degraded=true` 时，界面显示"降级：仅关键词检索/无精排"等说明；不得隐藏。 |
| BR6 | **轨迹可解释**：展示本轮需要的 `capabilities`、实际调用的工具及结果摘要、反思状态与动作（retry/replan/refuse）。 |
| BR7 | **向后兼容**：新增字段全部可选/有默认值；旧前端不传新字段也能工作；已有字段不重命名、不改类型。 |
| BR8 | **评测可复现**：数据集、runner 命令、口径写死在仓库里；报告数字必须来自实际运行，并注明环境（离线/无模型/有模型）。 |
| BR9 | **旧评测下线**：电商评测集（intent_100 / rag_eval / e2e_eval）在本功能内替换，旧文件删除并登记，避免"两套口径并存"。 |

## 4. 场景

| ID | 场景 | 期望 |
|:--|:--|:--|
| S1 | 问"绿地率不足的补建义务是什么" | 回答 + 1–3 条证据卡片（含"第三条"），工具轨迹显示 `search_urban_policy` |
| S2 | 问"PLOT-0007 的绿地率是多少" | 回答 + 地块表（PLOT-0007、0.56、0.05、版本 2026.01） |
| S3 | 问"哪些地块绿地率低于 30%，要承担什么补建义务" | 地块表 + 证据卡片 + 轨迹显示两个工具 |
| S4 | 问"补建比例是多少" | 拒答横幅：`EVIDENCE_UNSUPPORTED` + "找到相关资料，但不足以支持…"，可展开已找到证据 |
| S5 | 问"充电桩补贴怎么申请" | 拒答横幅：`QUERY_OUT_OF_SCOPE` |
| S6 | 政策服务不可用 | 拒答横幅：`POLICY_INDEX_UNAVAILABLE`，若已查到地块则列出并标注"缺少政策条文" |
| S7 | 检索降级（无向量模型） | 证据卡片旁显示"降级：仅关键词检索" |
| S8 | 流式对话 | 先出现"路由/工具/反思"进度，再出现最终答案；结束后结构化区域完整 |

## 5. API 契约（增量）

### 5.1 `ChatResponse` 新增字段（全部可选）

| 字段 | 类型 | 说明 |
|:--|:--|:--|
| `capabilities` | `string[]` | 本轮需要的能力：`policy_search` / `spatial_metrics` |
| `capability_rationale` | `string` | 路由理由（可测试的枚举字符串） |
| `evidences` | `EvidenceOut[]` | 政策证据（≤5 条） |
| `spatial` | `SpatialResultOut \| null` | 地块结果（行数上限 20，超出由 `truncated` 标记） |
| `reflection` | `ReflectionOut \| null` | 反思状态/动作/原因/缺失方面 |
| `tools` | `ToolTraceOut[]` | 实际调用过的工具及结果摘要 |
| `degraded` | `bool` | 任一工具降级 |
| `index_version` | `string \| null` | 政策索引版本（回答可复核） |

`EvidenceOut`：`policy_id, doc_title, section, page, excerpt, effective_date, jurisdiction, score, score_kind`
`SpatialResultOut`：`rows[{plot_id,district,area_m2,green_ratio,far,land_use,as_of,dataset_version}], matched_count, returned_count, truncated, dataset_version, as_of`
`ReflectionOut`：`status, action, reasons, missing_aspects, attempt`
`ToolTraceOut`：`name, success, error, summary, degraded`

### 5.2 SSE 事件（增量）

| 事件 | 载荷 | 何时 |
|:--|:--|:--|
| `node` | `{node, intent?, strategy?, reflection?}` | 每个节点完成（已有，补 `reflection`） |
| `tool` | `{name, success, summary, degraded}` | 每个工具执行完 |
| `answer` | 完整 `ChatResponse` | 最终答案 |
| 其余（`started`/`token`/`done`） | 不变 | — |

## 6. 前端展示规则

| 区域 | 内容 | 规则 |
|:--|:--|:--|
| 消息主体 | 自然语言回答 | 不掺证据文本 |
| 轨迹条 | 能力 → 工具（成功/失败）→ 反思（状态/动作） | 失败工具红色；反思拒答显示"已停止" |
| 证据卡片 | 文档标题、章节、摘录、分数口径 | 默认折叠，点击展开；无章节不显示空行 |
| 地块表 | plot_id/区县/面积/绿地率/容积率 | 显示数据版本与截面；`truncated` 提示总数 |
| 拒答横幅 | 原因文案 + `error_code` | 不可用与"没有资料"必须区分 |
| 降级徽标 | "仅关键词检索 / 无精排" | 来自 `degraded` + `score_kind` |

## 7. 评测替换

| 项 | 旧（电商） | 新（空间） | 指标 |
|:--|:--|:--|:--|
| 路由 | `intent_100.jsonl` | `routing_60.jsonl`：问题 → 期望能力集合 | 能力完全匹配率 |
| 政策检索 | `rag_eval.jsonl` | `retrieval_40.jsonl`：问题 → 期望 `policy_id`（+章节包含） | P@1、R@3、章节命中率 |
| 指标查询 | 无 | `spatial_30.jsonl`：结构化查询 → 期望 `plot_id` 集合/`matched_count` | 精确集合匹配率、计数准确率 |
| 端到端 | `e2e_eval.jsonl` | `e2e_15.jsonl`：问题 → 期望拒答码/必须出现的工具/必须包含文本/证据条数下限 | 通过率、拒答分类正确率 |

## 8. 验收标准（Given / When / Then）

**AC-1 证据可见**：Given 政策类问题，When 响应返回，Then `evidences` 非空且每条含 `doc_title/section/excerpt/score_kind`，前端渲染出对应卡片。
**AC-2 地块可见**：Given 指标类问题，When 响应返回，Then `spatial.rows` 含 `plot_id/green_ratio/far`，并带 `dataset_version`。
**AC-3 双能力**：Given 复合问题，Then `tools` 含两个工具名，`evidences` 与 `spatial` 同时非空。
**AC-4 拒答分类**：Given A/B/C 三类问题，Then `refused=true` 且 `error_code` 分别为 `EVIDENCE_INSUFFICIENT` / `EVIDENCE_UNSUPPORTED` / `QUERY_OUT_OF_SCOPE`，前端横幅文案不同。
**AC-5 降级可见**：Given 无向量模型环境，Then `degraded=true`，`score_kind="bm25"`，前端显示降级徽标。
**AC-6 截断可见**：Given `matched_count>20`，Then `spatial.rows` 20 行、`truncated=true`、前端提示总数。
**AC-7 向后兼容**：Given 只读旧字段的客户端，When 新响应返回，Then 旧字段类型不变、缺省新字段不导致报错。
**AC-8 流式**：Given `/chat/stream`，Then 事件顺序包含 `started → node* → tool* → answer → done`，`answer` 载荷含结构化字段。
**AC-9 评测可跑**：Given `python -m eval.runner --task all`，Then 四个任务都有输出，报告写入 `eval/reports/`（gitignored），`eval/MEASURED.md` 数字与本次运行一致。
**AC-10 无回归**：Given 既有 186 项测试，Then 全绿（新增测试另计）。

## 9. 非目标

1. 不做地图、GIS、空间可视化。
2. 不做登录/多租户。
3. 不做 PDF 在线阅读器（证据只显示摘录与出处）。
4. 不重写前端框架；沿用现有 React + TS + Vite 工作台。

## 10. 待 Owner 裁定（G3）

> **裁定结果（2026-12-08）**：Q1 批准（纯增量可选字段，不升 `/v2`）；Q2 批准（`spatial.rows` 上限 20）；Q3 批准（60/40/30/15）；Q4 批准（F5 内删除旧电商评测集）。

| ID | 问题 | 建议 |
|:--|:--|:--|
| Q1 | API 扩展采用**纯增量可选字段**（不升版本）还是新 `/v2`？ | 增量；旧客户端不受影响 |
| Q2 | `spatial.rows` 响应内上限 20（工具本身可到 50）？ | 20；界面表格再长没人看，超出由 `truncated` 说明 |
| Q3 | 评测集规模（60/40/30/15）是否够用？ | 够演示与回归；不追求统计显著性，口径写清 |
| Q4 | 旧电商评测集在本功能内删除（B4 的评测部分提前）？ | 是；否则两套口径并存会误导 |

## 11. 交付边界

| 能力 | F5 | F6 |
|:--|:--:|:--:|
| API/SSE 结构化字段 | ✅ | |
| 前端证据/地块/轨迹/拒答/降级 | ✅ | |
| 评测集与 runner 替换、MEASURED | ✅ | |
| 删除旧电商知识库与工具 | | ✅ |
