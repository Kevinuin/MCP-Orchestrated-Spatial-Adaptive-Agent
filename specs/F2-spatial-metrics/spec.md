# F2 · 空间指标查询（query_spatial_metrics）业务规范

> 版本：v1.0（G3 已批准；T0–T8 已实现）· 所属里程碑：M2 · 最后更新：2026-12-08
> 上位文档：[mission.md](../../.sdd/mission.md)（S2/S3/S5）、[spatial-data-contract.md](../shared/spatial-data-contract.md)、[tool-contract.md](../shared/tool-contract.md)、[global-standards.md](../../.sdd/global-standards.md)
> 下游文档：[plan.md](plan.md)、[tasks.md](tasks.md)

---

## 1. 目标与范围

**目标**：让系统能对地块级空间指标做**精确、可复现、可溯源**的条件查询，包括多条件组合过滤与分组聚合，并把结果作为证据（`SpatialFact`）交给编排层。

**范围内**：按 `plot_id`、区县、用地性质、面积区间、绿地率区间、容积率区间过滤；排序与分页（`limit`）；按区县/用地性质分组聚合；版本与截面回显；"无结果"与"不可用"的区分。
**范围外**：自然语言到查询参数的转换（F4 路由/规划）、GIS 空间运算、写操作、多期时序、跨库关联（政策库）。

> 边界说明：本功能只对**已结构化的参数**负责。用户口语（"居住用地""容积率超过 2"）到 `land_use_in=["R1","R2"]`、`far.gt=2.0` 的映射由 F4 承担；F2 的验收以"给定参数 → 正确结果"为准，另加一条受控的端到端用例（见 §8 S2-E2E，标记为 F4 依赖）。

## 2. 用户与场景

| 角色 | 场景 | 关心什么 |
|:--|:--|:--|
| 城市研究者 | 找出某区绿地率偏低的地块清单 | 结果完整、阈值语义准确（严格/非严格） |
| 规划分析人员 | 排查高容积率 + 低绿地的居住用地 | 组合条件必须 AND，不能悄悄放宽 |
| 政策评估人员 | 对比不同区县的平均绿地率 | 聚合口径明确、单位一致 |

### 2.1 场景清单

| ID | 场景 | 优先级 |
|:--|:--|:--:|
| S1 | 单地块单指标：`PLOT-0007 的绿地率是多少？` | P0 |
| S2 | **多条件过滤（核心）**：`找出全区容积率 > 2.0 且绿地率 < 30% 的居住用地` | P0 |
| S3 | 阈值包含性：`绿地率 ≤ 30% 的地块`（含 0.30）与 `< 30%`（不含）必须不同 | P0 |
| S4 | 分组聚合：`各区平均绿地率与地块数` | P1 |
| S5 | 截断可见：命中 37 个只返回 10 个时，必须报告"还有 27 个" | P0 |
| S6 | 不可用与无结果区分：库缺失 ≠ 该条件下没有地块 | P0（对应 mission S5） |

## 3. 业务规则

| ID | 规则 |
|:--|:--|
| BR1 | 所有条件按 **AND** 组合；不支持的字段名直接报错，**不得忽略未知条件**（防止"拼错字段 → 返回全量"）。 |
| BR2 | 阈值语义必须显式：`gte/lte` 为闭区间，`gt/lt` 为开区间；`绿地率 < 30%` 用 `lt=0.30`，`≤ 30%` 用 `lte=0.30`。契约层禁止同时给同侧两个边界。 |
| BR3 | `plot_ids` 与 `filters` 同时出现时仍为 AND；都为空时允许（返回排序后的前 `limit` 条）。 |
| BR4 | `limit` 默认 10，上限 50；超过上限**拒绝**而不是静默截断。`matched_count` 必须是"过滤后总数"，与 `limit` 无关。 |
| BR5 | 命中数 > 返回数时 `truncated=true`，且回答必须能说明"还有多少条未显示"。 |
| BR6 | 结果必须回显 `dataset_version` 与 `as_of`；数值进入证据链后**不得二次取整**。 |
| BR7 | 绿地率一律以比例存储与返回（0.30 = 30%）；百分比只在展示层转换。 |
| BR8 | 查询成功但无匹配 = 成功（`ok=true, rows=[], matched_count=0`）；库缺失/不可读 = `SPATIAL_DATA_UNAVAILABLE`。两者文案与错误码不得混用。 |
| BR9 | 只读：工具**不得**产生任何写操作；连接使用 `mode=ro`。 |
| BR10 | 聚合仅在指定 `group_by` 时返回；`group_by` 无 `aggregates` 视为非法请求。全局聚合（无 `group_by`）使用 `group_key="__all__"`。 |

### 3.1 用地性质代码（F2 只接受代码，不接受中文）

