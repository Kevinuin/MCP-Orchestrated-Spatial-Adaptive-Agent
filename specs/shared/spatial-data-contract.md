# 共享契约：空间指标数据（Spatial Data Contract）

> 契约版本：**1.0.0** · 状态：**G2 已批准（2026-12-07）** · 最后更新：2026-12-07
> 上位文档：[mission.md](../../.sdd/mission.md)、[tech-stack.md](../../.sdd/tech-stack.md) · 同级契约：[tool-contract.md](tool-contract.md)
> 下游消费方：`mosaa_contracts/`（代码）、F2 `query_spatial_metrics`（MCP 服务）、F5 前端展示、F2 的契约测试
> 状态标记见 [global-standards.md §0](../../.sdd/global-standards.md)。

---

## 1. 目的与范围

本文定义 **地块级空间指标** 的唯一数据契约：字段、类型、单位、口径、查询与结果的 JSON 形状、错误语义与版本规则。

**范围内**：`plots` 数据集的列定义、按条件过滤与简单聚合的请求/响应形状、只读约束、数据集版本字段。
**范围外**（明确不做，改动需走契约变更流程）：几何图形与空间运算（邻接、缓冲区、叠加）、地址与坐标、多期时序比较、任意 SQL、写操作。

> 依据 mission 非目标 1/2：不做 GIS 渲染、不做地理编码。本契约因此**不含任何几何列**；`plot_id` 是唯一空间锚点。

## 2. 数据集与物理形态

| 项 | 规定 |
|:--|:--|
| 权威数据源（入库） | `data/fixtures/plots.csv`（UTF-8，逗号分隔，首行表头，人可读可 diff） |
| 运行时数据库 | `data/spatial/spatial_metrics.db`（**gitignored**，由 `scripts/build_spatial_db.py` 生成） |
| 生成方式 | 只允许由脚本从 CSV 重建；**禁止手工改库**，禁止把 db 文件提交进仓库 |
| 连接方式 | SQLite `file:...?mode=ro&uri=true`（只读）。只读是**验证项**：写入必须失败 |
| 表名 | `plots`（唯一业务表；如需索引，仅允许 `PRIMARY KEY` 与 `district` 索引） |
| 行数（M1 样例） | 30–50 行，覆盖 ≥3 个 `district`、≥3 种 `land_use`、绿地率跨越 0.10–0.80 |
| 数据性质 | 样例数据必须在文件头与回答中标注"示例数据，非真实统计" |

## 3. 标识与命名规则

| 字段 | 规则 | 示例 |
|:--|:--|:--|
| `plot_id` | 正则 `^PLOT-[0-9]{4}$`，全局唯一、不可变 | `PLOT-0007` |
| `district` | 中文行政区/片区名，长度 2–32，无空格；同一数据集内取值集合固定 | `杨浦区` |
| `land_use` | 国标用地分类代码，正则 `^[A-Z][0-9]?$` | `R2`、`G1`、`M0` |
| `dataset_version` | `^\d{4}\.\d{2}$`（年份.序号），整体唯一、随每次数据重建递增 | `2026.01` |

## 4. 字段严格定义

所有列 **NOT NULL**。缺测行**不得**进入数据集（不允许用 NULL/空串占位）。

| 列 | SQLite 类型 | 应用层类型 | 约束 | 单位/口径 | 示例 |
|:--|:--|:--|:--|:--|:--|
| `plot_id` | TEXT | `str` | PK；`^PLOT-[0-9]{4}$` | — | `PLOT-0007` |
| `district` | TEXT | `str` | 长度 2–32 | — | `杨浦区` |
| `area_m2` | REAL | `float` | `0 < x <= 1_000_000`；有效数字 ≥1 | **平方米**，非公顷、非亩 | `18450.75` |
| `green_ratio` | REAL | `float` | `0.0 <= x <= 1.0` | **小数比例**（0.35 表示 35%），**禁止存百分数** | `0.35` |
| `land_use` | TEXT | `str` | `^[A-Z][0-9]?$` | 用地分类代码 | `R2` |
| `as_of` | TEXT | `date`（ISO-8601） | `^\d{4}-\d{2}-\d{2}$`；不得晚于今天 | 数据截面日期 | `2026-06-30` |
| `dataset_version` | TEXT | `str` | `^\d{4}\.\d{2}$`；同表内唯一 | 数据集版本 | `2026.01` |

