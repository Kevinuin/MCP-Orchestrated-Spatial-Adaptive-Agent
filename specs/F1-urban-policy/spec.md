# F1 · 城市政策检索（search_urban_policy）业务规范

> 版本：v1.0（G3 已批准；T0–T8 已实现）· 所属里程碑：M2 · 最后更新：2026-12-08
> 上位文档：[mission.md](../../.sdd/mission.md)（S1/S4）、[spatial-data-contract.md](../shared/spatial-data-contract.md)、[tool-contract.md](../shared/tool-contract.md)、[global-standards.md](../../.sdd/global-standards.md)
> 下游文档：[plan.md](plan.md)、[tasks.md](tasks.md)

---

## 1. 目标与范围

**目标**：在空间治理政策库中，按用户的**话题问句**检索出**可回溯的条文片段**（哪份文件、哪一条、哪一页、何时生效、适用哪个辖区），并明确区分"没检索到"与"检索服务不可用"。

**范围内**：中文政策文本的切分与索引、BM25 + 向量双路召回、RRF 融合、Cross-Encoder 精排、元数据过滤（辖区/文种/生效期）、证据截断与出处标注、降级（无向量模型/无精排模型）与索引版本。
**范围外**：把条文改写成自然语言回答（F4/F5）、多跳拆解与反思（F4）、政策起草与合规判断（mission 非目标 3）、增量索引与删除同步（M5 之后）。

## 2. 用户与场景

| 角色 | 典型问题 | 在意什么 |
|:--|:--|:--|
| 城市研究者 | "绿地率低于 30% 要补建多少？" | 能否定位到"第三条"而不是泛泛而谈 |
| 规划分析人员 | "浦东新区 2026 年之后生效的更新单元规则有什么？" | 辖区与生效期过滤是否准确 |
| 政策评估人员 | "补建面积怎么算，有没有下限？" | 原文是否被改写、数值是否可核 |

### 2.1 场景清单

| ID | 场景 | 优先级 |
|:--|:--|:--:|
| S1 | 单一话题：`绿地率不足的补建义务` → 命中《绿地率控制与补建义务办法》第三条 | P0 |
| S2 | 带过滤：限定 `jurisdiction=浦东新区`、`effective_after=2026-01-01` | P0 |
| S3 | 出处可回溯：每条证据都有 `policy_id + chunk_id + section`（PDF 另含 `page`） | P0 |
| S4 | 话题不在库内（如"充电桩补贴"）：返回空或低置信结果，**不得编造条文** | P0 |
| S5 | 降级：无向量模型时 BM25 单路可用，并如实上报 `degraded` | P0 |
| S6 | 索引稳定：同内容重启 `index_version` 不变；内容变更则变化 | P1 |
| S7 | 多跳：复合问题（"哪些地块要补建 + 依据哪条"）由调用方拆成多次检索 | P1（F4 承担拆解） |

## 3. 业务规则

| ID | 规则 |
|:--|:--|
| BR1 | **只返回原文**：`excerpt` 必须是源文件连续片段，禁止摘要、改写、拼接不同段落。超出 800 字符时截断并置 `truncated=true`。 |
| BR2 | **每条证据可定位**：`policy_id`＝文件主干名；`chunk_id`＝`{policy_id}_{序号}`；同一 `policy_id+chunk_id` 在索引中唯一且可复现。 |
| BR3 | **出处必须带上下文**：Markdown 取最近一级标题为 `section`；PDF 取解析出的段落标题与 `page`；非分页文档 `page=null`，**不得编造页码**。 |
| BR4 | **元数据来自文件头**：`doc_type / jurisdiction / effective_date / policy_version` 取自 front matter；缺失时该项为 `null`，并在索引报告中统计缺失数量。 |
| BR5 | **过滤是硬条件**：`jurisdiction` / `doc_type` / `effective_after` / `effective_before` 命不中即不返回；不得"为了凑数"放宽。 |
| BR6 | **空结果 = 成功**：`ok=true`、`evidences=[]`、`total=0`；"库/索引不可用"才是失败（`POLICY_INDEX_UNAVAILABLE`）。 |
| BR7 | **降级可见**：向量或精排不可用时仍可返回结果，但必须在 `meta.degraded=true` 并让 `score_kind` 如实反映实际口径（`bm25` / `rrf` / `rerank`）。 |
| BR8 | **分数不可跨口径比较**：`min_score` 只在同一 `score_kind` 内有意义；跨口径比较属于调用方错误。 |
| BR9 | **排序确定**：证据按分数降序；同分时按 `policy_id`、`chunk_id` 升序，保证同输入同输出。 |
| BR10 | **索引只读**：服务启动时全量构建；运行期不写库、不删除文件；语料目录缺失 → `POLICY_INDEX_UNAVAILABLE`，不静默返回空。 |
| BR11 | **不做语义改写**：服务端不调用任何大模型，检索结果与模型版本无关（可复现）。 |

