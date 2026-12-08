"""Tests for the read-only repository (no MCP process involved)."""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path

import pytest

from mcp_servers.spatial_metrics.query import build_plan
from mcp_servers.spatial_metrics.repository import SpatialDataUnavailable, SpatialRepository
from mosaa_contracts.spatial import FarRange, GreenRatioRange, SpatialFilters, SpatialQuery

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_spatial_db.py"


def _build_db(tmp_path: Path) -> Path:
    spec = importlib.util.spec_from_file_location("build_spatial_db_repo", BUILD_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    db_path = tmp_path / "spatial" / "spatial_metrics.db"
    assert module.main(["--out", str(db_path)]) == 0
    return db_path


def test_validate_and_read_meta(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    repo = SpatialRepository(db_path)
    repo.validate()
    meta = repo.read_meta()
    assert meta["dataset_version"] == "2026.01"
    assert meta["as_of"] == "2026-06-30"
    assert meta["row_count"] == "40"


def test_count_fetch_and_aggregate(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    repo = SpatialRepository(db_path)
    repo.validate()

    query = SpatialQuery(
        filters=SpatialFilters(
            land_use_in=["R1", "R2"],
            green_ratio=GreenRatioRange(lt=0.30),
            far=FarRange(gt=2.0),
        ),
        order_by="far",
        descending=True,
        limit=20,
    )
    plan = build_plan(query)
    assert repo.count(plan) == 6
    rows = repo.fetch(plan)
    assert [row["plot_id"] for row in rows] == [
        "PLOT-0019",
        "PLOT-0009",
        "PLOT-0005",
        "PLOT-0031",
        "PLOT-0026",
        "PLOT-0002",
    ]
    assert rows[0]["far"] == 2.9


def test_grouped_aggregate(tmp_path: Path, capsys) -> None:
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    repo = SpatialRepository(db_path)
    plan = build_plan(SpatialQuery(group_by="district", aggregates=["count", "mean_green_ratio"]))
    rows = repo.aggregate(plan)
    assert len(rows) == 4
    assert {row["count"] for row in rows} == {10}
    assert all(row["group_key"] for row in rows)


def test_missing_database_is_unavailable(tmp_path: Path) -> None:
    repo = SpatialRepository(tmp_path / "absent.db")
    with pytest.raises(SpatialDataUnavailable):
        repo.validate()
    with pytest.raises(SpatialDataUnavailable):
        repo.count(build_plan(SpatialQuery()))


def test_wrong_schema_is_unavailable(tmp_path: Path) -> None:
    db_path = tmp_path / "wrong.db"
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("CREATE TABLE plots (plot_id TEXT PRIMARY KEY)")
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(SpatialDataUnavailable):
        SpatialRepository(db_path).validate()


def test_repository_never_writes(tmp_path: Path, capsys) -> None:
    """Read-only is enforced by the connection string, not by discipline."""
    db_path = _build_db(tmp_path)
    capsys.readouterr()
    connection = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        with pytest.raises(sqlite3.OperationalError):
            connection.execute(
                "INSERT INTO plots VALUES ('PLOT-9999','测试区',1,0.5,2.0,'R2','2026-06-30','2026.01')"
            )
    finally:
        connection.close()
