"""Export the contract models as JSON Schema, with a drift check for CI.

Usage::

    python -m mosaa_contracts.schema_export --out mosaa_contracts/schema
    python -m mosaa_contracts.schema_export --check

The exported files are committed so that (a) MCP servers can publish a stable
``inputSchema``/``outputSchema`` without importing Python, and (b) any accidental
contract change shows up as a diff instead of silently reaching the servers.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from mosaa_contracts import spatial, tool

SCHEMAS: dict[str, type[BaseModel]] = {
    "spatial_query": spatial.SpatialQuery,
    "spatial_filters": spatial.SpatialFilters,
    "area_range": spatial.AreaRange,
    "green_ratio_range": spatial.GreenRatioRange,
    "far_range": spatial.FarRange,
    "spatial_fact": spatial.SpatialFact,
    "spatial_aggregate": spatial.SpatialAggregate,
    "spatial_query_result": spatial.SpatialQueryResult,
    "tool_descriptor": tool.ToolDescriptor,
    "invocation_meta": tool.InvocationMeta,
    "tool_invocation": tool.ToolInvocation,
    "tool_error": tool.ToolError,
    "tool_outcome_meta": tool.ToolOutcomeMeta,
    "tool_outcome": tool.ToolOutcome,
    "policy_evidence": tool.PolicyEvidence,
    "policy_filters": tool.PolicyFilters,
    "policy_search_query": tool.PolicySearchQuery,
    "policy_search_result": tool.PolicySearchResult,
}

MANIFEST_NAME = "manifest.json"


def build_schemas() -> dict[str, dict[str, Any]]:
    """Return ``{model_name: json_schema}`` for every exported contract model."""
    return {name: model.model_json_schema(mode="validation") for name, model in SCHEMAS.items()}


def render_files() -> dict[str, str]:
    """Render every artifact as ``{filename: text}``; deterministic, no timestamps."""
    schemas = build_schemas()
    files: dict[str, str] = {}
    for name, schema in sorted(schemas.items()):
        files[f"{name}.schema.json"] = _dump(schema)
    manifest = {
        "spatial_contract_version": spatial.CONTRACT_VERSION,
        "tool_contract_version": tool.CONTRACT_VERSION,
        "schemas": sorted(f"{name}.schema.json" for name in schemas),
    }
    files[MANIFEST_NAME] = _dump(manifest)
    return files


def write_all(out_dir: Path) -> list[Path]:
    """Write all artifacts, removing stale ones, and return the written paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    files = render_files()
    written: list[Path] = []
    for filename, text in files.items():
        path = out_dir / filename
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    for stale in sorted(out_dir.glob("*.json")):
        if stale.name not in files:
            stale.unlink()
    return written


def check(out_dir: Path) -> list[str]:
    """Return a list of human-readable drift messages (empty means in sync)."""
    expected = render_files()
    problems: list[str] = []
    for filename, text in expected.items():
        path = out_dir / filename
        if not path.exists():
            problems.append(f"missing: {filename}")
        elif path.read_text(encoding="utf-8") != text:
            problems.append(f"stale: {filename}")
    for existing in sorted(out_dir.glob("*.json")):
        if existing.name not in expected:
            problems.append(f"unexpected: {existing.name}")
    return problems


def _dump(payload: Any) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point. ``--check`` exits 1 when the committed files drift."""
    parser = argparse.ArgumentParser(description="Export MOSAA contract JSON Schemas.")
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path, help="directory to write schemas into")
    target.add_argument("--check", type=Path, metavar="DIR", help="verify DIR matches the models")
    args = parser.parse_args(argv)

    if args.check is not None:
        problems = check(args.check)
        if problems:
            for problem in problems:
                print(f"drift: {problem}")
            print("run `python -m mosaa_contracts.schema_export --out <dir>` to refresh")
            return 1
        print(f"contract schemas in sync: {args.check}")
        return 0

    written = write_all(args.out)
    print(f"wrote {len(written)} schema files to {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