## 4. 长文本怎么处理（核心问题之一）

| 文档形态 | 切分规则 | 保留的定位信息 |
|:--|:--|:--|
| Markdown | 按 `#/##/###` 标题切段；每段再按 **500 字符** 滑窗，**重叠 60 字符**（沿用现有实现，保证语义不被切断） | `section`＝标题；`chunk_id`＝序号 |
| PDF | 解析为元素（标题/段落/表格）后按标题分块，同样 500/60 滑窗；表格单独成块 | `page`（解析器提供时）+ `section` |
| 超长单段（无标题） | 强制滑窗，块首尾 60 字符重叠 | `section="body"` |

规则：
1. **切分确定性**：同一文本、同一参数 → 同一组 `chunk_id`；不得依赖文件名绝对路径或时间戳。
2. **不跨文件合并**：一个 chunk 只能来自一个文件。
3. **去重**：完全相同的正文片段（规范化后）只保留首条，并在索引报告里计数。
4. **回答节选上限**：`excerpt ≤ 800` 字符，按 chunk 边界截断，不做"断句美化"。

## 5. 多跳查询怎么应对（与 F4 的分工）

本功能**只做单次检索**，不判断"证据够不够"，也不重写问题。多跳由上层组合：

| 层 | 职责 |
|:--|:--|
| F1（本功能） | 给定一个问句 + 过滤条件，返回最相关的 N 条证据；`total/truncated` 让上层知道"还有没有" |
| F4（M3） | 拆解复合问题（"地块 + 义务"）、改写查询、判断证据是否充分、决定重试/重规划/拒答 |
| F5（M4） | 把证据渲染成答案并挂引用 |

服务端为多跳提供的两个**原语**：①稳定的 `policy_id/chunk_id`（上层可用同一文档再查）；②`total` 与 `truncated`（上层判断是否需要扩大 `top_k`）。
**明确不做**：本功能不内置 Self-RAG 循环、不做查询改写、不调 LLM——这些在旧项目里存在，但属于编排层，迁移到 F4。

## 6. 降级与失败语义

| 情形 | 响应 | 上层行为 |
|:--|:--|:--|
| 语料目录不存在 | `ok=false`、`POLICY_INDEX_UNAVAILABLE` | 报告政策检索不可用 |
| 语料存在但没有向量模型（`sentence-transformers` 缺失） | `ok=true`、`meta.degraded=true`、`score_kind="bm25"` | 可用，但回答需说明"仅关键词检索" |
| 有向量、无精排模型 | `ok=true`、`meta.degraded=true`、`score_kind="rrf"` | 可用，排序稍弱 |
| 有向量 + 精排 | `ok=true`、`meta.degraded=false`、`score_kind="rerank"` | 正常 |
| 话题无命中 | `ok=true`、`evidences=[]`、`total=0` | 由 F4 判"证据不足"并拒答 |
| 证据被截断 | `truncated=true` | 上层可提示"仅展示前 N 条" |

## 7. 契约增量（需 G3 一并批准）

> **裁定记录（2026-12-08，G3）**：Q1–Q4 全部批准。C3 已落地为工具契约 1.2.0（`ToolOutcomeMeta.degraded`），schema 已重导出。

### C3 · `ToolOutcomeMeta.degraded`

| 项 | 内容 |
|:--|:--|
| 变更 | `ToolOutcomeMeta` 新增 `degraded: bool = False`（可选、默认 false）；工具契约 1.1.0 → **1.2.0** |
| 为什么必须 | 没有它，"只用 BM25"与"完整混合检索"在结果里无法区分（BR7）；上层会把降级结果当成正常结论 |
| 兼容性 | 纯新增可选字段，旧消费方忽略即可（minor） |

