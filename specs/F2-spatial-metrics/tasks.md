# F2 · 原子任务（query_spatial_metrics）

> 版本：v1.0（G3 已批准；T0–T8 已实现）· 最后更新：2026-12-08 · 规范：[spec.md](spec.md) · 方案：[plan.md](plan.md)
> 规则：一次只做一项；每项开工前确认前置完成、改动范围不越界；交付必须给"已实现/已验证/未验证"三段。

## 执行状态（2026-12-08）

| 任务 | 状态 | 证据 |
|:--|:--|:--|
| T0 契约 2.0.0 | ✅ 完成 | commit `e23f9bb`；19 份 Schema 同步 |
| T1 fixture/builder | ✅ 完成 | commit `ba6a786`；AC-2 六地块实测 |
| T2 MCP 工具实现 | ✅ 完成 | `query.py` / `repository.py` / `server.py` 注册 `query_spatial_metrics` |
| T3 查询计划单测 | ✅ 完成 | `tests/unit/test_spatial_query_plan.py`（11 项） |
| T4 工具级集成 | ✅ 完成 | `tests/integration/test_spatial_metrics_tool.py`（AC-1…AC-7、AC-9） |
| T5 客户端 envelope | ✅ 完成 | `decode_tool_payload` + `tests/unit/test_mcp_payload.py` |
| T6 app 接入 | ✅ 完成 | `app/mcp/tools.py` + container 装配 + 注册表集成测试 |
| T7 删除假 MCP | ✅ 完成 | `runtime.py` / `adapter.py` / `test_mcp.py` 已删；grep 无残留 |
| T8 回归与台账 | ✅ 完成 | 87 项测试通过；本文与 roadmap / migration-register 已更新 |

---

## 0. 任务地图与阶段

```
阶段 0（契约与数据）
  T0 契约 2.0.0（C1 far / C2 gt-lt） ──► T1 fixture 增加 far + 构建脚本
                                                │
阶段 ①（MCP 工具代码）                          ▼
  T2 查询计划 + 只读仓储 + server 注册工具 ◄── T1
        │
阶段 ②（单元与工具级验证）
  T3 查询计划单测 ◄── T2 ──► T4 工具级集成测试（client ↔ server ↔ sqlite）
        │
阶段 ③（app 接入与旧代码删除）
  T5 客户端 envelope 识别 ──► T6 适配器 + 容器装配 ──► T7 删除假 MCP
        │
阶段 ④（回归与收口）
  T8 registry 级集成 + 回归 + 文档登记
```

工作量：T0 S · T1 S · T2 M · T3 S · T4 M · T5 S · T6 M · T7 S · T8 S

---

## T0 · 契约增量：容积率与开闭区间（2.0.0）

- **目标**：让契约能表达"容积率 > 2.0"和"绿地率 < 30%"（spec C1/C2）。
- **前置**：G3 通过。
- **允许修改**：`mosaa_contracts/spatial.py`、`mosaa_contracts/tool.py`（仅版本常量）、`mosaa_contracts/schema/*`（重新导出）、`specs/shared/spatial-data-contract.md`、`specs/shared/tool-contract.md`、`tests/unit/test_contracts_spatial.py`。
- **交付**：
  1. `FarRange`；`AreaRange` / `GreenRatioRange` / `FarRange` 增加 `gt` / `lt`，校验同侧互斥与上下界次序；
  2. `SpatialFact.far`、`SpatialFilters.far`、`SpatialAggregate.mean_far`、`order_by="far"`；
  3. 版本：空间契约 `2.0.0`，工具契约 `1.1.0`（envelope 未变，仅引用变化）；两份契约文档补 changelog；
  4. 重新导出 `mosaa_contracts/schema/`（18 个文件）。
- **验收**：
  - `python -m mosaa_contracts.schema_export --check mosaa_contracts/schema` → in sync；
  - `pytest tests/unit/test_contracts_spatial.py tests/unit/test_contracts_tool.py -q` → 全绿（新增 far/开闭用例）；
  - 手工用例：`SpatialFilters(green_ratio={"lt":0.30})` 合法；`{"gte":0.2,"gt":0.1}` 报错；`SpatialFact` 缺 `far` 报错。
- **完成判定**：契约测试覆盖 C1/C2 的全部语义分支；文档版本号一致。
- **回滚**：`git revert` T0 单提交；fixture 尚未改，仓库仍可构建。

## T1 · 样例数据增加容积率

- **目标**：40 行 fixture 带上 `far`，并让构建脚本拒绝非法值。
- **前置**：T0。
- **允许修改**：`data/fixtures/plots.csv`、`data/fixtures/plots.meta.json`、`scripts/build_spatial_db.py`、`tests/unit/test_build_spatial_db.py`、`tests/unit/test_contracts_spatial.py`。
- **交付**：
  1. CSV 增加 `far` 列（保留 2 位小数），并保证 AC-2 的 6 个地块、AC-3 的两个 0.30 边界地块取值符合 [spec.md §4](spec.md)；
  2. `meta.json` 增加 `far` 口径、覆盖统计（`rows_far_above_2`、`ac2_expected_ids`）；
  3. 构建脚本：写入 `far`、CHECK 约束、校验越界（`far<=0` 或 `>20` 拒绝）。