### 4.1 数值精度与展示规则

1. **存储即真值**：`area_m2` 保留至多 2 位小数，`green_ratio` 保留至多 4 位小数；写入前四舍五入到该精度。
2. **证据不二次取整**：进入回答证据链（`SpatialFact`）的数值必须与数据库值**完全一致**，不得在契约层再取整。
3. **展示层才转百分比**：`green_ratio` 只在最终渲染时转为 `x * 100` 并保留 1 位小数，且必须同时展示"%"与原始比例字段名，避免 0.35 被读成 35。
4. **越界即错误**：`green_ratio > 1`、`area_m2 <= 0`、`as_of` 非法 → 数据集校验失败，**不得静默裁剪或截断**。

## 5. 查询请求契约 `SpatialQuery`

语义：`filters` 内所有条件 **AND** 组合；`plot_ids` 与 `filters` 同时出现时也是 AND。未知字段一律拒绝（strict）。

```json
{
  "type": "object",
  "additionalProperties": false,
  "properties": {
    "plot_ids": {
      "type": "array",
      "items": {"type": "string", "pattern": "^PLOT-[0-9]{4}$"},
      "maxItems": 50,
      "description": "精确查询；与 filters 为 AND 关系"
    },
    "filters": {
      "type": "object",
      "additionalProperties": false,
      "properties": {
        "district_in": {"type": "array", "items": {"type": "string", "minLength": 2, "maxLength": 32}, "maxItems": 10},
        "land_use_in": {"type": "array", "items": {"type": "string", "pattern": "^[A-Z][0-9]?$"}, "maxItems": 10},
        "area_m2": {"$ref": "#/$defs/range_m2"},
        "green_ratio": {"$ref": "#/$defs/range_ratio"}
      }
    },
    "group_by": {"type": "string", "enum": ["district", "land_use"], "description": "仅分组统计时使用"},
    "aggregates": {
      "type": "array",
      "items": {"type": "string", "enum": ["count", "mean_green_ratio", "total_area_m2", "min_green_ratio", "max_green_ratio"]},
      "maxItems": 5
    },
    "order_by": {"type": "string", "enum": ["plot_id", "area_m2", "green_ratio"], "default": "plot_id"},
    "descending": {"type": "boolean", "default": false},
    "limit": {"type": "integer", "minimum": 1, "maximum": 50, "default": 10}
  },
  "$defs": {
    "range_m2": {
      "type": "object", "additionalProperties": false,
      "properties": {"gte": {"type": "number", "minimum": 0}, "lte": {"type": "number", "minimum": 0}},
      "description": "闭区间；只给一侧表示单边约束"
    },
    "range_ratio": {
      "type": "object", "additionalProperties": false,
      "properties": {"gte": {"type": "number", "minimum": 0, "maximum": 1}, "lte": {"type": "number", "minimum": 0, "maximum": 1}},
      "description": "闭区间；单位是比例（0.30 表示 30%）"
    }
  }
}
```

### 5.1 请求校验规则

| 情形 | 处理 |
|:--|:--|
| `plot_ids` 与 `filters` 都缺失 | 允许；返回按 `order_by` 排序的前 `limit` 条（用于"列几个地块"这类问题） |
| `gte > lte` | 拒绝：`INVALID_TOOL_ARGUMENTS`（不自动交换） |
| `limit` 缺省 | 取 10；上限 50，超过即拒绝（不静默截断） |
| `group_by` 有值但 `aggregates` 为空 | 拒绝：分组无意义（避免"分组了但没给指标"的歧义） |
| 未知字段 / 多余字段 | 拒绝（strict schema），防止上游悄悄传拼写错误的过滤条件 |
| `plot_ids` 含非法格式 | 拒绝，并指出第一个非法值（不回显全部 50 个） |

## 6. 结果契约 `SpatialQueryResult`

