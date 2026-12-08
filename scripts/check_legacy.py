"""Fail when legacy e-commerce assets reappear in the MOSAA codebase.

Run in CI or before a release: ``python scripts/check_legacy.py``.
Exit code 0 means clean; 2 means hits were found and printed.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

SCAN_PATHS = (
    "app",
    "mcp_servers",
    "mosaa_core",
    "mosaa_contracts",
    "frontend/src",
    "eval",
    "knowledge",
    "scripts",
    "tests",
    "README.md",
)

# Domain words/identifiers that only the retired e-commerce project used.
# English "order" is deliberately excluded: it also means ordering/sorting.
PATTERNS = (
    r"OrderRepository",
    r"OrderRow",
    r"OrderItemRow",
    r"TrackShipmentTool",
    r"ReturnPolicy",
    r"DocumentCategory",
    r"aftersale",
    r"logistics",
    r"shipping",
    r"search_knowledge",
    r"get_order",
    r"search_products",
    r"recommend_products",
    r"check_inventory",
    r"return_policy",
    r"优惠券",
    r"退货",
    r"订单",
    r"物流",
    r"电商",
)

# The migration register and the retirement specs must be able to name what was
# removed; the scanner itself contains the patterns by construction.
ALLOWLIST = {
    Path("scripts/check_legacy.py"),
}


def _iter_files() -> list[Path]:
    files: list[Path] = []
    for relative in SCAN_PATHS:
        target = REPO_ROOT / relative
        if target.is_file():
            files.append(target)
            continue
        if not target.is_dir():
            continue
        files.extend(
            path
            for path in target.rglob("*")
            if path.is_file()
            and path.suffix
            in {
                ".py",
                ".ts",
                ".tsx",
                ".md",
                ".json",
                ".jsonl",
                ".css",
                ".sh",
                ".toml",
                ".yaml",
                ".yml",
            }
            and "__pycache__" not in path.parts
            and "node_modules" not in path.parts
        )
    return files


def main() -> int:
    pattern = re.compile("|".join(PATTERNS), re.IGNORECASE)
    hits: list[str] = []
    for path in _iter_files():
        relative = path.relative_to(REPO_ROOT)
        if relative in ALLOWLIST:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for number, line in enumerate(text.splitlines(), start=1):
            if pattern.search(line):
                hits.append(f"{relative}:{number}: {line.strip()[:160]}")

    if hits:
        print("legacy scan found e-commerce remnants:")
        for hit in hits:
            print(f"  {hit}")
        return 2
    print("legacy scan clean")
    return 0


if __name__ == "__main__":
    sys.exit(main())