同时明确：`tool-contract` §9 的 `score_kind` 说明补充"三种口径的实际触发条件"（见本文 §6），不改变枚举。

## 8. 验收标准（Given / When / Then）

**AC-1 单一话题命中**
Given 语料含 3 份示例政策（绿地/更新/口径），When 检索"绿地率不足的补建义务"，Then 前 3 条中至少 1 条来自 `urban_green_space_2026`，且 `section` 含"第三条"，`excerpt` 含"补建面积"。

**AC-2 过滤生效**
Given 同样的问句，When 加 `filters.jurisdiction="浦东新区"`，Then 返回证据的 `jurisdiction` 全部为"浦东新区"（示例库中该辖区无绿地文 → 结果可为空，但**不得**返回杨浦区/上海市条文）。

**AC-3 出处完整**
Given 任意一次调用返回 N 条证据，Then 每条都有非空 `policy_id`、`chunk_id`、`doc_title`、`excerpt`，且 `chunk_id` 能在索引中反查到同一条正文。

**AC-4 无命中不编造**
Given 库中不存在"充电桩补贴"相关条文，When 检索该话题，Then `ok=true`、`evidences=[]`、`total=0`（或全部 `score` 低于阈值且被 `min_score` 过滤），且**不返回**任何无关条文充当答案。

**AC-5 降级可见**
Given 测试环境未安装 `sentence-transformers`，When 调用，Then `meta.degraded=true` 且 `score_kind in {"bm25","rrf"}`；When 注入假向量+假精排，Then `meta.degraded=false` 且 `score_kind="rerank"`。

**AC-6 索引稳定**
Given 同一语料目录，When 连续两次构建索引，Then `index_version` 相同；When 修改任一文件内容，Then `index_version` 变化。

**AC-7 排序确定**
Given 相同查询执行两次，Then 证据顺序完全一致（含同分时的次级排序）。

**AC-8 截断可见**
Given `top_k=2` 但候选 5 条，Then `returned_count=2`、`total=5`、`truncated=true`。

**AC-9 不可用**
Given 语料目录被移走，Then `ok=false`、`error.code=POLICY_INDEX_UNAVAILABLE`、`retryable=true`。

## 9. 非目标

1. 不做答案生成、引用渲染（F4/F5）。
2. 不做查询改写与多跳拆解（F4）。
3. 不做增量索引、删除同步、跨库联邦检索（M5 之后）。
4. 不引入大模型到服务端（BR11）。
5. 不删除旧电商语料（`knowledge/*.md` 39 篇留到 F6/B4）。

## 10. 待 Owner 裁定（G3）

> **裁定结果（2026-12-08）**：Q1 批准（C3 落地）；Q2 批准（独立语料目录，旧语料留 F6）；Q3 批准（服务端不调 LLM）；Q4 批准（缺依赖时降级并标记 `degraded`）。

| ID | 问题 | 建议 |
|:--|:--|:--|
| Q1 | 是否批准 **C3**（`meta.degraded`，工具契约 1.2.0）？ | 批准；否则"降级"无法在契约层表达 |
| Q2 | 政策语料是否放进**独立目录** `knowledge/urban_policy/`，与旧电商语料并存到 F6？ | 是；避免索引污染，也不破坏尚未迁移的旧链路 |
| Q3 | 服务端**不调 LLM**（不做改写/多跳），可接受？ | 是；保证可复现，把智能留给 F4 |
| Q4 | 向量/精排模型缺失时"可用但降级"是否接受，而不是直接报错？ | 接受；演示环境更稳，但必须 `degraded=true` |

## 11. 交付边界

| 能力 | F1 | F4 | F5 |
|:--|:--:|:--:|:--:|
| 切分 / 索引 / 双路召回 / 融合 / 精排 | ✅ | | |
| 证据对象 + 出处 + 索引版本 | ✅ | | |
| 降级可见（degraded / score_kind） | ✅ | | |
| 问题拆解、改写、反思、拒答 | | ✅ | |
| 引用渲染与前端展示 | | | ✅ |
