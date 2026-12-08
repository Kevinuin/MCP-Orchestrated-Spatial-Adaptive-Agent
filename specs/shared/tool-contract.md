# 共享契约：MCP 工具（Tool Contract）

> 契约版本：**1.2.0** · 状态：**G3 已批准（2026-12-08，C3 `degraded`）** · 最后更新：2026-12-08
> 上位文档：[mission.md](../../.sdd/mission.md)、[tech-stack.md](../../.sdd/tech-stack.md)、[global-standards.md](../../.sdd/global-standards.md)
> 同级契约：[spatial-data-contract.md](spatial-data-contract.md)（`query_spatial_metrics` 的参数与结果形状由其定义）
> 下游消费方：`mosaa_contracts/`（代码）、F3 MCP 客户端、F1/F2 服务端、F4 编排节点、F5 前端、契约测试

---

## 1. 目的与范围

本文定义 **MOSAA 中所有 MCP 工具的统一契约**：如何描述、如何调用、如何返回、如何失败、如何审计、如何版本化。并给出 M1 两个工具的**最小可用 schema**。

**范围内**：传输与生命周期约定、`ToolDescriptor`、调用/结果 envelope、错误语义、两个工具的 I/O schema、与现有 `app/tools` 的映射、契约测试清单。
**范围外**：检索算法与排序策略（F1 spec）、SQL 与聚合实现（F2 spec）、反思与重排策略（F4 spec）、认证授权（mission 非目标 4）。

> 原则：**契约只约束"形状与语义"，不约束"算法"**。任何实现细节（用 BM25 还是别的方法）都属于 feature 的 `plan.md`。

## 2. 传输、进程与生命周期

| 项 | 规定 |
|:--|:--|
| 协议 | MCP（JSON-RPC 2.0）over **stdio**；服务由编排层作为子进程启动 |
| 传输扩展 | `streamable-http`/SSE 预留为后续选项（配置项存在，M1 不实现） |
| 必要交互 | `initialize`（协商协议版本与能力）→ `tools/list` → `tools/call`；服务端可选发送 `notifications/tools/list_changed` |
| stdout | **只能承载协议帧**；任何日志、`print`、警告必须走 stderr。违反即视为服务缺陷（会导致协议解析失败） |
| 启动超时 | 5s 内必须完成握手 |
| 调用超时 | 默认 10s；`search_urban_policy` 15s；`query_spatial_metrics` 5s（在 descriptor 的 `timeout_s` 中声明） |
| 崩溃处理 | 客户端回收子进程并按"冷启动一次"重试**只读且幂等**的调用；第二次失败即返回 `MCP_UNAVAILABLE` |
| 重试 | 只对 `retryable=true` 的错误重试，最多 1 次，退避 200ms；**不得**重试参数校验类错误 |
| 并发 | 单服务并发上限 4；超过则排队并计入 `queue_ms`（M1 可只记录不实现队列） |
| 优雅退出 | 收到 SIGTERM 后 3s 内退出，关闭数据库连接（只读连接亦需释放） |

## 3. 命名与描述规范

| 规则 | 内容 |
|:--|:--|
| 工具名 | `snake_case`，动词_名词，`^[a-z][a-z0-9_]{2,63}$`；全局唯一 |
| 保留前缀 | `mcp_` 仅供外部/第三方工具；自研工具不使用此前缀 |
| 描述格式 | 必须含四段：**用途 / 何时用 / 何时不用 / 返回什么**（沿用现有工具描述风格，可直接被 LLM 规划使用） |
| 参数描述 | 每个字段必须有 `description`，含单位与取值范围；禁止只有字段名的裸 schema |
| 风险级别 | `read`（只读）/ `write` / `destructive` / `external`。M1 只允许 `read`；新增写工具需单独批准并走 HITL 流程 |
| 幂等 | `idempotent: true` 才允许客户端自动重试 |

