# F1 · 原子任务（search_urban_policy）

> 版本：v1.0（G3 已批准；T0–T8 已实现）· 最后更新：2026-12-08 · 规范：[spec.md](spec.md) · 方案：[plan.md](plan.md)
> 规则：一次一个任务、一次提交；开工前确认前置；交付必须给"已实现/已验证/未验证"。

## 执行状态（2026-12-08）

| 任务 | 状态 | 证据 |
|:--|:--|:--|
| T0 契约 C3（degraded，1.2.0） | ✅ | 19 份 schema 同步；契约测试 35 项 |
| T1 `mosaa_core` 基础 | ✅ | `test_policy_parsing.py`（8 项） |
| T2 索引与融合 | ✅ | `test_policy_index.py`（6 项）；版本随内容变化 |
| T3 检索编排（降级矩阵） | ✅ | `test_policy_search.py`（11 项，注入假 embedder/reranker） |
| T4 服务端工具 + stdio 集成 | ✅ | `test_policy_tool.py`（AC-1…AC-5、AC-8、AC-9 + health） |
| T5 语料与校验 | ✅ | `knowledge/urban_policy/`（3 份）+ `scripts/check_policy_corpus.py` |
| T6 app 接线验证 | ✅ | 注册表可执行、schema 暴露 filters/top_k/min_score |
| T7 TM-1 关闭与台账 | ✅ | `grep "import app" mcp_servers/` 为空；tech-stack/roadmap/register 已更新 |
| T8 回归与报告 | ✅ | 127 项测试通过；ruff / mypy 干净 |

---

## 0. 任务地图

```
T0 契约 C3（degraded，1.2.0）
      │
T1 mosaa_core 基础（policy/清洗/分词/切分）
      │
T2 索引（bm25/vector/fusion/index + 版本稳定性）
      │
T3 检索编排（过滤 → 双路 → RRF → 精排 → 证据）
      │
T4 服务端工具 + stdio 集成测试
      │
T5 语料目录 knowledge/urban_policy + 语料校验
      │
T6 app 接线验证（容器注册 + 注册表调用）
      │
T7 TM-1 关闭与文档台账
      │
T8 回归与交付报告
```

---

## T0 · 契约增量 C3：`meta.degraded`

- **目标**：让"降级"在契约层可见（spec BR7/C3）。
- **前置**：G3 批准 Q1。
- **允许修改**：`mosaa_contracts/tool.py`、`mosaa_contracts/schema/*`、`specs/shared/tool-contract.md`、`tests/unit/test_contracts_tool.py`。
- **交付**：`ToolOutcomeMeta.degraded: bool = False`；工具契约 1.1.0 → **1.2.0**；schema 重新导出；契约文档补 `score_kind` 触发条件表。
- **验收**：
  - `python -m mosaa_contracts.schema_export --check mosaa_contracts/schema` → in sync；
  - `pytest tests/unit/test_contracts_tool.py -q` → 全绿（新增 degraded 默认值/序列化断言）。
- **完成判定**：旧服务端（不返回 degraded）仍能被客户端接受（默认 false）。
- **回滚**：revert T0。

## T1 · mosaa_core 基础

- **目标**：领域无关的政策文本解析与切分内核。
- **前置**：T0。
- **允许新增**：`mosaa_core/{__init__,policy,textnorm,tokenize,chunking}.py`、`tests/unit/test_policy_parsing.py`。
- **交付**：
  1. front matter 解析（`---` 块，`key: value`，缺省值，未知键保留）；
  2. `PolicyChunk` + `chunk_id="{policy_id}_{idx:02d}"` + `policy_id=文件主干`；
  3. 标题切段 + 500/60 滑窗（不跨段、不跨文件）；
  4. 规范化与去重键；分词优先 jieba，缺失时确定性字符二元组回退并在 health 暴露 `tokenizer`。
- **验收**：`pytest tests/unit/test_policy_parsing.py -q`；断言同一文件两次切分 chunk 集合完全相等。
- **回滚**：删目录与测试。

## T2 · 索引构建

- **目标**：从目录构建 BM25 + 向量 + 元数据，并给出稳定 `index_version`。
- **前置**：T1。
- **允许新增**：`mosaa_core/{bm25,vector,fusion,index}.py`、`tests/unit/test_policy_index.py`。
- **交付**：
  1. `BM25Index`（rank_bm25 + 分词）；`MemoryVectorIndex`（余弦）+ `Embedder` 协议；
  2. RRF（k=60）同分按 `chunk_id` 升序；
  3. `PolicyIndex.build(dir, embedder|None)` → chunks / bm25 / vector / 计数（docs、chunks、去重数、跳过文件、缺失元数据）；
  4. `index_version = "policy-" + sha256(contract + Σ(relpath+sha))[:10]`。
- **验收**：`pytest tests/unit/test_policy_index.py -q`；内容不变 → 版本相同；改一个字符 → 版本变化；重复段落 → 去重计数 +1。
- **回滚**：revert T2。

## T3 · 检索编排

