# F2 · 技术方案（query_spatial_metrics）

> 版本：v0.1（G3 待批）· 对应规范：[spec.md](spec.md) · 任务：[tasks.md](tasks.md)
> 上位文档：[tech-stack.md](../../.sdd/tech-stack.md)、[spatial-data-contract.md](../shared/spatial-data-contract.md)、[tool-contract.md](../shared/tool-contract.md)

---

## 1. 技术目标

1. 把**已批准的 Pydantic 契约**翻译成**参数化 SQL**，全程不允许字符串拼接取值。
2. 保证三个"不可欺骗"：命中总数不可被 `limit` 掩盖；阈值开闭不可混用；"无结果"与"不可用"不可混淆。
3. 结果形状严格等于 `SpatialQueryResult`，并作为 `ToolOutcome` 返回。
4. 只读：任何路径都不得写数据库。

## 2. 架构位置

```
LangGraph 节点（F4 才会接）
        │
app/tools/registry ◄── app/mcp/tools.py (MCPToolAdapter: Tool)
        │                        │
        │                app/mcp/client.py (stdio, 已有)
        │                        │ JSON-RPC
        ▼                        ▼
mcp_servers/spatial_metrics/{server,query,repository}.py
        │
        ▼ sqlite3 (mode=ro)
data/spatial/spatial_metrics.db  ◄── scripts/build_spatial_db.py ◄── data/fixtures/plots.csv
```

## 3. 文件清单

### 3.1 新增

| 文件 | 职责 |
|:--|:--|
| `mcp_servers/spatial_metrics/query.py` | **纯函数**：`SpatialQuery` → `QueryPlan(sql_where, params, order_sql, limit)`；COUNT / SELECT / GROUP BY 三种 SQL 片段 |
| `mcp_servers/spatial_metrics/repository.py` | 只读访问：打开 `mode=ro`、读 `_meta`、执行 plan、返回行；启动时校验表结构 |
| `app/mcp/tools.py` | `MCPToolAdapter(Tool)`：把 MCP 工具包装成现有 `Tool`，`ToolOutcome → ToolResult` 映射，`input_model` 显式绑定 |

### 3.2 修改

| 文件 | 改动 | 是否业务逻辑 |
|:--|:--|:--:|
| `mcp_servers/spatial_metrics/server.py` | 注册 `query_spatial_metrics`；工具返回 `ToolOutcome` envelope；健康检查增加 `contract_version` | 否 |
| `app/mcp/client.py` | 识别服务端返回的 `ToolOutcome` envelope 并校验；传输层失败仍由客户端合成 envelope | 否（翻译层） |
| `app/services/container.py` | 启动时连接 MCP 服务、注册适配器、关闭时释放；失败降级不阻断启动 | 装配 |
| `app/mcp/__init__.py` | 移除惰性假 MCP 再导出（T7） | 否 |
| `mosaa_contracts/spatial.py` | C1/C2 增量（far、gt/lt、FarRange、order_by、mean_far） | 契约 |
| `scripts/build_spatial_db.py` | 写入 `far` 列；校验 `far` 取值范围 | 数据 |
| `data/fixtures/plots.csv` / `plots.meta.json` | 增加 40 行 `far` 值；更新口径与覆盖统计 | 数据 |
| `specs/shared/spatial-data-contract.md` | 2.0.0 变更记录 | 文档 |
| `specs/shared/tool-contract.md` | 1.1.0：明确 envelope 由服务端产出 | 文档 |

### 3.3 删除（仅本功能替代的部分，T7）

`app/mcp/runtime.py`、`app/mcp/adapter.py`、`tests/unit/test_mcp.py`、`container.py` 中的 `merge_mcp_tools` 调用块、`app/agents/nodes/executor.py` 的 `READ_FALLBACKS` 中 `mcp_store_hours` / `mcp_warehouse_cutoff` 两条、`app/tools/knowledge_tools.py` 描述里对这两个假工具的引用、`app/prompts/*` 中的相关提及（若有）。
**其余电商资产不动**，按 [migration-register](../../.sdd/migration-register.md) B2–B5 在 F6 分批处理（spec Q4）。

## 4. 契约 → SQL 映射

### 4.1 表结构（C1 后）

