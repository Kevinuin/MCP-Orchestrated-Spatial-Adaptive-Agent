"""Build the read-only spatial metrics SQLite database from the fixture CSV.

Example::

    python scripts/build_spatial_db.py --check          # validate only
    python scripts/build_spatial_db.py                  # build data/spatial/spatial_metrics.db
    python scripts/build_spatial_db.py --csv path.csv --out /tmp/x.db

The database is intentionally disposable: it is generated from the committed CSV
and never committed itself. The build is atomic (temp file + ``os.replace``) and
ends by proving that the result really is read-only.

Exit codes: 0 ok, 2 dataset violates the contract, 3 read-only check failed.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
# Allow `python scripts/build_spatial_db.py` without installing the package:
# the contracts live in mosaa_contracts/ at the repo root, not in site-packages.
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from mosaa_contracts.spatial import (  # noqa: E402
    CONTRACT_VERSION,
    DatasetContractError,
    SpatialFact,
    validate_dataset,
)

DEFAULT_CSV = REPO_ROOT / "data" / "fixtures" / "plots.csv"
DEFAULT_META = REPO_ROOT / "data" / "fixtures" / "plots.meta.json"
DEFAULT_OUT = REPO_ROOT / "data" / "spatial" / "spatial_metrics.db"

SCHEMA_SQL = """
CREATE TABLE plots (
    plot_id         TEXT PRIMARY KEY CHECK (plot_id GLOB 'PLOT-[0-9][0-9][0-9][0-9]'),
    district        TEXT NOT NULL CHECK (length(district) BETWEEN 2 AND 32),
    area_m2         REAL NOT NULL CHECK (area_m2 > 0 AND area_m2 <= 1000000),
    green_ratio     REAL NOT NULL CHECK (green_ratio >= 0 AND green_ratio <= 1),
    far             REAL NOT NULL CHECK (far > 0 AND far <= 20),
    land_use        TEXT NOT NULL CHECK (land_use GLOB '[A-Z][0-9]' OR land_use GLOB '[A-Z]'),
    as_of           TEXT NOT NULL CHECK (length(as_of) = 10),
    dataset_version TEXT NOT NULL CHECK (dataset_version GLOB '[0-9][0-9][0-9][0-9].[0-9][0-9]')
) STRICT;

CREATE INDEX idx_plots_district ON plots (district);