- **目标**：过滤 → 双路召回 → RRF → 精排 → `min_score` → `top_k`，并按实际能力标注 `score_kind/degraded`。
- **前置**：T2。
- **允许新增**：`mosaa_core/{rerank,search}.py`、`tests/unit/test_policy_search.py`。
- **交付**：
  1. `Reranker` 协议 + `CrossEncoderReranker`（懒加载，ImportError → None）；
  2. `PolicySearcher.search()`；过滤在候选生成后、融合前执行；`total` 为过滤后候选数；`truncated = total > returned`；
  3. 降级矩阵（完整 / 无精排 / 无向量）与 `score_kind` 一一对应；
  4. 证据转换：`excerpt` 截断 800 且置 `truncated`。
- **验收**：`pytest tests/unit/test_policy_search.py -q`（注入假 embedder / 假 reranker）；RRF 次序、过滤不泄漏、`min_score` 生效、三种降级组合各一条断言。
- **回滚**：revert T3。

## T4 · 服务端工具 + 集成测试

- **目标**：`search_urban_policy` 可在真实 stdio 会话中调用，并返回 envelope。
- **前置**：T3。
- **允许修改**：`mcp_servers/urban_policy/server.py`；新增 `tests/integration/test_policy_tool.py`。
- **交付**：
  1. 启动时构建索引（`MOSAA_POLICY_DIR` 可覆盖）；
  2. 工具签名 `search_urban_policy(query: PolicySearchQuery)`；成功/失败 envelope；`meta.index_version/degraded`；
  3. health 扩展：`docs/chunks/index_version/tokenizer/embedder/reranker/degraded/missing_metadata`；
  4. 日志只记 `query_hash`。
- **验收**：`pytest tests/integration/test_policy_tool.py -q -m mcp`：AC-1（"第三条"）、AC-2（过滤不泄漏）、AC-3（出处字段）、AC-4（空结果=成功）、AC-8（截断）、AC-9（目录缺失）。
- **回滚**：revert T4（服务回到只有 health）。

## T5 · 演示语料与校验

- **目标**：把 3 份示例政策放入 `knowledge/urban_policy/`，并防止"没有 front matter 的政策"混入。
- **前置**：T4。
- **允许新增**：`knowledge/urban_policy/*.md`（由 `data/fixtures/urban_policy/` 提升）、`scripts/check_policy_corpus.py`、`tests/unit/test_policy_corpus.py`。
- **交付**：语料 3 份（含 `policy_id/doc_type/jurisdiction/effective_date/policy_version` 头）；校验脚本报告缺失元数据/重复 `policy_id`/空文件；**不删除** `knowledge/*.md`（39 篇电商语料留 F6/B4）。
- **验收**：`python scripts/check_policy_corpus.py` → 0 缺失、3 份、退出码 0；`pytest tests/unit/test_policy_corpus.py -q`。
- **回滚**：删除目录与脚本。

## T6 · app 接线验证

- **目标**：证明 Planner/Executor 视角下 `search_urban_policy` 已是普通工具。
- **前置**：T5。
- **允许修改**：`tests/integration/test_mcp_tool_registry.py`（追加用例）；如需，`app/mcp/tools.py`（已注册，预期不改）。
- **交付**：真实 stdio + 注册表：`registry.get("search_urban_policy").run({"query": "补建义务", "top_k": 3})` 返回 `ToolResult(success=True)`，且 `openai_schema()` 暴露 `filters/top_k/min_score`。
- **验收**：`pytest tests/integration/test_mcp_tool_registry.py -q -m mcp`。
- **回滚**：revert 测试用例。

## T7 · TM-1 关闭与台账

- **目标**：把"服务端只依赖 mosaa_core"变成可核查的事实。
- **前置**：T6。
- **允许修改**：`.sdd/tech-stack.md`（TM-1 行、状态表）、`.sdd/roadmap.md`（M2 进度、变更记录）、`.sdd/migration-register.md`（B4 说明：语料目录分离，删除仍留 F6）。
- **交付**：TM-1 标为已关闭并写明"抽出内核、旧路径冻结、F6 删除"；roadmap 记录 F1 完成；登记表补充"新增语料目录，不代表 B4 已执行"。
- **验收**：`grep -rn "import app" mcp_servers/` → 空；`grep -rn "TM-1" .sdd/` → 只有"已关闭"记录。
- **回滚**：revert 文档提交。

## T8 · 回归与交付报告

- **目标**：收口，给出可核对的结果。
- **前置**：T7。
- **交付**：可运行测试集全绿（F1 新增 + F2 既有）；ruff/mypy 对新增代码干净；四态报告（已实现/已验证/未验证/不适用）；风险清单（模型缺失、PDF 解析依赖、旧语料未删、双份代码冻结规则）。
- **验收**：报告中每条"已验证"附命令与输出摘要；不得用"全量通过"描述只跑了子集。
- **回滚**：不适用。

---

## 明确不在本任务集内

| 项 | 归属 |
|:--|:--|
| 查询改写、问题拆解、反思、拒答 | F4 |
| 答案生成与引用渲染 | F4/F5 |
| 删除 39 篇电商语料 | F6（B4） |
| 增量索引、删除同步、Qdrant 生产化 | M5 之后 |
| 前端政策检索界面 | F5 |
