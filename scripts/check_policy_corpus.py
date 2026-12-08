"""Validate the policy corpus: front matter, duplicate ids, empty documents.

Usage::

    python scripts/check_policy_corpus.py
    python scripts/check_policy_corpus.py --dir data/fixtures/urban_policy

Exit codes: 0 ok, 2 corpus problems found (missing metadata is a warning only).
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:  # allow `python scripts/check_policy_corpus.py`
    sys.path.insert(0, str(REPO_ROOT))

from mosaa_core.chunking import chunk_policy  # noqa: E402
from mosaa_core.policy import SUPPORTED_SUFFIXES, parse_policy_file  # noqa: E402

DEFAULT_DIR = REPO_ROOT / "knowledge" / "urban_policy"


def check(directory: Path) -> dict:
    if not directory.is_dir():
        return {"ok": False, "error": f"directory not found: {directory}"}

    files = sorted(
        path
        for path in directory.rglob("*")
        if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES
    )
    report: dict[str, object] = {
        "ok": True,
        "dir": str(directory),
        "docs": len(files),
        "chunks": 0,
        "empty_docs": [],
        "warnings": [],
        "duplicate_policy_ids": [],
    }
    if not files:
        report["ok"] = False
        report["error"] = "no supported policy files"
        return report

    policy_ids: Counter[str] = Counter()
    empty: list[str] = []
    warnings: list[str] = []
    total_chunks = 0
    for path in files:
        meta, body, file_warnings = parse_policy_file(path, root=directory)
        policy_ids[meta.policy_id] += 1
        warnings.extend(file_warnings)
        chunks = chunk_policy(meta, body, source_relpath=path.relative_to(directory).as_posix())
        if not chunks:
            empty.append(path.name)
        total_chunks += len(chunks)

    duplicates = sorted(policy_id for policy_id, count in policy_ids.items() if count > 1)
    report["chunks"] = total_chunks
    report["empty_docs"] = empty
    report["warnings"] = warnings
    report["duplicate_policy_ids"] = duplicates
    if empty or duplicates:
        report["ok"] = False
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the urban policy corpus.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR, help="corpus directory")
    args = parser.parse_args(argv)

    report = check(args.dir)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report.get("ok") else 2


if __name__ == "__main__":
    raise SystemExit(main())
