"""Unit tests for the SQL planner (no database involved).

These tests pin the generated SQL text and parameter order: any change that
starts interpolating values, reorders filters, or drops a condition fails here
before it can reach a database.
"""

from __future__ import annotations

import pytest

from mcp_servers.spatial_metrics.query import PlanError, build_plan, build_where
from mosaa_contracts.spatial import (
    AreaRange,
    FarRange,
    GreenRatioRange,
    SpatialFilters,
    SpatialQuery,
)


def test_empty_query_uses_neutral_where() -> None:
    plan = build_plan(SpatialQuery())
    assert plan.where_sql == "1=1"
    assert plan.params == ()
    assert plan.count_sql == "SELECT COUNT(*) AS matched FROM plots WHERE 1=1"
    assert plan.order_sql == "plot_id ASC"
    assert plan.limit == 10
    assert plan.select_sql.endswith("ORDER BY plot_id ASC LIMIT ?")
    assert plan.select_params == (10,)
    assert plan.aggregate_sql is None


def test_plot_ids_are_bound_not_interpolated() -> None:
    plan = build_plan(SpatialQuery(plot_ids=["PLOT-0007", "PLOT-0002"]))
    assert plan.where_sql == "plot_id IN (?, ?)"
    assert plan.params == ("PLOT-0007", "PLOT-0002")
    assert "PLOT-0007" not in plan.select_sql


def test_in_filters_are_anded_in_a_stable_order() -> None:
    query = SpatialQuery(filters=SpatialFilters(district_in=["杨浦区"], land_use_in=["R1", "R2"]))
    where_sql, params = build_where(query)
    assert where_sql == "district IN (?) AND land_use IN (?, ?)"
    assert params == ("杨浦区", "R1", "R2")


def test_inclusive_range_operators() -> None:
    query = SpatialQuery(
        filters=SpatialFilters(
            area_m2=AreaRange(gte=1000, lte=20000),
            green_ratio=GreenRatioRange(gte=0.2, lte=0.3),
        )
    )
    where_sql, params = build_where(query)
    assert where_sql == ("area_m2 >= ? AND area_m2 <= ? AND green_ratio >= ? AND green_ratio <= ?")
    assert params == (1000, 20000, 0.2, 0.3)


def test_exclusive_range_operators() -> None:
    """AC-2: 'far > 2.0' and 'green_ratio < 0.30' must never become >= / <=."""
    query = SpatialQuery(
        filters=SpatialFilters(
            land_use_in=["R1", "R2"],
            green_ratio=GreenRatioRange(lt=0.30),
            far=FarRange(gt=2.0),
        )
    )
    where_sql, params = build_where(query)
    assert where_sql == "land_use IN (?, ?) AND green_ratio < ? AND far > ?"
    assert params == ("R1", "R2", 0.30, 2.0)


def test_ordering_and_limit() -> None:
    plan = build_plan(SpatialQuery(order_by="far", descending=True, limit=5))
    assert plan.order_sql == "far DESC"
    assert plan.limit == 5
    assert plan.select_params == (5,)


def test_grouped_aggregates() -> None:
    query = SpatialQuery(
        group_by="district",
        aggregates=["count", "mean_green_ratio", "mean_far"],
    )
    plan = build_plan(query)
    assert plan.group_expr == "district"
    assert plan.aggregate_exprs == (
        "COUNT(*) AS count",
        "AVG(green_ratio) AS mean_green_ratio",
        "AVG(far) AS mean_far",
    )
    sql = plan.aggregate_sql
    assert sql is not None
    assert "SELECT district AS group_key" in sql
    assert "GROUP BY district" in sql
    assert sql.endswith("WHERE 1=1 GROUP BY district")
    # aggregates use the same bound parameters as the row query
    assert plan.params == ()


def test_global_aggregate_uses_all_key_without_group_by() -> None:
    plan = build_plan(SpatialQuery(aggregates=["count"]))
    assert plan.group_expr is None
    sql = plan.aggregate_sql
    assert sql is not None
    assert "'__all__' AS group_key" in sql
    assert "GROUP BY" not in sql


def test_injection_value_stays_a_parameter() -> None:
    evil = "'; DROP TABLE plots; --"
    query = SpatialQuery(filters=SpatialFilters(district_in=[evil]))
    plan = build_plan(query)
    assert plan.select_sql.count("?") == 2  # district filter + limit
    assert "DROP TABLE" not in plan.select_sql
    assert "DROP TABLE" not in plan.count_sql
    assert evil in plan.params


def test_unknown_order_column_is_rejected() -> None:
    # Bypass model validation to prove the planner itself refuses unknown columns.
    rogue = SpatialQuery.model_construct(
        plot_ids=[],
        filters=SpatialFilters(),
        group_by=None,
        aggregates=[],
        order_by="green_ratio; DROP TABLE plots",
        descending=False,
        limit=10,
    )
    with pytest.raises(PlanError):
        build_plan(rogue)


def test_unknown_group_and_aggregate_are_rejected() -> None:
    rogue_group = SpatialQuery.model_construct(
        plot_ids=[],
        filters=SpatialFilters(),
        group_by="district; DROP TABLE plots",
        aggregates=["count"],
        order_by="plot_id",
        descending=False,
        limit=10,
    )
    with pytest.raises(PlanError):
        build_plan(rogue_group)

    rogue_agg = SpatialQuery.model_construct(
        plot_ids=[],
        filters=SpatialFilters(),
        group_by="district",
        aggregates=["count); DROP TABLE plots; --"],
        order_by="plot_id",
        descending=False,
        limit=10,
    )
    with pytest.raises(PlanError):
        build_plan(rogue_agg)