## 4. `ToolDescriptor`（`tools/list` 的元素）

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["name", "description", "input_schema", "output_schema", "risk", "idempotent", "timeout_s", "schema_version"],
  "properties": {
    "name": {"type": "string", "pattern": "^[a-z][a-z0-9_]{2,63}$"},
    "title": {"type": "string", "maxLength": 80},
    "description": {"type": "string", "minLength": 20, "maxLength": 2000},
    "input_schema": {"type": "object", "description": "JSON Schema（draft 2020-12），由 Pydantic 模型导出"},
    "output_schema": {"type": "object", "description": "成功时 data 字段的 JSON Schema"},
    "risk": {"type": "string", "enum": ["read", "write", "destructive", "external"]},
    "idempotent": {"type": "boolean"},
    "timeout_s": {"type": "number", "minimum": 1, "maximum": 60},
    "schema_version": {"type": "string", "pattern": "^\\d+\\.\\d+\\.\\d+$"},
    "tags": {"type": "array", "items": {"type": "string"}, "maxItems": 8}
  }
}
```

`tools/list` 的响应必须带 `catalog_version`（服务端工具集版本，`YYYY.MM.N`），客户端启动时记录并与期望值比对；不一致只告警不阻断（便于灰度）。

## 5. 调用 envelope `ToolInvocation`

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["tool", "arguments", "meta"],
  "properties": {
    "tool": {"type": "string"},
    "arguments": {"type": "object", "description": "必须匹配该工具的 input_schema，strict（禁止多余字段）"},
    "meta": {
      "type": "object",
      "additionalProperties": false,
      "required": ["trace_id", "schema_version"],
      "properties": {
        "trace_id": {"type": "string", "minLength": 8, "maxLength": 64},
        "caller": {"type": "string", "enum": ["app", "cli", "test"]},
        "schema_version": {"type": "string"},
        "requested_at": {"type": "string", "format": "date-time"}
      }
    }
  }
}
```

`trace_id` 必须与编排层日志一致（global-standards §6）；跨进程必须透传，不允许在新的服务端重新生成。

## 6. 结果 envelope `ToolOutcome`

