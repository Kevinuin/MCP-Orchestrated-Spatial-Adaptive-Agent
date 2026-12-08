"""``urban_policy`` MCP server (M1 skeleton: health only).

F1 will add ``search_urban_policy``. Until then the server exists to prove the
transport: it must answer ``health`` over stdio, and every log line must stay on
stderr so the protocol stream stays clean.
"""

from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from mcp_servers.common import SourceName, configure_logging, contract_version, ok_outcome

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_POLICY_DIR = REPO_ROOT / "data" / "fixtures" / "urban_policy"
SERVICE_NAME: SourceName = "urban_policy"

logger = configure_logging()
mcp = FastMCP(SERVICE_NAME)


def policy_dir() -> Path:
    """Resolve the policy corpus directory, allowing an env override for tests."""
    return Path(os.environ.get("MOSAA_POLICY_DIR", str(DEFAULT_POLICY_DIR))).resolve()


def count_policy_documents(directory: Path) -> int:
    if not directory.is_dir():
        return 0
    suffixes = {".md", ".pdf", ".docx", ".html", ".txt"}
    return sum(
        1 for path in directory.iterdir() if path.is_file() and path.suffix.lower() in suffixes
    )


@mcp.tool(
    name="health",
    description=(
        "服务健康检查。"
        "何时用：客户端启动自检、握手验证、排查服务未就绪。"
        "何时不用：检索政策条文（F1 的 search_urban_policy，尚未实现）。"
        "无需必填参数。"
        "返回 service、status、contract_version、policy_dir、policy_docs、index_version；"
        "index_version 为 null 表示索引尚未构建，仅表示服务进程可用。"
    ),
)
def health() -> dict[str, Any]:
    started = time.perf_counter()
    directory = policy_dir()
    documents = count_policy_documents(directory)
    payload = {
        "service": SERVICE_NAME,
        "status": "ready" if directory.is_dir() else "degraded",
        "contract_version": contract_version(),
        "policy_dir": str(directory),
        "policy_docs": documents,
        "index_version": None,
    }
    logger.info("health_checked policy_docs=%s status=%s", documents, payload["status"])
    return ok_outcome(
        payload,
        source=SERVICE_NAME,
        latency_ms=round((time.perf_counter() - started) * 1000, 3),
    )


def main() -> None:
    logger.info("starting service=%s transport=stdio", SERVICE_NAME)
    mcp.run()


if __name__ == "__main__":
    main()