| 代码 | 含义 | 备注 |
|:--|:--|:--|
| `R1` / `R2` | 一类 / 二类居住用地 | "居住用地" = `["R1","R2"]` |
| `G1` | 公共绿地 | 绿地率考核口径不同（≥70%） |
| `M0` | 工业用地（示例口径） | — |
| `B1` | 商业用地 | — |
| `C2` | 公共设施用地 | — |

> 中文→代码的映射属于 F4 的意图/规划职责；本表仅作为 F4 的对齐依据。

## 4. 核心场景详解（S2）

**输入（结构化参数）**

```json
{
  "filters": {
    "land_use_in": ["R1", "R2"],
    "green_ratio": {"lt": 0.30},
    "far": {"gt": 2.0}
  },
  "order_by": "far",
  "descending": true,
  "limit": 20
}
```

**期望输出（基于 40 行示例数据，数据集版本 2026.01）**

| 项 | 期望 |
|:--|:--|
| 命中清单 | `PLOT-0002, PLOT-0005, PLOT-0009, PLOT-0019, PLOT-0026, PLOT-0031`（共 6 个） |
| 排除验证 | `PLOT-0016`（绿地率恰为 0.30，不满足 `< 0.30`）、`PLOT-0012`（容积率 1.6，不满足 `> 2.0`）、`PLOT-0003`（用地性质 G1） |
| 排序 | 按 `far` 降序：`PLOT-0019 (2.90) > PLOT-0009 (2.60) > PLOT-0005 (2.40) > PLOT-0031 (2.30) > PLOT-0026 (2.20) > PLOT-0002 (2.10)` |
| 元数据 | `matched_count=6, returned_count=6, truncated=false, dataset_version="2026.01", as_of="2026-06-30"` |

> 该用例同时钉死三件事：组合条件是 AND、两个阈值都是**严格**不等、结果可按数值排序。它是 S2 的唯一金标，不允许"大概对"。

## 5. 异常与边界

| ID | 情况 | 期望 |
|:--|:--|:--|
| E1 | 未知字段（如 `greenratio`） | `INVALID_TOOL_ARGUMENTS`，消息指出未知字段；**不执行查询** |
| E2 | `gte > lte` 或同侧给了两个边界（`gte` 与 `gt` 同时出现） | `INVALID_TOOL_ARGUMENTS` |
| E3 | `limit=0` 或 `limit=51` | `INVALID_TOOL_ARGUMENTS`（不静默裁剪） |
| E4 | 非法 `plot_id`（`PLOT-7`） | `INVALID_TOOL_ARGUMENTS`，指出第一个非法值 |
| E5 | 数据库文件缺失 / 表结构不符 | `SPATIAL_DATA_UNAVAILABLE`（可重试），健康检查同样报告 |
| E6 | 查询命中 0 条 | `ok=true, rows=[], matched_count=0`，回答"该条件下没有地块" |
| E7 | 结果超过 `limit` | `truncated=true`，`matched_count` 为真实总数 |
| E8 | 请求超时（客户端 5s） | 客户端返回 `MCP_TIMEOUT`；不产生半截结果 |

## 6. 与上游契约的关系：两处契约增量（需 G3 一并批准）

用户示例中的"**容积率 > 2.0**"暴露了 v1.0.0 契约的两个缺口。本功能不能绕过它们，必须在契约层修正：

### C1 · 新增 `far`（容积率）字段

| 项 | 内容 |
|:--|:--|
| 变更 | `plots.far` REAL NOT NULL，`0 < far <= 20`，保留 2 位小数；`SpatialFact.far`、`SpatialFilters.far`、`order_by` 新增 `"far"`、`aggregates` 新增 `"mean_far"` |
| 为什么必须 | 没有容积率就无法满足 S2；用绿地率或面积近似替代属于伪造指标 |
| 影响面 | `mosaa_contracts/spatial.py`、`scripts/build_spatial_db.py`、40 行 fixture、JSON Schema 导出、契约测试、F2 服务端 |
| 兼容性 | **breaking**（新增必填字段）→ 空间契约 **2.0.0**；唯一消费方在仓库内，无外部调用方 |

### C2 · 区间支持开闭语义（`gt` / `lt`）

| 项 | 内容 |
|:--|:--|
| 变更 | `AreaRange` / `GreenRatioRange` 新增 `FarRange`，三者均增加可选 `gt` / `lt`；校验：同侧只能给一个（`gte` xor `gt`，`lte` xor `lt`）；两侧同时存在时要求"下界 < 上界"，相等时仅当两侧都闭（如 `gte=0.3, lte=0.3`）才合法 |
| 为什么必须 | "低于 30%" 若用 `lte=0.30` 会把 0.30 也纳入，直接违反政策文本口径（S3） |
| 影响面 | 契约模型、SQL 片段生成、契约测试、`specs/shared/spatial-data-contract.md` §5 |
| 兼容性 | 新增可选字段，旧请求仍合法；与 C1 合并为 **2.0.0** 发布 |

