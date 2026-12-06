"""Contract tests for the spatial data models (specs/shared/spatial-data-contract.md)."""

from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from mosaa_contracts.spatial import (
    GLOBAL_GROUP_KEY,
    AreaRange,
    DatasetContractError,
    GreenRatioRange,
    SpatialFact,
    SpatialFilters,
    SpatialQuery,
    SpatialQueryResult,
    validate_dataset,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_CSV = REPO_ROOT / "data" / "fixtures" / "plots.csv"
FIXTURE_META = REPO_ROOT / "data" / "fixtures" / "plots.meta.json"


def _fact_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "plot_id": "PLOT-0007",
        "district": "杨浦区",
        "area_m2": 18450.75,
        "green_ratio": 0.35,
        "land_use": "R2",
        "as_of": "2026-06-30",
        "dataset_version": "2026.01",
    }
    payload.update(overrides)
    return payload


def _result_payload(**overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "query_echo": {"limit": 10},
        "rows": [_fact_payload()],
        "matched_count": 1,
        "returned_count": 1,
        "truncated": False,
        "aggregates": [],
        "dataset_version": "2026.01",
        "as_of": "2026-06-30",
        "elapsed_ms": 3.2,
    }
    payload.update(overrides)
    return payload


def test_query_defaults() -> None:
    query = SpatialQuery()
    assert query.limit == 10
    assert query.order_by == "plot_id"
    assert query.descending is False
    assert query.plot_ids == []
    assert query.filters.district_in == []


def test_query_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError):
        SpatialQuery(greenratio=0.3)  # typo must fail loudly, not silently match everything
    with pytest.raises(ValidationError):
        SpatialFilters(extra_filter=1)


def test_limit_bounds() -> None:
    assert SpatialQuery(limit=1).limit == 1
    assert SpatialQuery(limit=50).limit == 50
    with pytest.raises(ValidationError):
        SpatialQuery(limit=0)
    with pytest.raises(ValidationError):
        SpatialQuery(limit=51)


def test_ranges_are_closed_and_ordered() -> None:
    green = GreenRatioRange(gte=0.2, lte=0.3)
    assert green.gte == 0.2 and green.lte == 0.3
    with pytest.raises(ValidationError):
        GreenRatioRange(gte=0.4, lte=0.3)
    with pytest.raises(ValidationError):
        GreenRatioRange(lte=1.2)
    with pytest.raises(ValidationError):
        AreaRange(gte=-1)


def test_group_by_requires_aggregates() -> None:
    with pytest.raises(ValidationError):
        SpatialQuery(group_by="district")
    assert SpatialQuery(group_by="district", aggregates=["count"]).group_by == "district"


def test_global_aggregate_without_group_by_is_allowed() -> None:
    """Owner decision spatial-Q4: global aggregate uses the __all__ key."""
    query = SpatialQuery(aggregates=["count", "mean_green_ratio"])
    assert query.group_by is None
    assert GLOBAL_GROUP_KEY == "__all__"


def test_plot_id_pattern() -> None:
    SpatialQuery(plot_ids=["PLOT-0001"])
    with pytest.raises(ValidationError):
        SpatialQuery(plot_ids=["PLOT-1"])
    with pytest.raises(ValidationError):
        SpatialQuery(plot_ids=["plot-0001"])


def test_fact_field_guards() -> None:
    SpatialFact.model_validate(_fact_payload())
    with pytest.raises(ValidationError):
        SpatialFact.model_validate(_fact_payload(green_ratio=1.01))
    with pytest.raises(ValidationError):
        SpatialFact.model_validate(_fact_payload(area_m2=0))
    with pytest.raises(ValidationError):
        SpatialFact.model_validate(_fact_payload(dataset_version="2026-01"))
    with pytest.raises(ValidationError):
        SpatialFact.model_validate(_fact_payload(district="A"))


def test_result_consistency_rules() -> None:
    SpatialQueryResult.model_validate(_result_payload())
    with pytest.raises(ValidationError):
        SpatialQueryResult.model_validate(_result_payload(returned_count=2))
    with pytest.raises(ValidationError):
        # more rows exist than were returned, so truncated must say so
        SpatialQueryResult.model_validate(_result_payload(matched_count=5, truncated=False))
    with pytest.raises(ValidationError):
        SpatialQueryResult.model_validate(_result_payload(matched_count=0, returned_count=1))


def test_dataset_rules() -> None:
    rows = [_fact_payload(), _fact_payload(plot_id="PLOT-0008")]
    assert len(validate_dataset(rows, today=date(2026, 12, 7))) == 2

    with pytest.raises(DatasetContractError):
        validate_dataset([_fact_payload(), _fact_payload()], today=date(2026, 12, 7))
    with pytest.raises(DatasetContractError):
        validate_dataset(
            [_fact_payload(), _fact_payload(plot_id="PLOT-0008", dataset_version="2025.12")],
            today=date(2026, 12, 7),
        )
    with pytest.raises(DatasetContractError):
        validate_dataset(
            [_fact_payload(), _fact_payload(plot_id="PLOT-0008", as_of="2026-07-01")],
            today=date(2026, 12, 7),
        )
    with pytest.raises(DatasetContractError):
        validate_dataset([], today=date(2026, 12, 7))


def test_fixture_dataset_matches_committed_csv() -> None:
    """The committed fixture must satisfy the contract, not just the models."""
    with FIXTURE_CSV.open("r", encoding="utf-8-sig", newline="") as handle:
        raw_rows = list(csv.DictReader(handle))
    facts = validate_dataset(raw_rows, today=date(2026, 12, 7))

    assert len(facts) == 40
    assert {fact.district for fact in facts} == {"杨浦区", "徐汇区", "浦东新区", "静安区"}
    assert {fact.dataset_version for fact in facts} == {"2026.01"}
    assert sum(1 for fact in facts if fact.green_ratio < 0.30) == 18
    assert [fact.plot_id for fact in facts if fact.green_ratio == 0.30] == [
        "PLOT-0016",
        "PLOT-0035",
    ]


def test_fixture_meta_is_consistent_with_csv() -> None:
    meta = json.loads(FIXTURE_META.read_text(encoding="utf-8"))
    with FIXTURE_CSV.open("r", encoding="utf-8-sig", newline="") as handle:
        facts = validate_dataset(list(csv.DictReader(handle)), today=date(2026, 12, 7))

    assert meta["dataset_version"] == facts[0].dataset_version
    assert meta["as_of"] == facts[0].as_of.isoformat()
    assert meta["row_count"] == len(facts)
    assert meta["coverage"]["rows_below_0_30"] == sum(1 for f in facts if f.green_ratio < 0.30)
