# F1 · 技术方案（search_urban_policy）

> 版本：v0.1（G3 待批）· 规范：[spec.md](spec.md) · 任务：[tasks.md](tasks.md)
> 上位文档：[tech-stack.md](../../.sdd/tech-stack.md)、[tool-contract.md](../shared/tool-contract.md)、[global-standards.md](../../.sdd/global-standards.md)

---

## 1. 技术目标与硬约束

1. **服务端不调大模型**（spec BR11）：只做切分、召回、融合、精排，结果与 LLM 无关，可复现。
2. **单次检索、无反思**：多跳交给 F4；服务端只提供稳定证据与 `total/truncated`。
3. **可降级**：缺向量模型 → BM25；缺精排 → RRF 分数；两种降级都通过 `meta.degraded` 暴露。
4. **确定性**：同语料 + 同参数 → 同 chunk id、同顺序、同 `index_version`。
5. **解耦**：`mcp_servers/*` 只依赖 `mosaa_core` 与 `mosaa_contracts`，**不 import `app`**（TM-1 关闭）。

## 2. 架构位置

```
mcp_servers/urban_policy/server.py      ← FastMCP，工具 + envelope
        │
        ▼
mosaa_core/                             ← 新增：领域无关检索内核（纯 Python）
  policy.py     PolicyChunk / front matter / 稳定 id
  chunking.py   标题切段 + 500/60 滑窗
  textnorm.py   清洗、去重、规范化
  tokenize.py   jieba（缺失时确定性回退）
  bm25.py       词法召回（rank_bm25）
  vector.py     向量召回（内存 + 余弦）
  fusion.py     RRF（k=60）
  rerank.py     精排协议 + Cross-Encoder 适配（懒加载）
  index.py      构建索引 + index_version
  search.py     过滤 → 双路 → 融合 → 精排 → 证据
        ▲
        │ 只用 contracts / 标准库
mcp_servers/urban_policy/*        app/（不依赖 mosaa_core 之外的东西）
```

TM-1 的关闭方式（决策）：**为新服务抽出 `mosaa_core`，`app/retrieval/*` 保持只读冻结**，不再演进，F6 的 B4 批次随电商语料一起删除。这样既不冒险重写仍在运行的旧检索链路（其测试在当前环境跑不了），也达成"server 不依赖 app"的解耦目标。代价是短期存在两份相似代码，用"冻结规则 + F6 删除"约束，而不是放任漂移。

## 3. 文件清单

| 文件 | 类型 | 说明 |
|:--|:--|:--|
| `mosaa_core/policy.py` | 新增 | `PolicyMeta`、`PolicyChunk`、front matter 解析、`chunk_id` 生成 |
| `mosaa_core/chunking.py` | 新增 | Markdown 标题切段 + 滑窗（500/60），PDF 元素适配 |
| `mosaa_core/textnorm.py` | 新增 | 空白/全角规范化、去重键 |
| `mosaa_core/tokenize.py` | 新增 | jieba 分词；`ImportError` → 字符二元组回退（确定性） |
| `mosaa_core/bm25.py` | 新增 | `BM25Index`（build/search），返回 `(chunk, score)` |
| `mosaa_core/vector.py` | 新增 | `MemoryVectorIndex`（余弦）+ `Embedder` 协议 |
| `mosaa_core/fusion.py` | 新增 | RRF，`k=60`，同分按 `chunk_id` 稳定排序 |
| `mosaa_core/rerank.py` | 新增 | `Reranker` 协议 + `CrossEncoderReranker`（懒加载 `sentence_transformers`） |
| `mosaa_core/index.py` | 新增 | `PolicyIndex.build()`：读目录 → 切分 → 去重 → BM25/向量 → `index_version` |
| `mosaa_core/search.py` | 新增 | `PolicySearcher.search()`：过滤、双路、融合、精排、`min_score`、`top_k` |
| `mcp_servers/urban_policy/server.py` | 改写 | 注册 `search_urban_policy`；启动建索引；health 上报能力与降级 |
| `mosaa_contracts/tool.py` | 改 | C3：`ToolOutcomeMeta.degraded`；契约 1.2.0 |
| `app/mcp/tools.py` | 无需改 | `INPUT_MODELS` 已含 `search_urban_policy` |
| `tests/unit/test_policy_*.py` | 新增 | 解析/切分/索引/RRF/过滤/降级 |
| `tests/integration/test_policy_tool.py` | 新增 | 真实 stdio 检索、过滤、截断、不可用 |