**唯一成功/失败形状**，成功与失败都返回它（MCP 协议层错误除外）：

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["ok", "meta"],
  "properties": {
    "ok": {"type": "boolean"},
    "data": {"type": ["object", "null"], "description": "ok=true 时必填，形状见该工具 output_schema"},
    "error": {
      "type": ["object", "null"],
      "additionalProperties": false,
      "required": ["code", "message", "retryable"],
      "properties": {
        "code": {"type": "string"},
        "message": {"type": "string", "maxLength": 500},
        "retryable": {"type": "boolean"},
        "details": {"type": ["object", "null"]}
      }
    },
    "meta": {
      "type": "object",
      "additionalProperties": false,
      "required": ["latency_ms", "source", "schema_version", "truncated"],
      "properties": {
        "latency_ms": {"type": "number", "minimum": 0},
        "source": {"type": "string", "enum": ["urban_policy", "spatial_metrics"]},
        "schema_version": {"type": "string"},
        "index_version": {"type": ["string", "null"]},
        "dataset_version": {"type": ["string", "null"]},
        "truncated": {"type": "boolean"},
        "retry_count": {"type": "integer", "minimum": 0}
      }
    }
  }
}
```

约束：
- `ok=true` 时 `error` 必须为 `null`；`ok=false` 时 `data` 必须为 `null`。二者互斥，**不允许"部分成功"**。
- `truncated=true` 时 `data` 内必须另有 `matched_count`（或 `total`）说明真实总量，否则上层无法判断"是否需要缩小条件再查"。
- `meta.source` 必须与工具归属一致，防止代理转发时来源失真。

### 6.1 谁产出 envelope（1.1.0 明确）

| 失败来源 | 产出方 | 示例 |
|:--|:--|:--|
| 工具级（参数非法、数据不可用、内部异常） | **服务端**返回 `ToolOutcome`，客户端只做 `model_validate` 复核 | `INVALID_TOOL_ARGUMENTS`、`SPATIAL_DATA_UNAVAILABLE` |
| 传输级（超时、进程崩溃、握手失败、载荷非法） | **客户端**合成 `ToolOutcome` | `MCP_TIMEOUT`、`MCP_UNAVAILABLE`、`MCP_SCHEMA_MISMATCH` |

理由：只有服务端知道业务错误码；只有客户端知道传输发生了什么。客户端收到 envelope 后必须校验 `meta.source` 与配置一致，不一致即 `MCP_SCHEMA_MISMATCH`。

实现状态（2026-12-08）：两个服务的 `health` 与 `query_spatial_metrics` 均已返回 envelope；客户端 `decode_tool_payload` 负责校验与来源核对，测试覆盖合法 envelope、错误 envelope、来源不符、裸 data 兼容四种情形。

## 7. 错误码

### 7.1 工具错误码（`error.code`）

| code | 可重试 | 含义 | 上层动作 |
|:--|:--:|:--|:--|
| `INVALID_TOOL_ARGUMENTS` | false | 参数不满足 schema 或语义校验失败 | 不重试；规划层修正参数或返回用户澄清 |
| `TOOL_NOT_ALLOWED` | false | 不在 `tool_allowlist` | 安全事件，记日志并降级 |
| `MCP_TIMEOUT` | true | 超过 `timeout_s` | 重试 1 次后降级 |
| `MCP_UNAVAILABLE` | true | 服务未启动/崩溃/握手失败 | 重试 1 次；仍失败则标记该能力不可用 |
| `MCP_SCHEMA_MISMATCH` | false | 返回值不符合 `output_schema` | 视为工具故障，**不得**把脏数据送进回答 |
| `POLICY_INDEX_UNAVAILABLE` | true | 政策索引未就绪/损坏 | 报告"政策检索不可用" |
| `SPATIAL_DATA_UNAVAILABLE` | true | 指标库缺失/只读打开失败 | 报告"空间指标不可用" |
| `INTERNAL_TOOL_ERROR` | false | 未分类的服务端异常 | 记日志，返回通用失败 |

### 7.2 映射到编排层既有错误码（`app/core/error_codes.py`）

| 工具错误码 | 映射到 `ErrorCode` | HTTP | 新增？ |
|:--|:--|:--:|:--:|
| `INVALID_TOOL_ARGUMENTS` | `INVALID_REQUEST` | 400 | 否 |
| `TOOL_NOT_ALLOWED` | `TOOL_PERMISSION_DENIED` | 403 | 否 |
| `MCP_TIMEOUT` | `RETRIEVAL_TIMEOUT`（若为检索）/ 新增 `MCP_TIMEOUT` | 503 | **是** |
| `MCP_UNAVAILABLE` | 新增 `MCP_UNAVAILABLE` | 503 | **是** |
| `MCP_SCHEMA_MISMATCH` | 新增 `MCP_SCHEMA_MISMATCH` | 502 | **是** |
| `POLICY_INDEX_UNAVAILABLE` | 新增 `POLICY_INDEX_UNAVAILABLE` | 503 | **是** |
| `SPATIAL_DATA_UNAVAILABLE` | 新增 `SPATIAL_DATA_UNAVAILABLE` | 503 | **是** |
| `INTERNAL_TOOL_ERROR` | `TOOL_EXECUTION_FAILED` | 502 | 否 |

> 新增错误码必须在 `specs/shared/error-codes.md` 登记（G2 后补齐），并同步 `app/core/error_codes.py`。在补齐前，M1 只允许使用上表映射值。

## 8. 工具一：`search_urban_policy`

**用途**：在空间治理政策库中检索条文片段，返回可回溯的证据。
**何时用**：询问规则、条件、义务、豁免、时限、适用范围等文本类问题。
**何时不用**：询问某一地块的数值（用 `query_spatial_metrics`）；与城市政策无关的问题。
**返回**：`evidences[]`，按相关性降序，每条带出处。

### 8.1 输入

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["query"],
  "properties": {
    "query": {"type": "string", "minLength": 1, "maxLength": 500, "description": "自然语言检索问句，如「绿地率不达标时的补建义务」；不要填地块编号"},
    "top_k": {"type": "integer", "minimum": 1, "maximum": 20, "default": 5, "description": "返回证据条数上限"},
    "filters": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "jurisdiction": {"type": "string", "minLength": 2, "maxLength": 32, "description": "辖区名，如「杨浦区」"},
        "doc_type": {"type": "array", "items": {"type": "string", "enum": ["plan", "regulation", "guideline", "other"]}, "maxItems": 4},
        "effective_after": {"type": "string", "format": "date", "description": "含当日"},
        "effective_before": {"type": "string", "format": "date", "description": "含当日"}
      }
    },
    "min_score": {"type": "number", "minimum": 0, "description": "低于该分数的证据丢弃；语义见 score_kind"}
  }
}
```

### 8.2 输出（`data`）