- **验收**：
  - `python scripts/build_spatial_db.py --check` → `warnings=[]`；
  - `python scripts/build_spatial_db.py` → 40 行、`readonly_verified=true`；
  - 单测：越界 `far=25` 返回 exit 2 且不产出文件。
- **完成判定**：AC-2 期望的 6 个 ID 在库中可被 `far>2.0 AND green_ratio<0.30 AND land_use IN (R1,R2)` 复现。
- **回滚**：revert T1；旧库仍在 `data/spatial/`（gitignored），删掉重建即可。

## T2 · MCP 工具实现

- **目标**：`query_spatial_metrics` 可被客户端调用，返回 `ToolOutcome`。
- **前置**：T1。
- **允许修改/新增**：`mcp_servers/spatial_metrics/{query,repository,server}.py`、`mcp_servers/common.py`（如需）。
- **交付**：
  1. `query.py`：纯函数 `build_plan(SpatialQuery) -> QueryPlan`（WHERE / params / order / limit；COUNT、SELECT、GROUP BY 三种 SQL）；
  2. `repository.py`：`mode=ro` 连接、`_meta` 缓存、启动表结构校验、`fetch_page` / `count` / `aggregate`；
  3. `server.py`：注册工具（描述四段式、参数说明含单位与开闭语义）、返回 `ToolOutcome`（成功/参数错误/数据不可用），`health` 改为一并返回 envelope 并带 TTL 计数；
  4. 日志：`tool/trace_id/latency_ms/rows/truncated` 走 stderr。
- **验收**：
  - 手工：`MCPClient` 调用 `query_spatial_metrics` 传 AC-2 参数 → 6 行且 ID 有序；
  - 超时值 `timeout_s=5` 在 descriptor 中生效；
  - `health` 返回 `status=ready, contract_version=1.1.0`。
- **完成判定**：工具在真实 stdio 会话中可调用，参数非法时不执行 SQL。
- **回滚**：revert T2（服务回到只有 `health`）。

## T3 · 查询计划单元测试

- **目标**：把 SQL 生成钉死，防止后续改动引入注入或不一致。
- **前置**：T2。
- **允许修改**：`tests/unit/test_spatial_query_plan.py`（新增）。
- **交付**（至少 12 条）：
  1. 空条件 → `WHERE 1=1`；
  2. `IN` 列表占位符数量与参数顺序；
  3. `gte/gte,lte/gt,lt` 四种边界生成的片段；
  4. 同侧双边界在契约层已拒绝（构造层不可达）；
  5. `order_by` 四个枚举 → 固定片段；`descending` 只影响 `DESC`；
  6. `group_by` 两种枚举 + 聚合列映射；
  7. 注入值（`"'; DROP TABLE plots; --"`）作为**参数**出现，SQL 文本中不出现该字符串；
  8. `limit` 进入参数而非 SQL 文本。
- **验收**：`pytest tests/unit/test_spatial_query_plan.py -q` → 全绿；断言 SQL 快照与参数列表。
- **完成判定**：任何"字符串拼接取值"的改动都会让测试失败。
- **回滚**：删测试文件即可，不影响实现。

## T4 · 工具级集成测试

- **目标**：证明 client ↔ server ↔ SQLite 的完整链路满足 AC-1..AC-9。
- **前置**：T2、T3。
- **允许修改**：`tests/integration/test_spatial_metrics_tool.py`（新增）、`pytest.ini` 标记（如需）。
- **交付**：用 `tmp_path` 建库、起服务、逐条断言：AC-1 单地块 / AC-2 六地块金标 / AC-3 开闭 / AC-4 截断与排序 / AC-5 聚合 / AC-6 无结果 / AC-7 库缺失 / AC-8 只读 / AC-9 非法参数。
- **验收**：`pytest tests/integration/test_spatial_metrics_tool.py -q -m mcp` → 全绿；不触碰 `data/spatial/`（用临时目录）。
- **完成判定**：9 条 AC 全部有独立断言，且 AC-7 的错误码断言到 `SPATIAL_DATA_UNAVAILABLE`。
- **回滚**：删测试文件。

## T5 · 客户端识别服务端 envelope

- **目标**：落实 plan §7.1——工具级 envelope 由服务端产出，客户端只做校验与传输层合成。
- **前置**：T2（服务端已返回 envelope）。
- **允许修改**：`app/mcp/client.py`、`tests/unit/test_mcp_client.py`。
- **交付**：
  1. 收到含 `ok/meta` 的载荷 → `ToolOutcome.model_validate` 校验；`meta.source` 与配置不符 → `MCP_SCHEMA_MISMATCH`；
  2. 裸 data（旧格式）仍包装为 `ok=true`（向后兼容，便于策略服务未升级）；
  3. 传输失败路径不变。