## 4. 契约 → 数据模型

```python
@dataclass(frozen=True)
class PolicyChunk:
    policy_id: str          # 文件主干名，如 urban_green_space_2026
    chunk_id: str           # "{policy_id}_{序号:02d}"
    doc_title: str          # 一级标题或文件名
    section: str | None     # 最近标题；无则 "body"
    page: int | None        # PDF 页；Markdown 为 None
    content: str            # 原文片段（≤500）
    policy_version: str     # front matter，缺省 "v1"
    effective_date: date | None
    jurisdiction: str | None
    doc_type: str           # plan/regulation/guideline/other
    source_relpath: str     # 相对语料根，仅审计用，不对外
```

与 `PolicyEvidence`（tool-contract §8.2）的映射：`policy_id/chunk_id/doc_title/section/page/excerpt(=content 截断 800)/effective_date/jurisdiction/score/score_kind`；`source_relpath` 不进证据。

## 5. 切分与索引

| 步骤 | 规则 |
|:--|:--|
| 解析 front matter | 文件以 `---` 开头时读取到下一个 `---`；只支持 `key: value` 单行，未知键保留在 `extra`，缺 `doc_type` 记为 `other` |
| 切段 | `#{1,3}` 标题切段；`section` = 最近标题文本；首个标题前内容记 `body` |
| 滑窗 | 500 字符、60 重叠；仅在段内滑，不跨段、不跨文件 |
| 去重 | 规范化后正文完全相同的 chunk 只留首条，计数进索引报告 |
| id | `f"{policy_id}_{index:02d}"`，index 为**文件内**自增；文件名变更 → `policy_id` 变 → 引用失效（视为数据变更） |
| 索引版本 | `sha256(contract_version + Σ(relpath + sha256(content)))[:10]`，加前缀 `policy-`；与时间无关 |
| 向量 | 启动时 `embedder.embed(chunks)`；无 embedder → 只建 BM25 |
| 精排 | 无 reranker → 用 RRF 分数，`score_kind="rrf"` |

## 6. 检索流程

```
1. searcher.search(q):
2.   candidates = []
3.   bm25_hits   = bm25.search(q.text, top_k=top_k*5)           # 词法
4.   vector_hits = vector.search(embed(q.text), top_k=top_k*5)  # 若可用
5.   candidates  = bm25_hits + vector_hits
6.   candidates  = [c for c in candidates if matches_filters(c, q.filters)]
7.   fused       = rrf([bm25_hits_filtered, vector_hits_filtered], k=60)
8.   if reranker: ranked = reranker.rerank(q.text, fused, top_n=top_k)
9.   else:        ranked = fused[:top_k]           # score_kind = "rrf" | "bm25"
10.  evidences = [to_evidence(c) for c in ranked if c.score >= min_score]
11.  return evidences, total=len(fused), truncated=(len(fused) > len(evidences))
```

**过滤位置**：在候选生成之后、融合之前过滤。理由：BM25/向量都对全量语料打分，先打分再过滤不会损失"检索能力"，且避免为每种过滤组合重建索引；语料 <1 万 chunk 时成本可忽略。

## 7. 服务端

| 项 | 设计 |
|:--|:--|
| 启动 | `PolicyIndex.build(policy_dir())`；失败只记录状态，不退出（health 与工具各自返回错误） |
| 工具签名 | `search_urban_policy(query: PolicySearchQuery) -> dict`（envelope） |
| 参数 | 直接复用 `PolicySearchQuery`（已含 `top_k/filters/min_score`），不再自定义字段 |
| 成功 | `ok_outcome(data=PolicySearchResult..., meta.index_version, meta.truncated, meta.degraded)` |
| 失败 | 目录缺失/索引为空 → `POLICY_INDEX_UNAVAILABLE`；未知异常 → `INTERNAL_TOOL_ERROR` |
| health | 增加 `docs / chunks / index_version / tokenizer / embedder / reranker / degraded / missing_metadata` |
| 日志 | stderr；记录 `query_hash`、`top_k`、候选数、命中数、`score_kind`、耗时；**不记录问句原文** |

