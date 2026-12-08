# 共享契约：错误码（Error Codes）

> 契约版本：**1.0.0** · 状态：**G3 已批准（2026-12-08）** · 最后更新：2026-12-08
> 上位文档：[tool-contract.md](tool-contract.md)、[global-standards.md](../../.sdd/global-standards.md)
> 用途：把"哪里出错、谁该负责、给用户看什么"固定下来，避免同一失败在不同层被命名成三种。

---

## 1. 分层

| 层 | 来源 | 谁产生 | 例子 |
|:--|:--|:--|:--|
| 请求层 | HTTP 校验、限流、鉴权 | `app/main.py`、中间件 | `INVALID_REQUEST`、`RATE_LIMITED` |
| 编排层 | 路由/规划/反思/护栏 | 图节点 | `EVIDENCE_INSUFFICIENT`、`QUERY_OUT_OF_SCOPE` |
| 工具层 | MCP 服务业务失败 | 服务端 envelope | `SPATIAL_DATA_UNAVAILABLE`、`POLICY_INDEX_UNAVAILABLE` |
| 传输层 | 进程/协议失败 | MCP 客户端 | `MCP_TIMEOUT`、`MCP_UNAVAILABLE`、`MCP_SCHEMA_MISMATCH` |
| 模型层 | LLM 调用/输出 | provider | `LLM_TIMEOUT`、`LLM_OUTPUT_INVALID` |

## 2. 编排层错误码（F4 新增）

| code | HTTP | refused | 用户文案（中文） | 触发条件 |
|:--|:--:|:--:|:--|:--|
| `EVIDENCE_INSUFFICIENT` | 200 | 是 | 现有资料没有找到足够信息（已尝试放宽条件）。 | 检索为空，放宽后仍为空，但主题在库内（A） |
| `EVIDENCE_UNSUPPORTED` | 200 | 是 | 找到相关资料，但不足以支持对该问题的结论。 | 有证据但缺少被问的方面（B），可附带已找到引用 |
| `QUERY_OUT_OF_SCOPE` | 400 | 是 | 该主题不在当前政策库/城市信息学范围内。 | 越界话题（C）或护栏拦截 |

> 为什么 A 与 B 必须分开：A 的正确动作是"换条件再找"，B 的正确动作是"承认只能答到这一步"。合并成一个"查无此项"会让用户以为库里没有，实际是库里有但答不全。

## 3. 工具/传输层（沿用，详见 [tool-contract.md §7](tool-contract.md)）

| code | 可重试 | 用户可见文案 |
|:--|:--:|:--|
| `POLICY_INDEX_UNAVAILABLE` | 是 | 政策检索当前不可用。 |
| `SPATIAL_DATA_UNAVAILABLE` | 是 | 空间指标当前不可用。 |
| `MCP_TIMEOUT` | 是 | 工具响应超时，请稍后重试。 |
| `MCP_UNAVAILABLE` | 是 | 工具服务未启动或已退出。 |
| `MCP_SCHEMA_MISMATCH` | 否 | 工具返回了不符合契约的数据。 |
| `INTERNAL_TOOL_ERROR` | 否 | 工具内部错误。 |
| `TOOL_NOT_ALLOWED` | 否 | 该工具未被授权调用。 |
| `INVALID_TOOL_ARGUMENTS` | 否 | 工具参数不合法。 |

## 4. 约束

1. 同一错误只允许一个 code；不得用 `INTERNAL_ERROR` 概括可分类失败。
2. 传输层错误**不得**被改写成"没有资料"（区分能力不可用与空结果）。
3. 新增/修改 code 必须同时更新：`app/core/error_codes.py`、本文件、F4/F5 的文案映射与测试。
4. `refused=true` 的响应仍是 200（业务性拒答），只有请求非法才是 4xx。