```json
{
  "query_echo": { "...": "原样回显规范化后的 SpatialQuery（便于审计与前端复现）" },
  "rows": [
    {
      "plot_id": "PLOT-0007",
      "district": "杨浦区",
      "area_m2": 18450.75,
      "green_ratio": 0.35,
      "land_use": "R2",
      "as_of": "2026-06-30",
      "dataset_version": "2026.01"
    }
  ],
  "matched_count": 37,
  "returned_count": 10,
  "truncated": true,
  "aggregates": [
    {"group_key": "杨浦区", "count": 12, "mean_green_ratio": 0.2814, "total_area_m2": 201334.5}
  ],
  "dataset_version": "2026.01",
  "as_of": "2026-06-30",
  "elapsed_ms": 3.2
}
```

| 字段 | 类型 | 约定 |
|:--|:--|:--|
| `matched_count` | int | 过滤后总条数（**不受 limit 影响**） |
| `returned_count` | int | 实际返回条数 = `len(rows)` |
| `truncated` | bool | `matched_count > returned_count` 时必须为 `true`，供反思节点判断"是否需要缩小范围再查" |
| `aggregates` | array | 仅在请求带 `group_by` 时非空；`group_key` 为被分组的取值 |
| `dataset_version` / `as_of` | str / date | 顶层回显，保证即使 `rows` 为空也能说明"基于哪个版本答的" |
| `elapsed_ms` | float | 服务端耗时，用于指标与超时诊断 |

### 6.1 "无结果"与"不可用"必须区分（对应 mission S5）

| 情形 | 响应 | 上层行为 |
|:--|:--|:--|
| 查询成功但无匹配 | `ok=true`，`rows=[]`，`matched_count=0` | 回答"该条件下没有地块"，**不得**说"数据不可用" |
| 数据库文件缺失 / 连接失败 / 表结构不符 | `ok=false`，`error.code=SPATIAL_DATA_UNAVAILABLE` | 明确报告能力不可用，触发降级说明 |
| 查询到但 `plot_id` 不存在（按 id 查） | 同上"无匹配"语义，**不报错** | 回答"未找到该地块" |
| 返回值不符合本契约（缺字段、类型错误） | 客户端侧 `MCP_SCHEMA_MISMATCH` | 视为工具故障，不把脏数据送进回答 |

## 7. 只读与安全约束

1. 连接必须使用 `mode=ro`；`query_spatial_metrics` 服务**不得**持有可写连接。
2. SQL 必须参数化；表名/列名来自白名单常量，禁止字符串拼接。
3. `order_by` 只接受枚举值，禁止自由列名（防注入）。
4. `limit` 上限 50、`plot_ids` 上限 50，防止单次调用拖垮服务。
5. 服务端不得返回文件系统绝对路径；错误消息不含 SQL 语句原文。
6. 数据集校验（§4 精度与越界规则）在构建脚本与服务启动时各执行一次；不通过则拒绝启动。

## 8. 版本与兼容

| 变更类型 | 处理 |
|:--|:--|
| 新增可选字段（如 `plot_name`） | 契约版本 minor +1；旧消费方忽略即可 |
| 语义变更（如 `green_ratio` 改存百分数） | **禁止**；必须新增字段并走 major +1 + 迁移说明 |
| 删除字段 / 改类型 | major +1；同步 `mosaa_contracts/`、F5 前端、契约测试 |
| `dataset_version` 与 `contract_version` 的关系 | **相互独立**：前者是数据批次，后者是 schema 版本；两者都必须出现在结果中，但不得互相替代 |

## 9. Pydantic 模型草案（落地在 `mosaa_contracts/spatial.py`，M1 实现）

