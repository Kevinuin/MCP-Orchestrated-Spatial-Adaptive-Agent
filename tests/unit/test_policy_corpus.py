"""Tests for the policy corpus and its validator."""

from __future__ import annotations

import importlib.util
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "check_policy_corpus.py"
CORPUS = REPO_ROOT / "knowledge" / "urban_policy"


def _load():
    spec = importlib.util.spec_from_file_location("check_policy_corpus", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_demo_corpus_is_valid(capsys) -> None:
    module = _load()
    assert module.main([]) == 0
    report_out = capsys.readouterr().out
    assert '"ok": true' in report_out
    assert '"docs": 3' in report_out


def test_corpus_files_carry_required_metadata() -> None:
    files = sorted(CORPUS.glob("*.md"))
    assert len(files) == 3
    for path in files:
        head = path.read_text(encoding="utf-8").splitlines()[:8]
        assert head[0].strip() == "---"
        joined = "\n".join(head)
        assert "doc_type:" in joined
        assert "jurisdiction:" in joined
        assert "effective_date:" in joined


def test_missing_directory_fails(tmp_path: Path, capsys) -> None:
    module = _load()
    assert module.main(["--dir", str(tmp_path / "absent")]) == 2
    report = capsys.readouterr().out
    assert '"ok": false' in report


def test_duplicate_policy_ids_are_detected(tmp_path: Path, capsys) -> None:
    module = _load()
    (tmp_path / "a.md").write_text("---\ndoc_type: plan\n---\n# A\n正文\n", encoding="utf-8")
    sub = tmp_path / "nested"
    sub.mkdir()
    (sub / "a.md").write_text("---\ndoc_type: plan\n---\n# A2\n正文\n", encoding="utf-8")

    assert module.main(["--dir", str(tmp_path)]) == 2
    report = capsys.readouterr().out
    assert "duplicate_policy_ids" in report
    assert '"a"' in report