> 两处改动都会同步更新 `specs/shared/spatial-data-contract.md`、`specs/shared/tool-contract.md`（后者版本 → 1.1.0，仅因引用的空间契约变化，envelope 不变）与 `mosaa_contracts/schema/*.json`。

## 7. 验收标准（Given / When / Then）

**AC-1 单地块查询**
Given 数据集为 2026.01（40 行），When 查询 `plot_ids=["PLOT-0007"]`，Then 返回 1 行，`green_ratio=0.56`、`area_m2=22100.0`、`land_use="G1"`，且 `dataset_version="2026.01"`。

**AC-2 多条件组合（S2 金标）**
Given 同上，When 查询 `land_use_in=["R1","R2"], green_ratio.lt=0.30, far.gt=2.0`，Then 返回 6 个地块且 ID 集合恰为 §4 所列，`matched_count=6`，`truncated=false`。

**AC-3 开闭区间**
Given 同上，When 分别查询 `green_ratio.lte=0.30` 与 `green_ratio.lt=0.30`，Then 前者包含 `PLOT-0016`、`PLOT-0035`，后者不包含。

**AC-4 排序与截断**
Given 同上，When 查询 `filters={}`、`order_by="green_ratio"`、`limit=5`，Then 返回 5 行、按绿地率升序，`matched_count=40`、`truncated=true`。

**AC-5 分组聚合**
Given 同上，When 查询 `group_by="district", aggregates=["count","mean_green_ratio"]`，Then 返回 4 组、每组 `count=10`，`mean_green_ratio` 与直接计算一致（误差 < 1e-6）。

**AC-6 无结果**
Given 同上，When 查询 `filters={green_ratio: {gt: 0.99}}`，Then `ok=true`、`rows=[]`、`matched_count=0`，且错误码为空。

**AC-7 不可用**
Given 数据库文件被移走，When 调用工具，Then `ok=false`、`error.code=SPATIAL_DATA_UNAVAILABLE`、`retryable=true`，且不返回任何"空结果"。

**AC-8 只读**
Given 任何调用，When 检查数据库文件，Then 无写入（WAL/SHM 不产生持久写；连接以 `mode=ro` 打开），对同一文件的外部写尝试依然被拒。

**AC-9 非法请求**
Given 未知字段 `greenratio`、`limit=51`、`gte>lte`、同侧双边界四种情况，When 调用，Then 均返回 `INVALID_TOOL_ARGUMENTS` 且**未执行 SQL**（审计日志可证）。

**AC-10 端到端（F4 依赖，允许标记 xfail 至 F4 完成）**
Given 用户原始问题"找出全区容积率>2.0且绿地率<30%的居住用地"，When 经路由与规划产出参数并调用本工具，Then 返回 AC-2 的集合，回答中每个数值都能回显 `dataset_version`。

## 8. 非目标

1. 不做自然语言解析（F4）；不做"居住用地"等中文到代码的映射（F4，本规范 §3.1 仅作对齐）。
2. 不做 GIS（缓冲区、邻接、叠加），不含几何列。
3. 不做写操作、缓存、多期对比、跨库 join。
4. 不做前端展示（F5）；本轮只到 API/工具层。
5. 不删除与本功能无关的电商资产（见 tasks T7 的删除范围）。

## 9. 待 Owner 裁定（G3 时确认）

| ID | 问题 | 建议 |
|:--|:--|:--|
| Q1 | "全区"是否理解为**不限定区县**（返回全市 4 个区）？ | 是；若指某一区，F4 会传 `district_in=["杨浦区"]` |
| Q2 | `>` / `<` 是否确认为**严格**不等（0.30 不算"低于 30%"）？ | 是，与政策文本"低于"一致（S3 已按此设计） |
| Q3 | 是否接受把容积率 `far` 作为**必填**字段并入契约（2.0.0）？ | 接受；缺容积率就无法回答 S2 |
| Q4 | 删除旧代码的范围是否限于"被本功能替代的假 MCP"，其余电商资产留给 F6 批次？ | 是；否则 M2 结束时会出现"删了一半、测试全红"的不可运行状态 |

## 10. 交付边界（与 F4/F5 的分工）

| 能力 | F2 | F4 | F5 |
|:--|:--:|:--:|:--:|
| 参数 → SQL → 结果 | ✅ | | |
| MCP 工具可被客户端调用 | ✅ | | |
| 请求进注册表、可被 Planner 选中 | ✅ | | |
| 中文问题 → 参数（含"居住用地"映射） | | ✅ | |
| 反思"结果是否够用"、拒答 | | ✅ | |
| 前端展示地块表格与版本 | | | ✅ |