```python
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class SpatialRange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    gte: float | None = None
    lte: float | None = None


class SpatialFilters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    district_in: list[str] = Field(default_factory=list, max_length=10)
    land_use_in: list[str] = Field(default_factory=list, max_length=10)
    area_m2: SpatialRange | None = None
    green_ratio: SpatialRange | None = None


class SpatialQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plot_ids: list[str] = Field(default_factory=list, max_length=50)
    filters: SpatialFilters = Field(default_factory=SpatialFilters)
    group_by: Literal["district", "land_use"] | None = None
    aggregates: list[
        Literal["count", "mean_green_ratio", "total_area_m2", "min_green_ratio", "max_green_ratio"]
    ] = Field(default_factory=list, max_length=5)
    order_by: Literal["plot_id", "area_m2", "green_ratio"] = "plot_id"
    descending: bool = False
    limit: int = Field(default=10, ge=1, le=50)

    @model_validator(mode="after")
    def _check(self) -> "SpatialQuery":
        for rng in (self.filters.area_m2, self.filters.green_ratio):
            if rng and rng.gte is not None and rng.lte is not None and rng.gte > rng.lte:
                raise ValueError("range gte must be <= lte")
        if self.group_by and not self.aggregates:
            raise ValueError("group_by requires at least one aggregate")
        return self


class SpatialFact(BaseModel):
    """一条地块事实；进入回答证据链时字段不得删减。"""
    plot_id: str
    district: str
    area_m2: float
    green_ratio: float
    land_use: str
    as_of: date
    dataset_version: str


class SpatialAggregate(BaseModel):
    group_key: str
    count: int
    mean_green_ratio: float | None = None
    total_area_m2: float | None = None
    min_green_ratio: float | None = None
    max_green_ratio: float | None = None


class SpatialQueryResult(BaseModel):
    query_echo: SpatialQuery
    rows: list[SpatialFact]
    matched_count: int
    returned_count: int
    truncated: bool
    aggregates: list[SpatialAggregate] = Field(default_factory=list)
    dataset_version: str
    as_of: date
    elapsed_ms: float
```

## 10. 契约测试清单（F2 `tasks.md` 必须逐条安排）

| # | 测试 | 期望 |
|:--|:--|:--|
| T1 | 按 `plot_id` 精确查询 | 命中 1 行，字段与夹具 CSV 一致 |
| T2 | `green_ratio` 阈值过滤（`lte: 0.30`） | 结果全部 ≤ 0.30，边界值被包含 |
| T3 | `matched_count > limit` | `truncated=true`，`rows` 长度 = limit |
| T4 | 无匹配条件 | `ok=true`、`rows=[]`、`matched_count=0`（不得报错） |
| T5 | `gte > lte` | 拒绝，错误码 `INVALID_TOOL_ARGUMENTS` |
| T6 | 未知字段 `greenratio` | 拒绝（strict），提示未知字段名 |
| T7 | 只读连接写入 | 失败（`readonly database`） |
| T8 | 数据库缺失 | `SPATIAL_DATA_UNAVAILABLE`，且不影响其他工具的调用记录 |
| T9 | `group_by=district` + `count/mean_green_ratio` | 分组数与夹具中 district 数一致，均值误差 < 1e-6 |
| T10 | `limit=51` | 拒绝（不静默截断为 50） |
| T11 | 非法 `plot_id`（`PLOT-7`） | 拒绝并指出第一个非法值 |
| T12 | 契约快照 | `mosaa_contracts` 导出的 JSON Schema 与本文代码块一致 |

## 11. 已裁定问题（G2，2026-12-07）

Owner 已全部裁定，且均已落入 `mosaa_contracts/spatial.py`：

| # | 问题 | 裁定 | 落地位置 |
|:--|:--|:--|:--|
| Q1 | 是否需要多期数据（同一 `plot_id` 多行 `as_of`）？ | **本期不做**：主键保持单列 `plot_id`；多期列入 M5 之后的独立里程碑 | §4 主键与 `SpatialFact`；`validate_dataset` 强制单一 `as_of` |
| Q2 | 是否需要"面积口径"字段？ | **本期只存绿地率结果**；面积口径写入元数据文件，不建列 | `data/fixtures/plots.meta.json` 的 `area_convention` |
| Q3 | `district` 是否对齐行政区划代码？ | **本期用中文名**；后续以可选字段 `district_code` 引入（minor 变更） | `SpatialFilters.district_in` |
| Q4 | 是否允许 `group_by=None` 时返回全局统计？ | **允许**：`aggregates` 非空且 `group_by` 为空时，`group_key` 固定为 `__all__` | `GLOBAL_GROUP_KEY` 常量 + `SpatialQuery` 校验 |