```sql
CREATE TABLE plots (
  plot_id         TEXT PRIMARY KEY CHECK (plot_id GLOB 'PLOT-[0-9][0-9][0-9][0-9]'),
  district        TEXT NOT NULL CHECK (length(district) BETWEEN 2 AND 32),
  area_m2         REAL NOT NULL CHECK (area_m2 > 0 AND area_m2 <= 1000000),
  green_ratio     REAL NOT NULL CHECK (green_ratio >= 0 AND green_ratio <= 1),
  far             REAL NOT NULL CHECK (far > 0 AND far <= 20),
  land_use        TEXT NOT NULL CHECK (land_use GLOB '[A-Z][0-9]' OR land_use GLOB '[A-Z]'),
  as_of           TEXT NOT NULL CHECK (length(as_of) = 10),
  dataset_version TEXT NOT NULL CHECK (dataset_version GLOB '[0-9][0-9][0-9][0-9].[0-9][0-9]')
) STRICT;
CREATE INDEX idx_plots_district ON plots (district);
CREATE INDEX idx_plots_land_use ON plots (land_use);
CREATE INDEX idx_plots_green_ratio ON plots (green_ratio);
```

### 4.2 字段与算子（白名单，禁止动态列名）

| 契约字段 | 列 | 允许算子 | 生成片段 |
|:--|:--|:--|:--|
| `plot_ids` | `plot_id` | `IN` | `plot_id IN (?, ?, …)`；空列表则不约束 |
| `filters.district_in` | `district` | `IN` | 同上 |
| `filters.land_use_in` | `land_use` | `IN` | 同上 |
| `filters.area_m2` | `area_m2` | `>=,>,<=,<` | 见 4.3 |
| `filters.green_ratio` | `green_ratio` | `>=,>,<=,<` | 同上 |
| `filters.far` | `far` | `>=,>,<=,<` | 同上 |

### 4.3 区间翻译（C2）

```python
def _range_fragment(column: str, rng: BaseRange, params: list[Any]) -> str | None:
    # column 只能来自 _COLUMNS 白名单常量，rng 已通过 Pydantic 校验
    parts: list[str] = []
    if rng.gte is not None: parts.append(f"{column} >= ?"); params.append(rng.gte)
    if rng.gt  is not None: parts.append(f"{column} >  ?"); params.append(rng.gt)
    if rng.lte is not None: parts.append(f"{column} <= ?"); params.append(rng.lte)
    if rng.lt  is not None: parts.append(f"{column} <  ?"); params.append(rng.lt)
    return " AND ".join(parts) or None
```

`gte` 与 `gt` 互斥由契约校验保证（同侧只允许一个），此处只需拼接；**不做任何字符串格式化取值**。

### 4.4 排序与分组（枚举 → 固定片段）

```python
_ORDER_COLUMNS = {"plot_id": "plot_id", "area_m2": "area_m2", "green_ratio": "green_ratio", "far": "far"}
_GROUP_COLUMNS = {"district": "district", "land_use": "land_use"}
_AGGREGATES = {
    "count": "COUNT(*)",
    "mean_green_ratio": "AVG(green_ratio)",
    "total_area_m2": "SUM(area_m2)",
    "min_green_ratio": "MIN(green_ratio)",
    "max_green_ratio": "MAX(green_ratio)",
    "mean_far": "AVG(far)",
}
```

`order_by`、`descending`、`group_by`、`aggregates` 均来自契约枚举，查找不到即 `INVALID_TOOL_ARGUMENTS`（理论不可能，防御性保留）。

## 5. 查询流程

```
1. 解析参数 → SpatialQuery（Pydantic，strict，额外字段直接失败）
2. build_plan(query)：
     where_sql, params = _build_where(query)          # 空条件 → "1=1"
     count_sql  = f"SELECT COUNT(*) FROM plots WHERE {where_sql}"
     rows_sql   = f"SELECT <固定列清单> FROM plots WHERE {where_sql} ORDER BY {col} {dir} LIMIT ?"
     agg_sql    = f"SELECT {group_expr} AS group_key, <聚合列> FROM plots WHERE {where_sql} GROUP BY {group_expr}"
3. 同一连接、同一事务内执行 COUNT → SELECT → (可选) 聚合
4. returned_count = len(rows)；truncated = matched_count > returned_count
5. dataset_version / as_of 取自 _meta（启动时缓存，查询时不重复读）
6. 组装 SpatialQueryResult → 包成 ToolOutcome(meta.source="spatial_metrics")
```