```json
{
  "type": "object",
  "additionalProperties": false,
  "required": ["evidences", "returned_count", "total", "truncated", "index_version", "elapsed_ms"],
  "properties": {
    "evidences": {
      "type": "array",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": ["policy_id", "chunk_id", "doc_title", "section", "excerpt", "effective_date", "jurisdiction", "score", "score_kind"],
        "properties": {
          "policy_id": {"type": "string", "minLength": 3, "maxLength": 64, "description": "政策文件标识（文件主干名）"},
          "chunk_id": {"type": "string", "minLength": 3, "maxLength": 128, "description": "片段唯一标识；同一 policy 内唯一"},
          "doc_title": {"type": "string", "maxLength": 200},
          "section": {"type": ["string", "null"], "maxLength": 200, "description": "章节标题；Markdown 取标题，PDF 取段落标题"},
          "page": {"type": ["integer", "null"], "minimum": 1, "description": "页码；非分页文档为 null"},
          "excerpt": {"type": "string", "minLength": 1, "maxLength": 800, "description": "证据原文摘录，不得改写或总结"},
          "effective_date": {"type": ["string", "null"], "format": "date"},
          "jurisdiction": {"type": ["string", "null"], "maxLength": 32},
          "score": {"type": "number", "minimum": 0},
          "score_kind": {"type": "string", "enum": ["rrf", "rerank", "bm25"], "description": "分数口径；不同口径不可比较"}
        }
      }
    },
    "returned_count": {"type": "integer", "minimum": 0},
    "total": {"type": "integer", "minimum": 0, "description": "过滤后候选总数（受 top_k 影响前）"},
    "truncated": {"type": "boolean"},
    "index_version": {"type": "string", "description": "索引批次，如 2026.12.1；回答必须回显"},
    "elapsed_ms": {"type": "number", "minimum": 0}
  }
}
```

规则：
1. `excerpt` 是**原文摘录**，禁止截断到句子中间后拼接省略号以外的任何改写；超长时截断并置 `truncated=true`。
2. 每条证据必须能通过 `policy_id + chunk_id` 在索引中定位；定位失败视为索引缺陷（R4）。
3. `page` 为 `null` 时，UI 与回答只能声称"文档级出处"，不得编造页码。
4. `score_kind` 变化属于语义变更，必须走契约版本流程。

## 9. 工具二：`query_spatial_metrics`

**用途**：查询地块级结构化指标。
**何时用**：询问具体地块/区县的面积、绿地率，或按阈值筛选地块。
**何时不用**：询问政策条文（用 `search_urban_policy`）。
**返回**：`SpatialQueryResult`，字段定义见 [spatial-data-contract.md §6](spatial-data-contract.md)。

| 项 | 规定 |
|:--|:--|
| `input_schema` | 即 [spatial-data-contract.md §5](spatial-data-contract.md) 的 `SpatialQuery`，逐字段一致 |
| `output_schema` | 即 [spatial-data-contract.md §6](spatial-data-contract.md) 的 `SpatialQueryResult` |
| 特异性 | 该工具的 schema **不得**在本文件重复定义，避免两份真相；变更只改空间契约 |
| 错误 | 遵循 §7；"无匹配"是成功（见空间契约 §6.1） |

## 10. 与现有编排层代码的映射（M1 迁移期）

| 现有（`app/tools/base.py`） | 新契约 | 处理 |
|:--|:--|:--|
| `Tool.name` / `description` / `risk` | `ToolDescriptor` 同名字段 | 保留语义，`risk` 枚举扩容（新增 `external`） |
| `Tool.input_model`（Pydantic） | `input_schema`（由其导出） | 保留"Pydantic 是唯一真相"的做法 |
| `Tool.run()` 返回 `ToolResult{name,success,output,error,risk,truncated}` | `ToolOutcome` | 新增客户端适配层：`ToolOutcome → ToolResult`（`ok→success`、`data→output`、`error.code→error`） |
| `ToolRegistry` 进程内注册 | `tools/list` 动态发现 | registry 改为"发现结果缓存"，启动时填充 |
| `_GenericArgs{payload}`（现有 MCP 代理） | 每工具独立 `input_model` | **删除**（migration-register M-030） |

> 迁移期硬约束：编排层不得直接依赖 MCP SDK 类型；所有 MCP 类型在 `mosaa_contracts/` 定义一次，客户端只做翻译。