## 8. 降级矩阵

| 环境 | bm25 | vector | rerank | `score_kind` | `degraded` |
|:--|:--:|:--:|:--:|:--|:--:|
| 完整 | ✅ | ✅ | ✅ | `rerank` | false |
| 无精排 | ✅ | ✅ | ❌ | `rrf` | true |
| 无向量（如未装 sentence-transformers） | ✅ | ❌ | ❌ | `bm25` | true |
| 语料为空/缺失 | — | — | — | — | 失败：`POLICY_INDEX_UNAVAILABLE` |

## 9. 依赖与启动开销

- `jieba`、`rank_bm25`：纯 Python，随项目依赖安装；`numpy` 由 `rank_bm25` 带入。
- `sentence-transformers`：**可选**（`[rerank]` extra）。缺省不安装 → BM25 降级路径；装上后自动启用。
- 首次启用向量会下载/加载模型（~90MB + 缓存），启动耗时增加；失败不影响服务可用，只降级。

## 10. 测试策略

| 层 | 覆盖 |
|:--|:--|
| 单元（无进程） | front matter 解析（含缺失/未知键）、切分边界（500/60、标题、超长段）、chunk id 稳定性、去重计数、`index_version` 内容敏感、RRF 次序与同分稳定、过滤组合、`min_score`、降级矩阵（注入假 embedder/假 reranker） |
| 集成（真实 stdio） | 用 `data/fixtures/urban_policy` 起服务：S1 命中"第三条"、S2 过滤不泄漏辖区、S3 出处字段、S4 无命中为空、S8 `truncated`、S9 目录缺失 → `POLICY_INDEX_UNAVAILABLE` |
| 契约 | 证据字段、`score_kind`/`degraded` 与降级矩阵一致、`excerpt ≤ 800` |

CI 环境不装 `sentence-transformers`：集成测试走 BM25 降级路径（正好验证 S5）；混合与精排路径由注入假 provider 的单测覆盖。

## 11. 横向约束落地

| 类别 | 规则 | 实现 | 验证 |
|:--|:--|:--|:--|
| 安全 | 不执行用户输入；只读目录 | 纯读取 + 参数绑定（继承 sqlite 无写权限的同一原则） | 目录缺失/只读测试 |
| 日志 | 不记录问句原文 | `query_hash`（sha256 前 8 位） | 日志字段断言 |
| 异常 | 两类失败语义 | `POLICY_INDEX_UNAVAILABLE` vs 空结果 | AC-4 / AC-9 |
| 质量 | 新模块覆盖 ≥85% | 单测覆盖解析/切分/融合/过滤 | `--cov=mosaa_core`（环境允许时） |

## 12. 风险

| 风险 | 缓解 |
|:--|:--|
| 两份检索代码漂移（`app/retrieval` vs `mosaa_core`） | 冻结规则：`app/retrieval` 不再演进；F6 删除；PR 审查禁止向旧路径加功能 |
| `sentence-transformers` 安装失败/模型下载慢 | 自动降级 + `degraded=true`；不在关键路径上 |
| PDF 解析依赖 `unstructured` + 系统包 | 未安装时跳过 PDF 并记录 `skipped_files`；示例语料为 Markdown |
| 语料增大后内存/启动时间 | 单机 <1 万 chunk 可承受；超出后接 Qdrant（M5 之后） |
| 文件名变更导致引用失效 | `policy_id`＝主干名；索引记录 `source_sha256`；变更即 `index_version` 变化（spec BR2） |

## 13. 未决问题

| # | 问题 | 建议 |
|:--|:--|:--|
| P1 | 是否需要"按文档再查"（`filters.policy_ids`）以支持 F4 多跳？ | 本期不加；用同义改写再查即可，避免契约膨胀 |
| P2 | `top_k*5` 的候选放大倍数是否可配？ | 固定 5，写入常量；若召回不足再评估 |
| P3 | 索引是否缓存到磁盘（避免每次启动重建）？ | 本期不缓存；语料小，重建 <1s，缓存会增加失效复杂度 |
