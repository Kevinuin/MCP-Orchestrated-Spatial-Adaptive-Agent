"""Translate a ``SpatialQuery`` into a safe, parameterised SQL plan.

Pure functions only: no database access, no clock, no logging. Everything that
touches ``sqlite3`` lives in :mod:`mcp_servers.spatial_metrics.repository`, so
the SQL shape can be unit-tested without a database.

Safety model (specs/shared/spatial-data-contract.md §7):

* identifiers (columns, order keys, aggregates) come from **whitelist tables**;
* values are never interpolated - they are appended to ``params`` and bound to
  ``?`` placeholders by sqlite3;
* an unknown identifier raises :class:`PlanError` instead of being ignored,
  because silently dropping a filter returns "all rows" and looks successful.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from mosaa_contracts.spatial import (
    AreaRange,
    FarRange,
    GreenRatioRange,
    SpatialQuery,
)

# ---------------------------------------------------------------------------
# Whitelists. The values on the right are the only identifiers that may ever
# appear in generated SQL; user input is only ever looked up here.
# ---------------------------------------------------------------------------

ORDER_COLUMNS: dict[str, str] = {
    "plot_id": "plot_id",
    "area_m2": "area_m2",
    "green_ratio": "green_ratio",
    "far": "far",
}

GROUP_COLUMNS: dict[str, str] = {
    "district": "district",
    "land_use": "land_use",
}

AGGREGATES: dict[str, str] = {
    "count": "COUNT(*)",
    "mean_green_ratio": "AVG(green_ratio)",
    "total_area_m2": "SUM(area_m2)",
    "min_green_ratio": "MIN(green_ratio)",
    "max_green_ratio": "MAX(green_ratio)",
    "mean_far": "AVG(far)",
}

SELECT_COLUMNS: tuple[str, ...] = (
    "plot_id",
    "district",
    "area_m2",
    "green_ratio",
    "far",
    "land_use",
    "as_of",
    "dataset_version",
)

GLOBAL_GROUP_ALIAS = "__all__"

# Inclusive/exclusive bound -> SQL operator. Order matters: it fixes the order
# of ``params``, which is what the tests snapshot.
_BOUND_OPERATORS: tuple[tuple[str, str], ...] = (
    ("gte", ">="),
    ("gt", ">"),
    ("lte", "<="),
    ("lt", "<"),
)


class PlanError(ValueError):
    """Raised when a query cannot be translated (unknown identifier)."""


@dataclass(frozen=True, slots=True)
class QueryPlan:
    """Everything needed to run one query: no hidden state, no string building later."""

    where_sql: str
    params: tuple[Any, ...]
    order_sql: str
    limit: int
    group_expr: str | None = None
    aggregate_exprs: tuple[str, ...] = ()
    aggregate_aliases: tuple[str, ...] = ()

    @property
    def count_sql(self) -> str:
        return f"SELECT COUNT(*) AS matched FROM plots WHERE {self.where_sql}"

    @property
    def select_sql(self) -> str:
        columns = ", ".join(SELECT_COLUMNS)
        return (
            f"SELECT {columns} FROM plots WHERE {self.where_sql} ORDER BY {self.order_sql} LIMIT ?"
        )

    @property
    def select_params(self) -> tuple[Any, ...]:
        # The limit is a value too, so it is bound rather than interpolated.
        return (*self.params, self.limit)

    @property
    def aggregate_sql(self) -> str | None:
        if not self.aggregate_exprs:
            return None
        group_expr = self.group_expr or f"'{GLOBAL_GROUP_ALIAS}'"
        expressions = ", ".join(self.aggregate_exprs)
        sql = f"SELECT {group_expr} AS group_key, {expressions} FROM plots WHERE {self.where_sql}"
        if self.group_expr is not None:
            sql += f" GROUP BY {self.group_expr}"
        return sql


def build_plan(query: SpatialQuery) -> QueryPlan:
    """Turn a validated query model into a :class:`QueryPlan`."""
    where_sql, params = build_where(query)
    order_column = _lookup(ORDER_COLUMNS, query.order_by, "order_by")
    direction = "DESC" if query.descending else "ASC"
    group_expr = (
        _lookup(GROUP_COLUMNS, query.group_by, "group_by") if query.group_by is not None else None
    )
    aliases = tuple(query.aggregates)
    aggregate_exprs = tuple(
        f"{_lookup(AGGREGATES, name, 'aggregate')} AS {name}" for name in aliases
    )
    return QueryPlan(
        where_sql=where_sql,
        params=params,
        order_sql=f"{order_column} {direction}",
        limit=query.limit,
        group_expr=group_expr,
        aggregate_exprs=aggregate_exprs,
        aggregate_aliases=aliases,
    )


def build_where(query: SpatialQuery) -> tuple[str, tuple[Any, ...]]:
    """Compose the ``WHERE`` clause; every value becomes a bound parameter."""
    params: list[Any] = []
    fragments: list[str] = []

    if query.plot_ids:
        fragments.append(_in_fragment("plot_id", query.plot_ids, params))
    if query.filters.district_in:
        fragments.append(_in_fragment("district", query.filters.district_in, params))
    if query.filters.land_use_in:
        fragments.append(_in_fragment("land_use", query.filters.land_use_in, params))

    area = query.filters.area_m2
    if area is not None:
        fragment = _range_fragment("area_m2", area, params)
        if fragment:
            fragments.append(fragment)
    green = query.filters.green_ratio
    if green is not None:
        fragment = _range_fragment("green_ratio", green, params)
        if fragment:
            fragments.append(fragment)
    far = query.filters.far
    if far is not None:
        fragment = _range_fragment("far", far, params)
        if fragment:
            fragments.append(fragment)

    # "1=1" keeps a single code path for "no conditions"; it never matches a
    # user value and makes the generated SQL easy to read in tests.
    return (" AND ".join(fragments) if fragments else "1=1"), tuple(params)


def _in_fragment(column: str, values: list[str], params: list[Any]) -> str:
    placeholders = ", ".join("?" for _ in values)
    params.extend(values)
    return f"{column} IN ({placeholders})"


def _range_fragment(
    column: str,
    bounds: AreaRange | GreenRatioRange | FarRange,
    params: list[Any],
) -> str | None:
    fragments: list[str] = []
    for field_name, operator in _BOUND_OPERATORS:
        value = getattr(bounds, field_name)
        if value is None:
            continue
        fragments.append(f"{column} {operator} ?")
        params.append(value)
    return " AND ".join(fragments) if fragments else None


def _lookup(table: dict[str, str], key: str, label: str) -> str:
    try:
        return table[key]
    except KeyError as exc:  # defensive: Pydantic already constrains these
        raise PlanError(f"unsupported {label}: {key!r}") from exc