要点：
- **COUNT 与 SELECT 必须同 WHERE**，否则 `truncated` 会说谎；
- `LIMIT` 用参数占位（`LIMIT ?`），SQLite 支持；
- 空 `filters` 且空 `plot_ids` 时 `where_sql="1=1"`，仍走同一路径（避免两条代码分支）；
- 查询在 `asyncio.to_thread` 中执行（sqlite3 是同步库，不能阻塞事件循环）。

## 6. 只读与启动校验

| 校验 | 时机 | 失败行为 |
|:--|:--|:--|
| 文件存在 | 每次调用前 + 启动 | `SPATIAL_DATA_UNAVAILABLE` |
| `mode=ro` 可打开 | 启动 + 每次调用 | `SPATIAL_DATA_UNAVAILABLE` |
| `PRAGMA table_info(plots)` 含 8 列且类型正确 | 启动 | 启动失败并写 stderr，`health.status="schema_mismatch"` |
| `_meta.dataset_version` / `as_of` 存在 | 启动 | `health.status="missing_meta"` |
| `PRAGMA integrity_check` | 构建脚本（已实现） | 构建失败 |

`health` 复用启动缓存，不在每次请求时重算全表 `COUNT(*)`（改为 30s TTL 或仅启动时统计一次）。

## 7. 错误映射

| 场景 | 服务端 | 客户端 | 契约码 |
|:--|:--|:--|:--|
| 参数非法 | 返回 `ToolOutcome(ok=false, error=INVALID_TOOL_ARGUMENTS)` | 透传（校验 envelope） | `INVALID_TOOL_ARGUMENTS` |
| 库缺失/只读打开失败 | `ok=false, SPATIAL_DATA_UNAVAILABLE` | 透传 | `SPATIAL_DATA_UNAVAILABLE` |
| 查询抛未知异常 | 记 stderr + `INTERNAL_TOOL_ERROR` | 透传 | `INTERNAL_TOOL_ERROR` |
| 超时 / 服务崩溃 | — | 客户端合成 `MCP_TIMEOUT` / `MCP_UNAVAILABLE` | 同左 |
| 服务返回非 envelope | — | `MCP_SCHEMA_MISMATCH` | `MCP_SCHEMA_MISMATCH` |

### 7.1 envelope 生产者（契约澄清，tool-contract → 1.1.0）

- **服务端**为工具级结果（成功/参数错误/数据不可用）生成 `ToolOutcome` 并校验后返回。
- **客户端**只为传输级失败（超时、进程崩溃、握手失败、非法载荷）合成 `ToolOutcome`。
- 客户端收到 envelope 时用 `ToolOutcome.model_validate` 复核，并断言 `meta.source` 与配置一致，否则 `MCP_SCHEMA_MISMATCH`。

## 8. app 侧接入（仅在装配层，不改节点语义）

```python
class MCPToolAdapter(Tool):
    def __init__(self, client: MCPClient, descriptor: ToolDescriptor, input_model: type[BaseModel]):
        self.name, self.description = descriptor.name, descriptor.description
        self.risk, self.input_model = descriptor.risk, input_model

    async def execute(self, parsed: BaseModel, context: ToolContext) -> ToolResult:
        outcome = await self._client.call_tool(self.name, parsed.model_dump(exclude_none=True),
                                               trace_id=context.trace_id)
        if outcome.ok:
            return ToolResult(name=self.name, success=True, output=outcome.data or {},
                              risk=self.risk, truncated=outcome.meta.truncated)
        return ToolResult(name=self.name, success=False, risk=self.risk,
                          error=f"{outcome.error.code.value}: {outcome.error.message}")
```

约束：
- `input_model` 必须显式给出（`{"query_spatial_metrics": SpatialQuery}`），**禁止**退回 `dict[str, Any]`（global-standards §3.2）。
- 注册表发现失败的适配器（无对应 input_model）跳过并记 warning，不注册"无类型工具"。
- 容器生命周期：启动时 `AsyncExitStack` 连接两个服务；任一失败只降级（记录 `mcp_degraded`），不阻断 API 启动；`aclose()` 中关闭。
- 兼容：现有 `ToolRegistry`、`Planner`、`Executor` 代码不改；`ToolResult` 字段满足它们。

