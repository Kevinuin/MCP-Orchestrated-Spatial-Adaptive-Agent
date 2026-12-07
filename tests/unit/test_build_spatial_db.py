"""Tests for scripts/build_spatial_db.py (fixture CSV -> read-only SQLite)."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "build_spatial_db.py"
FIXTURE_CSV = REPO_ROOT / "data" / "fixtures" / "plots.csv"


def _load_script():
    spec = importlib.util.spec_from_file_location("build_spatial_db", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_creates_read_only_database(tmp_path: Path, capsys) -> None:
    module = _load_script()
    out = tmp_path / "spatial" / "spatial_metrics.db"

    assert module.main(["--out", str(out)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["ok"] is True
    assert summary["rows"] == 40
    assert summary["readonly_verified"] is True
    assert out.is_file()

    connection = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
    try:
        assert connection.execute("SELECT COUNT(*) FROM plots").fetchone()[0] == 40
        assert connection.execute("SELECT COUNT(DISTINCT district) FROM plots").fetchone()[0] == 4
        boundary = connection.execute(
            "SELECT COUNT(*) FROM plots WHERE green_ratio <= 0.30"
        ).fetchone()[0]
        assert boundary == 20  # 18 below 0.30 plus the two 0.30 boundary rows
        far_above_two = connection.execute("SELECT COUNT(*) FROM plots WHERE far > 2.0").fetchone()[
            0
        ]
        assert far_above_two == 24
        far_min, far_max = connection.execute("SELECT MIN(far), MAX(far) FROM plots").fetchone()
        assert (far_min, far_max) == (0.04, 4.2)
        columns = [row[1] for row in connection.execute("PRAGMA table_info(plots)")]
        assert "far" in columns and columns.index("far") == columns.index("green_ratio") + 1
        meta = dict(connection.execute("SELECT key, value FROM _meta").fetchall())
        assert meta["dataset_version"] == "2026.01"
        assert meta["row_count"] == "40"
        assert len(meta["source_sha256"]) == 64
    finally:
        connection.close()


def test_database_rejects_writes(tmp_path: Path, capsys) -> None:
    module = _load_script()
    out = tmp_path / "spatial_metrics.db"
    assert module.main(["--out", str(out)]) == 0
    capsys.readouterr()

    connection = sqlite3.connect(f"file:{out}?mode=ro", uri=True)
    try:
        try:
            connection.execute(
                "INSERT INTO plots (plot_id, district, area_m2, green_ratio, far, land_use, as_of, dataset_version)"
                " VALUES ('PLOT-9999', '测试区', 1.0, 0.5, 2.0, 'R2', '2026-06-30', '2026.01')"
            )
        except sqlite3.OperationalError as exc:
            assert "readonly" in str(exc).lower() or "read-only" in str(exc).lower()
        else:  # pragma: no cover - only fails if the DB is writable
            raise AssertionError("database accepted a write; read-only guarantee is broken")
    finally:
        connection.close()


def test_check_mode_writes_nothing(tmp_path: Path, capsys) -> None:
    module = _load_script()
    out = tmp_path / "should_not_exist.db"
    assert module.main(["--check", "--out", str(out)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["mode"] == "check"
    assert summary["rows"] == 40
    assert summary["rows_below_0_30"] == 18
    assert summary["rows_far_above_2"] == 24
    assert summary["ac2_ids"] == [
        "PLOT-0002",
        "PLOT-0005",
        "PLOT-0009",
        "PLOT-0019",
        "PLOT-0026",
        "PLOT-0031",
    ]
    assert summary["warnings"] == []
    assert not out.exists()


def _csv_with_field(path: Path, row_number: int, column: str, value: str) -> str:
    """Return the fixture CSV with one field replaced, without assuming column order."""
    lines = path.read_text(encoding="utf-8-sig").splitlines()
    header = lines[0].split(",")
    index = header.index(column)
    body = [line.split(",") for line in lines[1:]]
    body[row_number - 1][index] = value
    rebuilt = [",".join(header), *(",".join(fields) for fields in body)]
    return "\n".join(rebuilt) + "\n"


def test_invalid_row_is_rejected(tmp_path: Path, capsys) -> None:
    module = _load_script()
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text(_csv_with_field(FIXTURE_CSV, 1, "green_ratio", "1.35"), encoding="utf-8")

    out = tmp_path / "bad.db"
    assert module.main(["--csv", str(bad_csv), "--out", str(out)]) == 2
    summary = json.loads(capsys.readouterr().out)
    assert summary["ok"] is False
    assert "green_ratio" in summary["error"]
    assert not out.exists()


def test_out_of_range_far_is_rejected(tmp_path: Path, capsys) -> None:
    """C1: far above 20 must fail validation, not be clamped."""
    module = _load_script()
    bad_csv = tmp_path / "bad_far.csv"
    bad_csv.write_text(_csv_with_field(FIXTURE_CSV, 7, "far", "25.0"), encoding="utf-8")

    out = tmp_path / "bad_far.db"
    assert module.main(["--csv", str(bad_csv), "--out", str(out)]) == 2
    summary = json.loads(capsys.readouterr().out)
    assert summary["ok"] is False
    assert "far" in summary["error"]
    assert not out.exists()


def test_future_snapshot_is_rejected(tmp_path: Path, capsys) -> None:
    module = _load_script()
    out = tmp_path / "future.db"
    assert module.main(["--out", str(out), "--today", "2026-01-01"]) == 2
    summary = json.loads(capsys.readouterr().out)
    assert summary["ok"] is False
    assert "future" in summary["error"]
    assert not out.exists()