- **验收**：`pytest tests/unit/test_mcp_client.py -q` → 全绿（新增 3 条：合法 envelope、错误 envelope 透传、source 不匹配）。
- **完成判定**：错误码从服务端一路透传到调用方，不被客户端改写。
- **回滚**：revert T5，服务端 envelope 会被当成 data 包一层（需同时 revert T2 才安全）。

## T6 · app 接入（适配器 + 装配 + 降级）

- **目标**：`query_spatial_metrics` 出现在 `ToolRegistry` 中，Planner/Executor 无需改动即可使用。
- **前置**：T5。
- **允许修改/新增**：`app/mcp/tools.py`（新增）、`app/services/container.py`、`app/tools/__init__.py`（仅惰性导出）、`tests/unit/test_mcp_tool_adapter.py`、`tests/integration/test_mcp_tool_registry.py`。
- **交付**：
  1. `MCPToolAdapter(Tool)`：显式 `input_model`（`{"query_spatial_metrics": SpatialQuery}`），`ToolOutcome → ToolResult`；
  2. 容器启动连接服务、注册适配器、`aclose()` 释放；连接失败 → `warning` 日志 + 不注册 + 不阻断启动；
  3. 无对应 `input_model` 的工具跳过注册并记 warning（禁止无类型工具）；
  4. `app/tools/__init__.py` 改为惰性导出（与 `app/mcp` 同法），否则导入适配器会连带加载检索栈。
- **验收**：
  - `pytest tests/unit/test_mcp_tool_adapter.py -q`（假客户端：成功/失败/截断三种映射）；
  - `pytest tests/integration/test_mcp_tool_registry.py -q -m mcp`（真实服务：`registry.get("query_spatial_metrics").run(...)` 返回 `ToolResult(success=True)`）；
  - `python -c "import app.mcp.tools"` → 无重型依赖导入。
- **完成判定**：Planner 的工具目录里能看到该工具描述（用 `_tool_catalog()` 断言，不需要 LLM）。
- **回滚**：revert T6；服务端不受影响。

## T7 · 删除被替代的假 MCP（单提交）

- **目标**：清理 `runtime.py` / `adapter.py` 及其引用，避免两套 MCP 并存。
- **前置**：T6。
- **允许修改**：删除 `app/mcp/runtime.py`、`app/mcp/adapter.py`、`tests/unit/test_mcp.py`；修改 `app/mcp/__init__.py`（去掉惰性再导出）、`app/services/container.py`（删 `merge_mcp_tools` 块）、`app/agents/nodes/executor.py`（`READ_FALLBACKS` 删两条）、`app/tools/knowledge_tools.py`（描述去掉 `mcp_store_hours` / `mcp_warehouse_cutoff` 提及）、`app/prompts/*`（如有提及）。
- **交付**：删除 + 引用清理；`.sdd/migration-register.md` 将 M-029/M-030/M-031 标为"已删除（T7）"。
- **验收**：
  - `grep -R "call_mcp_tool\|MCPToolProxy\|LOCAL_CATALOG\|merge_mcp_tools" app/ tests/` → 空；
  - `pytest tests/unit/test_mcp_client.py tests/unit/test_mcp_tool_adapter.py -q` → 全绿；
  - `python -c "import app.services.container"` 若环境缺依赖，则退化为 `python -m compileall app/` + grep 检查（在报告中标注 [未验证]）。
- **完成判定**：仓库内不再存在"假 MCP"符号；旧测试文件已由新测试替代。
- **回滚**：`git revert` T7（单提交，删除与引用清理在同一提交内）。

## T8 · 回归、文档与登记

- **目标**：收口，确保 B2 批次与 M2 里程碑的台账一致。
- **前置**：T7。
- **允许修改**：`.sdd/roadmap.md`、`.sdd/migration-register.md`、`specs/F2-spatial-metrics/*`（状态）。
- **交付**：
  1. 全量可跑测试：契约 + 构建 + MCP + F2（记录实际命令与结果）；
  2. `migration-register` 状态更新（M-029/M-030/M-031 → 已删除；M-024/M-025 描述类改动标注）；
  3. `roadmap` M2 行更新（F2 完成、F1 待启动）；R10/R1 无变化则注明；
  4. 交付报告四态（已实现/已验证/未验证/不适用）。
- **验收**：报告中的每条"已验证"都附命令与输出摘要；不跑全量 154 项就**不得**声称"全量通过"。
- **完成判定**：G3 之后的首个可验收增量闭合。

---

## 明确不在本任务集内

| 项 | 归属 |
|:--|:--|
| 自然语言 → 参数（"居住用地""容积率超过 2"） | F4 |
| 反思/拒答策略（结果不足时补查） | F4 |
| 前端地块表格与版本展示 | F5 |
| 剩余电商工具/ORM/知识库删除 | F6（B2–B5） |
| 政策检索 `search_urban_policy` | F1 |