## 9. 安全

| 威胁 | 控制 | 验证 |
|:--|:--|:--|
| SQL 注入（值） | 全部参数化 `?` | 用含 `'`、`;--` 的值测试，结果不报语法错且返回 0 行 |
| SQL 注入（标识符） | 列名/排序/聚合来自枚举字典 | 单测：非法 `order_by` 无法进入 SQL |
| 数据被改 | `mode=ro` + 无写语句 | 单测：外部写入抛 `readonly` |
| 资源耗尽 | `limit<=50`、`plot_ids<=50`、`IN` 列表 <=10 | 契约测试（已存在） |
| 信息泄露 | 错误消息不含 SQL 原文与绝对路径（`health` 除外，且不面向终端用户） | 单测断言错误文本 |

## 10. 测试策略

| 层 | 内容 | 位置 |
|:--|:--|:--|
| 单元 | `build_plan` 的 SQL/参数快照（含开闭区间、空条件、IN 列表） | `tests/unit/test_spatial_query_plan.py` |
| 单元 | 契约 2.0.0（far、gt/lt 校验、schema 导出同步） | 现有 `test_contracts_spatial.py` 扩展 |
| 集成 | 构建 40 行库 → 启动服务 → 客户端调用 → 断言 AC-1..AC-9 | `tests/integration/test_spatial_metrics_tool.py`（`@pytest.mark.mcp`） |
| 装配 | 适配器注册进 `ToolRegistry`，`Tool.run()` 能拿到 `ToolResult` | `tests/integration/test_mcp_tool_registry.py` |
| e2e | AC-10（自然语言） | `tests/e2e/`，F4 前 `xfail` |
| 负向 | 库缺失、schema 不符、非法参数、注入值 | 同上 |

不依赖网络；所有测试用 `tmp_path` 建库，不触碰 `data/spatial/`。

## 11. 横向约束落地（四类 × 五问）

| 类别 | 规则 | 设计 | 实现 | 任务 | 验证 |
|:--|:--|:--|:--|:--|:--|
| 安全 | global-standards §5 | 本文 §9 | `query.py` 白名单 + `repository.py` 只读 | T2/T3 | 注入用例 + 只读用例 |
| 日志 | §6 | 本文 §7 | `server.py` stderr 结构化日志（tool/trace_id/latency/rows/truncated） | T2 | 日志字段断言 |
| 异常 | §7 | 本文 §7 | 服务端 envelope + 客户端合成 | T2/T5 | AC-7/AC-9 + 传输失败用例 |
| 质量 | §8 | 本文 §10 | 新增模块覆盖率 ≥85% | T3/T4/T7 | `pytest --cov`（环境允许时） |

## 12. 性能

- 40 行数据：COUNT + SELECT 各 <1ms；`ORDER BY far` 全表扫描可接受。
- 数据量 >10 万行时再加 `far` 复合索引；本期不加，避免过度设计。
- 每次调用新建只读连接（SQLite 打开成本 ~0.1ms），无需连接池。

## 13. 风险与回滚

| 风险 | 缓解 | 回滚 |
|:--|:--|:--|
| 契约 2.0.0 破坏性变更 | 唯一消费方在仓库内；T0/T1 一并提交并重建 schema | revert T0/T1/T2 |
| 删除假 MCP 影响现有测试 | T7 单独提交，先删引用再删文件；`grep` 校验 | revert T7 单提交 |
| COUNT 与 SELECT 不一致 | 同 WHERE、同连接、同事务 | — |
| 客户端 envelope 改动破坏租约 | 旧格式（裸 data）仍兼容包装 | 单测覆盖两种载荷 |

## 14. 未决问题

| # | 问题 | 建议 |
|:--|:--|:--|
| P1 | `health` 是否继续返回 `db_path`（绝对路径）？ | 保留（运维用），但 `/capabilities` 对外只暴露 `ready/degraded` |
| P2 | 是否支持 `offset` 分页？ | 本期不做；`truncated + matched_count` 已够用 |
| P3 | 聚合是否允许同时 `group_by` 与明细行？ | 不允许：有 `group_by` 时 `rows` 仍返回明细（受 limit），`aggregates` 单独给统计，语义明确 |
