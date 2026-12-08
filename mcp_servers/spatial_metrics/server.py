"""``spatial_metrics`` MCP server: health + ``query_spatial_metrics``.

The server owns the SQLite file. It answers with a ``ToolOutcome`` envelope
(tool-contract §6.1): successful rows, argument problems and "database missing"
all travel through the same shape, so the orchestrator can degrade deliberately
instead of guessing from prose.
"""

from __future__ import annotations

import os
import time
from datetime import date
from pathlib import Path
from typing import Annotated, Any

from mcp.server.fastmcp import FastMCP
from pydantic import Field

from mcp_servers.common import (
    SourceName,
    configure_logging,
    contract_version,
    error_outcome,
    ok_outcome,
)
from mcp_servers.spatial_metrics.query import build_plan
from mcp_servers.spatial_metrics.repository import SpatialDataUnavailable, SpatialRepository
from mosaa_contracts.spatial import (
    CONTRACT_VERSION as SPATIAL_CONTRACT_VERSION,
    PLOT_ID_PATTERN,
    AggregateKind,
    AggregateName,
    OrderBy,
    SpatialAggregate,
    SpatialFact,
    SpatialFilters,
    SpatialQuery,
    SpatialQueryResult,
)
from mosaa_contracts.tool import ToolErrorCode

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = REPO_ROOT / "data" / "spatial" / "spatial_metrics.db"
SERVICE_NAME: SourceName = "spatial_metrics"

logger = configure_logging()
mcp = FastMCP(SERVICE_NAME)


def database_path() -> Path:
    """Resolve the SQLite path, allowing an env override for tests."""
    return Path(os.environ.get("MOSAA_SPATIAL_DB", str(DEFAULT_DB_PATH))).resolve()


def _elapsed_ms(started: float) -> float:
    return round((time.perf_counter() - started) * 1000, 3)


@mcp.tool(
    name="health",
    description=(
        "服务健康检查。"
        "何时用：客户端启动自检、握手验证、确认指标库是否就绪。"
        "何时不用：查询地块指标（用 query_spatial_metrics）。"
        "无需必填参数。"
        "返回 service、status、contract_version、spatial_contract_version、db_path、"
        "db_exists、rows、dataset_version、as_of；status 不是 ready 时指标查询不可用。"
    ),
)
def health() -> dict[str, Any]:
    started = time.perf_counter()
    path = database_path()
    repo = SpatialRepository(path)
    try:
        repo.validate()
        meta = repo.read_meta()
        status = "ready"
        rows: int | None = _count_all(repo)
    except SpatialDataUnavailable as exc:
        logger.warning("health_degraded reason=%s", exc)
        meta = {}
        status = "missing" if not path.is_file() else "unusable"
        rows = None

    payload = {
        "service": SERVICE_NAME,
        "status": status,
        "contract_version": contract_version(),
        "spatial_contract_version": SPATIAL_CONTRACT_VERSION,
        "db_path": str(path),
        "db_exists": path.is_file(),
        "rows": rows,
        "dataset_version": meta.get("dataset_version"),
        "as_of": meta.get("as_of"),
    }
    logger.info("health_checked status=%s rows=%s", status, rows)
    return ok_outcome(payload, source=SERVICE_NAME, latency_ms=_elapsed_ms(started))


def _count_all(repo: SpatialRepository) -> int:
    meta = repo.read_meta()
    del meta  # only used to prove the file is readable
    return repo.count(_count_plan())


def _count_plan():
    # A query with no filters/counts still goes through the normal planner, so
    # health and the real tool cannot drift apart.
    return build_plan(SpatialQuery(limit=1))


@mcp.tool(
    name="query_spatial_metrics",
    description=(
        "查询地块级空间指标（面积、绿地率、容积率），支持多条件过滤、排序与分组聚合。"
        "何时用：某地块/某区县/某类用地的面积、绿地率、容积率是多少；按阈值筛选地块。"
        "何时不用：问政策条文或义务（那是 search_urban_policy）；不知道地块编号时不要编造。"
        "参数：plot_ids 精确查询（PLOT-0007）；filters 内条件取 AND，district_in 为中文区县名，"
        "land_use_in 为代码（R1/R2/G1/M0/B1/C2）；area_m2/green_ratio/far 各支持 gte/gt/lte/lt，"
        "同侧只能给一个，green_ratio 用小数比例（0.30 表示 30%，'低于 30%' 用 lt=0.30）；"
        "limit 默认 10、最大 50；group_by 只能是 district/land_use 且必须配 aggregates。"
        "返回 rows（地块明细）、matched_count（过滤后总数）、returned_count、truncated、"
        "aggregates（分组统计）以及 dataset_version/as_of（回答必须回显）。"
    ),
)
def query_spatial_metrics(
    plot_ids: list[Annotated[str, Field(pattern=PLOT_ID_PATTERN)]] | None = None,
    filters: SpatialFilters | None = None,
    group_by: AggregateKind | None = None,
    aggregates: list[AggregateName] | None = None,
    order_by: OrderBy = "plot_id",
    descending: bool = False,
    limit: Annotated[int, Field(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    """Flat arguments, exactly as advertised in tool-contract §9."""
    started = time.perf_counter()
    repo = SpatialRepository(database_path())
    try:
        query = SpatialQuery(
            plot_ids=plot_ids or [],
            filters=filters or SpatialFilters(),
            group_by=group_by,
            aggregates=aggregates or [],
            order_by=order_by,
            descending=descending,
            limit=limit,
        )
        repo.validate()
        plan = build_plan(query)
        matched = repo.count(plan)
        rows = repo.fetch(plan)
        aggregate_rows = repo.aggregate(plan) if plan.aggregate_exprs else []
        meta = repo.read_meta()
        result = SpatialQueryResult(
            query_echo=query,
            rows=[SpatialFact.model_validate(row) for row in rows],
            matched_count=matched,
            returned_count=len(rows),
            truncated=matched > len(rows),
            aggregates=[SpatialAggregate.model_validate(row) for row in aggregate_rows],
            dataset_version=meta["dataset_version"],
            as_of=date.fromisoformat(meta["as_of"]),
            elapsed_ms=_elapsed_ms(started),
        )
    except SpatialDataUnavailable as exc:
        logger.warning("spatial_data_unavailable reason=%s", exc)
        return error_outcome(
            ToolErrorCode.SPATIAL_DATA_UNAVAILABLE,
            str(exc),
            source=SERVICE_NAME,
            latency_ms=_elapsed_ms(started),
        )
    except Exception:  # noqa: BLE001 - unexpected failures must not kill the server
        logger.exception("query_failed")
        return error_outcome(
            ToolErrorCode.INTERNAL_TOOL_ERROR,
            "query failed inside the spatial metrics server",
            source=SERVICE_NAME,
            latency_ms=_elapsed_ms(started),
        )

    logger.info(
        "query_completed matched=%s returned=%s truncated=%s aggregates=%s",
        result.matched_count,
        result.returned_count,
        result.truncated,
        len(result.aggregates),
    )
    return ok_outcome(
        result.model_dump(mode="json"),
        source=SERVICE_NAME,
        latency_ms=_elapsed_ms(started),
        dataset_version=result.dataset_version,
        truncated=result.truncated,
    )


def main() -> None:
    logger.info(
        "starting service=%s transport=stdio spatial_contract=%s",
        SERVICE_NAME,
        SPATIAL_CONTRACT_VERSION,
    )
    mcp.run()


if __name__ == "__main__":
    main()
