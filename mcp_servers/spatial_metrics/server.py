"""``spatial_metrics`` MCP server (M1 skeleton: health only).

F2 will add ``query_spatial_metrics``. The server opens the SQLite file with
``mode=ro``; a writable handle would violate specs/shared/spatial-data-contract.md
§7, so the read-only flag is part of this skeleton already.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from mcp_servers.common import configure_logging, contract_version

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = REPO_ROOT / "data" / "spatial" / "spatial_metrics.db"
SERVICE_NAME = "spatial_metrics"

logger = configure_logging()
mcp = FastMCP(SERVICE_NAME)


def database_path() -> Path:
    """Resolve the SQLite path, allowing an env override for tests."""
    return Path(os.environ.get("MOSAA_SPATIAL_DB", str(DEFAULT_DB_PATH))).resolve()


def read_meta(path: Path) -> dict[str, str]:
    """Return the ``_meta`` table of a built database, or ``{}`` if unreadable."""
    if not path.is_file():
        return {}
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return {}
    try:
        rows = connection.execute("SELECT key, value FROM _meta").fetchall()
    except sqlite3.Error:
        return {}
    finally:
        connection.close()
    return {str(key): str(value) for key, value in rows}


def count_rows(path: Path) -> int | None:
    if not path.is_file():
        return None
    try:
        connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    except sqlite3.Error:
        return None
    try:
        return int(connection.execute("SELECT COUNT(*) FROM plots").fetchone()[0])
    except sqlite3.Error:
        return None
    finally:
        connection.close()


@mcp.tool(
    name="health",
    description=(
        "服务健康检查。"
        "何时用：客户端启动自检、握手验证、确认指标库是否就绪。"
        "何时不用：查询地块指标（F2 的 query_spatial_metrics，尚未实现）。"
        "无需必填参数。"
        "返回 service、status、contract_version、db_path、db_exists、rows、"
        "dataset_version、as_of；rows 为 null 表示数据库不可读，应答应视为能力不可用。"
    ),
)
def health() -> dict[str, Any]:
    path = database_path()
    meta = read_meta(path)
    rows = count_rows(path)
    status = "ready" if rows is not None else ("missing" if not path.is_file() else "unreadable")
    payload = {
        "service": SERVICE_NAME,
        "status": status,
        "contract_version": contract_version(),
        "db_path": str(path),
        "db_exists": path.is_file(),
        "rows": rows,
        "dataset_version": meta.get("dataset_version"),
        "as_of": meta.get("as_of"),
    }
    logger.info("health_checked status=%s rows=%s", status, rows)
    return payload


def main() -> None:
    logger.info("starting service=%s transport=stdio", SERVICE_NAME)
    mcp.run()


if __name__ == "__main__":
    main()