CREATE TABLE _meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT;
"""


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        raise SystemExit(f"csv not found: {path}")
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None:
            raise SystemExit("csv has no header row")
        rows = [
            {key.strip(): (value or "").strip() for key, value in row.items()} for row in reader
        ]
    return rows


def load_rows(path: Path, *, today: date | None = None) -> list[SpatialFact]:
    return validate_dataset(read_csv(path), today=today)


def build_database(
    facts: list[SpatialFact],
    out_path: Path,
    *,
    source_csv: Path,
    source_sha256: str,
    meta: dict[str, Any],
) -> dict[str, Any]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(
        prefix=out_path.stem + "-", suffix=".tmp", dir=out_path.parent
    )
    os.close(handle)
    temp_path = Path(temp_name)
    try:
        _write_sqlite(
            temp_path, facts, source_csv=source_csv, source_sha256=source_sha256, meta=meta
        )
        _verify(temp_path, facts)
        os.replace(temp_path, out_path)
    finally:
        temp_path.unlink(missing_ok=True)

    readonly_ok = check_readonly(out_path)
    if not readonly_ok:
        raise SystemExit(3)
    return {
        "ok": True,
        "db": str(out_path.relative_to(REPO_ROOT))
        if out_path.is_relative_to(REPO_ROOT)
        else str(out_path),
        "rows": len(facts),
        "dataset_version": facts[0].dataset_version,
        "as_of": facts[0].as_of.isoformat(),
        "readonly_verified": readonly_ok,
    }


def _write_sqlite(
    path: Path,
    facts: list[SpatialFact],
    *,
    source_csv: Path,
    source_sha256: str,
    meta: dict[str, Any],
) -> None:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(SCHEMA_SQL)
        connection.executemany(
            "INSERT INTO plots (plot_id, district, area_m2, green_ratio, far, land_use, as_of, dataset_version)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    fact.plot_id,
                    fact.district,
                    fact.area_m2,
                    fact.green_ratio,
                    fact.far,
                    fact.land_use,
                    fact.as_of.isoformat(),
                    fact.dataset_version,
                )
                for fact in sorted(facts, key=lambda item: item.plot_id)
            ],
        )
        connection.executemany(
            "INSERT INTO _meta (key, value) VALUES (?, ?)",
            [
                ("dataset_version", facts[0].dataset_version),
                ("as_of", facts[0].as_of.isoformat()),
                ("row_count", str(len(facts))),
                ("contract_version", CONTRACT_VERSION),
                ("source_csv", source_csv.name),
                ("source_sha256", source_sha256),
                ("built_at", datetime.now(UTC).replace(microsecond=0).isoformat()),
                ("meta_notice", str(meta.get("notice", ""))),
            ],
        )
        connection.commit()
    finally:
        connection.close()


def _verify(path: Path, facts: list[SpatialFact]) -> None:
    connection = sqlite3.connect(path)
    try:
        count = connection.execute("SELECT COUNT(*) FROM plots").fetchone()[0]
        if count != len(facts):
            raise SystemExit(f"row count mismatch: db={count} csv={len(facts)}")
        columns = [row[1] for row in connection.execute("PRAGMA table_info(plots)")]
        expected_columns = [
            "plot_id",
            "district",
            "area_m2",
            "green_ratio",
            "far",
            "land_use",
            "as_of",
            "dataset_version",
        ]
        if columns != expected_columns:
            raise SystemExit(f"column layout mismatch: {columns}")
        out_of_range = connection.execute(
            "SELECT COUNT(*) FROM plots WHERE far <= 0 OR far > 20"
        ).fetchone()[0]
        if out_of_range:
            raise SystemExit(f"{out_of_range} rows violate the far range (0, 20]")
        districts = {row[0] for row in connection.execute("SELECT DISTINCT district FROM plots")}
        expected = {fact.district for fact in facts}
        if districts != expected:
            raise SystemExit(f"district set mismatch: {sorted(districts)} vs {sorted(expected)}")
        check = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise SystemExit(f"integrity_check failed: {check}")
    finally:
        connection.close()


def check_readonly(path: Path) -> bool:
    """Prove the database rejects writes; a writable database is a contract violation."""
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        try:
            connection.execute(
                "INSERT INTO plots (plot_id, district, area_m2, green_ratio, far, land_use, as_of, dataset_version)"
                " VALUES ('PLOT-9999', '测试区', 1.0, 0.5, 2.0, 'R2', '2026-06-30', '2026.01')"
            )
        except sqlite3.OperationalError as exc:
            return "readonly" in str(exc).lower() or "read-only" in str(exc).lower()
        else:
            connection.rollback()
            return False
    finally:
        connection.close()


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_meta(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def cross_check_meta(facts: list[SpatialFact], meta: dict[str, Any]) -> list[str]:
    """Compare the dataset against the committed metadata; return warnings."""
    warnings: list[str] = []
    if not meta:
        return ["plots.meta.json missing; dataset provenance is undocumented"]
    if meta.get("dataset_version") not in (None, facts[0].dataset_version):
        warnings.append(
            f"meta dataset_version={meta.get('dataset_version')} but rows say {facts[0].dataset_version}"
        )
    if meta.get("as_of") not in (None, facts[0].as_of.isoformat()):
        warnings.append(f"meta as_of={meta.get('as_of')} but rows say {facts[0].as_of.isoformat()}")
    declared = meta.get("row_count")
    if isinstance(declared, int) and declared != len(facts):
        warnings.append(f"meta row_count={declared} but csv has {len(facts)} rows")
    below = sum(1 for fact in facts if fact.green_ratio < 0.30)
    coverage = meta.get("coverage") or {}
    declared_below = coverage.get("rows_below_0_30")
    if isinstance(declared_below, int) and declared_below != below:
        warnings.append(f"meta rows_below_0_30={declared_below} but csv has {below}")
    far_above = sum(1 for fact in facts if fact.far > 2.0)
    declared_far = coverage.get("rows_far_above_2")
    if isinstance(declared_far, int) and declared_far != far_above:
        warnings.append(f"meta rows_far_above_2={declared_far} but csv has {far_above}")
    return warnings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the read-only spatial metrics SQLite database."
    )
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="source fixture CSV")
    parser.add_argument("--meta", type=Path, default=DEFAULT_META, help="dataset metadata JSON")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output SQLite file")
    parser.add_argument("--check", action="store_true", help="validate the CSV only; write nothing")
    parser.add_argument("--today", help="override today's date for the as_of check (YYYY-MM-DD)")
    args = parser.parse_args(argv)

    today = date.fromisoformat(args.today) if args.today else None
    try:
        facts = load_rows(args.csv, today=today)
    except DatasetContractError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2

    meta = load_meta(args.meta)
    warnings = cross_check_meta(facts, meta)
    ac2_ids = sorted(
        fact.plot_id
        for fact in facts
        if fact.land_use in {"R1", "R2"} and fact.green_ratio < 0.30 and fact.far > 2.0
    )
    summary: dict[str, Any] = {
        "ok": True,
        "csv": str(args.csv),
        "rows": len(facts),
        "dataset_version": facts[0].dataset_version,
        "as_of": facts[0].as_of.isoformat(),
        "districts": sorted({fact.district for fact in facts}),
        "rows_below_0_30": sum(1 for fact in facts if fact.green_ratio < 0.30),
        "rows_far_above_2": sum(1 for fact in facts if fact.far > 2.0),
        "ac2_ids": ac2_ids,
        "warnings": warnings,
    }
    if args.check:
        summary["mode"] = "check"
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return 0

    summary.update(
        build_database(
            facts,
            args.out,
            source_csv=args.csv,
            source_sha256=sha256_of(args.csv),
            meta=meta,
        )
    )
    summary["mode"] = "build"
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
