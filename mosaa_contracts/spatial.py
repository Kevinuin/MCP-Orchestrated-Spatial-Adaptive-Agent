"""Spatial metrics data contract (see specs/shared/spatial-data-contract.md).

Only shape and semantics live here. The queries themselves are implemented by
the ``spatial_metrics`` MCP server, whose only data source is a read-only
SQLite file built from ``data/fixtures/plots.csv``.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

CONTRACT_VERSION = "1.0.0"

PLOT_ID_PATTERN = r"^PLOT-[0-9]{4}$"
LAND_USE_PATTERN = r"^[A-Z][0-9]?$"
DATASET_VERSION_PATTERN = r"^\d{4}\.\d{2}$"

MAX_AREA_M2 = 1_000_000.0
MAX_LIMIT = 50
MAX_PLOT_IDS = 50
GLOBAL_GROUP_KEY = "__all__"

_PLOT_ID_RE = re.compile(PLOT_ID_PATTERN)

AggregateName = Literal[
    "count",
    "mean_green_ratio",
    "total_area_m2",
    "min_green_ratio",
    "max_green_ratio",
]
AggregateKind = Literal["district", "land_use"]
OrderBy = Literal["plot_id", "area_m2", "green_ratio"]


class DatasetContractError(ValueError):
    """Raised when a whole dataset violates the contract (not a single row)."""


class _RangeBase(BaseModel):
    """Closed interval. Either side may be omitted, which means unbounded."""

    model_config = ConfigDict(extra="forbid")

    gte: float | None = None
    lte: float | None = None

    def _check_order(self) -> None:
        if self.gte is not None and self.lte is not None and self.gte > self.lte:
            raise ValueError("range gte must be <= lte (ranges are never auto-swapped)")


class AreaRange(_RangeBase):
    """Area interval in square metres."""

    gte: float | None = Field(default=None, ge=0, le=MAX_AREA_M2)
    lte: float | None = Field(default=None, ge=0, le=MAX_AREA_M2)

    @model_validator(mode="after")
    def _validate(self) -> AreaRange:
        self._check_order()
        return self


class GreenRatioRange(_RangeBase):
    """Green ratio interval as a proportion: 0.30 means 30%."""

    gte: float | None = Field(default=None, ge=0.0, le=1.0)
    lte: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate(self) -> GreenRatioRange:
        self._check_order()
        return self


class SpatialFilters(BaseModel):
    """Conjunctive filters; every present condition must hold (logical AND)."""

    model_config = ConfigDict(extra="forbid")

    district_in: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="Administrative district names, e.g. 鏉ㄦ郸鍖? Empty means no restriction.",
    )
    land_use_in: list[str] = Field(
        default_factory=list,
        max_length=10,
        description="Land-use codes such as R2 / G1 / M0. Empty means no restriction.",
    )
    area_m2: AreaRange | None = None
    green_ratio: GreenRatioRange | None = None


class SpatialQuery(BaseModel):
    """Arguments of the ``query_spatial_metrics`` MCP tool."""

    model_config = ConfigDict(extra="forbid")

    plot_ids: list[str] = Field(
        default_factory=list,
        max_length=MAX_PLOT_IDS,
        description="Exact plot identifiers (PLOT-0001). Combined with filters using AND.",
    )
    filters: SpatialFilters = Field(default_factory=SpatialFilters)
    group_by: AggregateKind | None = Field(
        default=None,
        description="Group aggregates by district or land_use. Requires aggregates.",
    )
    aggregates: list[AggregateName] = Field(default_factory=list, max_length=5)
    order_by: OrderBy = "plot_id"
    descending: bool = False
    limit: int = Field(default=10, ge=1, le=MAX_LIMIT)

    @model_validator(mode="after")
    def _validate(self) -> SpatialQuery:
        if self.group_by is not None and not self.aggregates:
            raise ValueError("group_by requires at least one aggregate")
        for plot_id in self.plot_ids:
            if not _PLOT_ID_RE.match(plot_id):
                raise ValueError(f"invalid plot_id: {plot_id!r} (expected PLOT-0000)")
        return self


class SpatialFact(BaseModel):
    """One plot row. Fields must never be dropped when it becomes evidence."""

    model_config = ConfigDict(extra="forbid")

    plot_id: str = Field(pattern=PLOT_ID_PATTERN)
    district: str = Field(min_length=2, max_length=32)
    area_m2: float = Field(gt=0, le=MAX_AREA_M2)
    green_ratio: float = Field(ge=0.0, le=1.0)
    land_use: str = Field(pattern=LAND_USE_PATTERN)
    as_of: date
    dataset_version: str = Field(pattern=DATASET_VERSION_PATTERN)


class SpatialAggregate(BaseModel):
    """Aggregate over one group; ``group_key`` is ``__all__`` for global stats."""

    model_config = ConfigDict(extra="forbid")

    group_key: str = Field(min_length=1, max_length=32)
    count: int = Field(ge=0)
    mean_green_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    total_area_m2: float | None = Field(default=None, ge=0.0)
    min_green_ratio: float | None = Field(default=None, ge=0.0, le=1.0)
    max_green_ratio: float | None = Field(default=None, ge=0.0, le=1.0)


class SpatialQueryResult(BaseModel):
    """Result of ``query_spatial_metrics``; empty rows is success, not failure."""

    model_config = ConfigDict(extra="forbid")

    query_echo: SpatialQuery
    rows: list[SpatialFact] = Field(default_factory=list, max_length=MAX_LIMIT)
    matched_count: int = Field(ge=0)
    returned_count: int = Field(ge=0)
    truncated: bool = False
    aggregates: list[SpatialAggregate] = Field(default_factory=list)
    dataset_version: str = Field(pattern=DATASET_VERSION_PATTERN)
    as_of: date
    elapsed_ms: float = Field(ge=0.0)

    @model_validator(mode="after")
    def _validate(self) -> SpatialQueryResult:
        if self.returned_count != len(self.rows):
            raise ValueError(
                f"returned_count ({self.returned_count}) must equal len(rows) ({len(self.rows)})"
            )
        if self.matched_count < self.returned_count:
            raise ValueError("matched_count cannot be smaller than returned_count")
        if self.truncated != (self.matched_count > self.returned_count):
            raise ValueError(
                "truncated must be exactly matched_count > returned_count; "
                "silent truncation hides the fact that more rows exist"
            )
        return self


def validate_dataset(
    rows: Iterable[Mapping[str, Any] | SpatialFact],
    *,
    today: date | None = None,
) -> list[SpatialFact]:
    """Validate a whole ``plots`` dataset and return the parsed rows.

    Dataset-level rules cannot be expressed by a single model:

    * every row must satisfy :class:`SpatialFact`;
    * ``plot_id`` must be unique;
    * one snapshot only: a single ``dataset_version`` and a single ``as_of``;
    * ``as_of`` must not be in the future (pass ``today`` explicitly so the
      contract stays a pure function).
    """
    parsed: list[SpatialFact] = []
    for index, row in enumerate(rows, start=2):  # line 1 is the CSV header
        if isinstance(row, SpatialFact):
            parsed.append(row)
            continue
        try:
            parsed.append(SpatialFact.model_validate(row))
        except Exception as exc:  # pydantic ValidationError, re-raised with row context
            raise DatasetContractError(f"row {index} is invalid: {exc}") from exc

    if not parsed:
        raise DatasetContractError("dataset is empty")

    seen: set[str] = set()
    duplicates: set[str] = set()
    for fact in parsed:
        if fact.plot_id in seen:
            duplicates.add(fact.plot_id)
        seen.add(fact.plot_id)
    if duplicates:
        raise DatasetContractError(f"duplicate plot_id: {sorted(duplicates)}")

    versions = {fact.dataset_version for fact in parsed}
    if len(versions) != 1:
        raise DatasetContractError(
            f"dataset must contain exactly one dataset_version, got {sorted(versions)}"
        )

    snapshots = {fact.as_of for fact in parsed}
    if len(snapshots) != 1:
        raise DatasetContractError(
            f"dataset must contain exactly one as_of, got {sorted(snapshots)}"
        )

    reference = today or date.today()
    for fact in parsed:
        if fact.as_of > reference:
            raise DatasetContractError(
                f"{fact.plot_id}: as_of {fact.as_of} is in the future (today={reference})"
            )
    return parsed