## 11. 审计与可观测（每次调用必须记录）

| 字段 | 说明 |
|:--|:--|
| `trace_id` | 透传自编排层 |
| `tool` / `schema_version` | 工具名与契约版本 |
| `args_hash` | 参数的 SHA-256（**不记录原文**，防止用户问题与政策内容进日志） |
| `status` | `ok` / `error` / `timeout` / `denied` |
| `error_code` | 失败时的工具错误码 |
| `latency_ms` / `queue_ms` / `retry_count` | 性能 |
| `rows_returned` / `truncated` | 结果规模（用于发现"总是截断"这类契约误用） |

指标：`mcp_tool_calls_total{tool,status}`、`mcp_tool_latency_seconds{tool}`、`mcp_schema_mismatch_total{tool}`。

## 12. 契约测试清单（F3 `tasks.md` 必须逐条安排）

| # | 测试 | 期望 |
|:--|:--|:--|
| T1 | `tools/list` 返回两个工具且 descriptor 通过 §4 schema 校验 | 通过；`catalog_version` 存在 |
| T2 | `input_schema` 与 `mosaa_contracts` 导出一致 | 快照相等 |
| T3 | 多余字段调用 | `INVALID_TOOL_ARGUMENTS`，服务端不执行 |
| T4 | 未在 `tool_allowlist` 的工具 | `TOOL_NOT_ALLOWED`，且服务端未收到该调用 |
| T5 | 服务未启动 | `MCP_UNAVAILABLE`，重试 1 次后降级，日志含 trace_id |
| T6 | 服务返回缺字段的 data | 客户端判定 `MCP_SCHEMA_MISMATCH`，不进入回答 |
| T7 | 超时（假服务端 sleep） | `MCP_TIMEOUT`，`retry_count=1` |
| T8 | stdout 被日志污染 | 客户端检测到协议错误并报告 `MCP_SCHEMA_MISMATCH`/握手失败（附回归用例） |
| T9 | `search_urban_policy` 正常检索 | `evidences` 按 score 降序，`policy_id+chunk_id` 可在索引定位 |
| T10 | `query_spatial_metrics` 无匹配 | `ok=true`、`rows=[]`（与空间契约 T4 一致） |
| T11 | trace_id 透传 | 服务端审计日志中的 trace_id 与调用方一致 |
| T12 | 日志不含参数原文 | 审计记录只有 `args_hash` |

## 13. 已裁定问题（G2，2026-12-07）

| # | 问题 | 裁定 | 落地位置 |
|:--|:--|:--|:--|
| Q1 | `score_kind` 是否 M1 就支持多口径？ | **M1 仅 `rerank`**；`rrf`/`bm25` 保留在 schema 中但不许下发 | `mosaa_contracts/tool.py` 的 `ENABLED_SCORE_KINDS` + 契约测试断言 |
| Q2 | 是否需要 `notifications/progress`？ | **本期不做**；长检索由 `timeout_s` 兜底 | `ToolDescriptor.timeout_s` |
| Q3 | 是否允许两个工具并发调用？ | **允许并发，回答必须等两者都返回**；是否真并行由 F4 spec 决定 | F4（M3），本文只约束"等齐再答" |
| Q4 | `policy_id` 用文件名主干是否足够稳定？ | **采用文件名主干 + 索引记录 `source_sha256`**；重命名视为数据变更（`index_version` 递增） | `PolicyEvidence.policy_id` + F1 索引元数据 |

## 14. 变更记录

| 日期 | 版本 | 变更 | 兼容性 |
|:--|:--|:--|:--|
| 2026-12-07 | 1.0.0 | 首个版本：descriptor、invocation/outcome envelope、8 个错误码、两个工具 schema | — |
| 2026-12-07 | **1.1.0** | §6.1 明确 envelope 生产者（服务端负责工具级、客户端负责传输级）；`query_spatial_metrics` 的 schema 随空间契约 2.0.0 变化（`far`、`gt`/`lt`） | envelope 形状不变，向后兼容 |
| 2026-12-08 | **1.2.0** | **C3**：`ToolOutcomeMeta` 新增 `degraded: bool = false`；`score_kind` 的实际触发条件写入 F1 spec §6（完整=rerank / 无精排=rrf / 无向量=bm25） | 纯新增可选字段，向后兼容 |
