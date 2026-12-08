"""Read-only access to the spatial metrics SQLite file.

The connection string pins ``mode=ro``: even a programming mistake cannot write.
Every failure is translated into :class:`SpatialDataUnavailable` so the server can
answer with ``SPATIAL_DATA_UNAVAILABLE`` instead of a vague internal error.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from mcp_servers.spatial_metrics.query import QueryPlan

EXPECTED_COLUMNS: tuple[str, ...] = (
    "plot_id",
    "district",
    "area_m2",
    "green_ratio",
    "far",
    "land_use",
    "as_of",
    "dataset_version",
)


class SpatialDataUnavailable(RuntimeError):
    """The database is missing, unreadable, or does not match the contract."""


class SpatialRepository:
    """Thin read-only facade; one short-lived connection per call."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._meta: dict[str, str] | None = None

    @property
    def db_path(self) -> Path:
        return self._db_path

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        if not self._db_path.is_file():
            raise SpatialDataUnavailable(f"database not found: {self._db_path}")
        try:
            connection = sqlite3.connect(f"file:{self._db_path}?mode=ro", uri=True)
        except sqlite3.Error as exc:
            raise SpatialDataUnavailable("cannot open database read-only") from exc
        connection.row_factory = sqlite3.Row
        try:
            yield connection
        except sqlite3.Error as exc:
            raise SpatialDataUnavailable("query failed against the spatial database") from exc
        finally:
            connection.close()

    def validate(self) -> None:
        """Fail fast at startup when the file is missing or shaped differently."""
        with self._connect() as connection:
            columns = tuple(row["name"] for row in connection.execute("PRAGMA table_info(plots)"))
            if columns != EXPECTED_COLUMNS:
                raise SpatialDataUnavailable(
                    "plots table does not match the 2.0.0 contract: " + ", ".join(columns)
                )
            meta = self._read_meta(connection)
        missing = {"dataset_version", "as_of"} - set(meta)
        if missing:
            raise SpatialDataUnavailable(f"_meta is missing keys: {sorted(missing)}")
        self._meta = meta

    def read_meta(self) -> dict[str, str]:
        """Return the cached ``_meta`` table (warning-free hot path)."""
        if self._meta is None:
            with self._connect() as connection:
                self._meta = self._read_meta(connection)
        return self._meta

    def count(self, plan: QueryPlan) -> int:
        with self._connect() as connection:
            row = connection.execute(plan.count_sql, plan.params).fetchone()
        return int(row["matched"])

    def fetch(self, plan: QueryPlan) -> list[dict[str, Any]]:
        with self._connect() as connection:
            rows = connection.execute(plan.select_sql, plan.select_params).fetchall()
        return [dict(row) for row in rows]

    def aggregate(self, plan: QueryPlan) -> list[dict[str, Any]]:
        sql = plan.aggregate_sql
        if sql is None:
            return []
        with self._connect() as connection:
            rows = connection.execute(sql, plan.params).fetchall()
        return [dict(row) for row in rows]

    @staticmethod
    def _read_meta(connection: sqlite3.Connection) -> dict[str, str]:
        try:
            rows = connection.execute("SELECT key, value FROM _meta").fetchall()
        except sqlite3.Error as exc:
            raise SpatialDataUnavailable("_meta table is unreadable") from exc
        return {str(row["key"]): str(row["value"]) for row in rows}
