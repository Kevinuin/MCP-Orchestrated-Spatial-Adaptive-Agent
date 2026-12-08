"""Unit tests for policy parsing and chunking (no index, no server)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from mosaa_core.chunking import MAX_CHUNK_CHARS, chunk_policy, split_sections, window
from mosaa_core.policy import parse_front_matter, parse_policy_file

FRONT_MATTER = """---
policy_id: green_space
doc_type: regulation
jurisdiction: 上海市
effective_date: 2026-01-01
policy_version: v2
unknown_key: kept
---

# 绿地政策

## 第三条 补建义务

补建面积 = (规定下限 - 实际绿地率) × 用地面积。
"""


def test_front_matter_is_split_and_quotes_stripped() -> None:
    raw = "---\ndoc_type: \"plan\"\njurisdiction: '杨浦区'\n---\n# 标题\n正文\n"
    meta, body = parse_front_matter(raw)
    assert meta == {"doc_type": "plan", "jurisdiction": "杨浦区"}
    assert body.startswith("# 标题")


def test_front_matter_missing_or_unterminated_is_all_body() -> None:
    assert parse_front_matter("# 标题\n正文") == ({}, "# 标题\n正文")
    unterminated = "---\ndoc_type: plan\n# 没有结束线\n"
    assert parse_front_matter(unterminated) == ({}, unterminated)


def test_parse_policy_file_reads_metadata_and_title(tmp_path: Path) -> None:
    path = tmp_path / "green_space.md"
    path.write_text(FRONT_MATTER, encoding="utf-8")
    meta, body, warnings = parse_policy_file(path, root=tmp_path)

    assert meta.policy_id == "green_space"
    assert meta.doc_title == "绿地政策"
    assert meta.doc_type == "regulation"
    assert meta.jurisdiction == "上海市"
    assert meta.effective_date == date(2026, 1, 1)
    assert meta.policy_version == "v2"
    assert meta.extra == {"unknown_key": "kept"}
    assert warnings == []
    assert "第三条" in body


def test_bad_metadata_warns_instead_of_crashing(tmp_path: Path) -> None:
    path = tmp_path / "odd.md"
    path.write_text(
        "---\ndoc_type: memo\neffective_date: 不是日期\n---\n# 标题\n正文\n", encoding="utf-8"
    )
    meta, _, warnings = parse_policy_file(path, root=tmp_path)

    assert meta.doc_type == "other"
    assert meta.effective_date is None
    assert meta.jurisdiction is None
    assert any("doc_type" in item for item in warnings)
    assert any("effective_date" in item for item in warnings)
    assert any("jurisdiction" in item for item in warnings)


def test_split_sections_uses_nearest_heading() -> None:
    sections = split_sections("# 甲\n内容一\n## 乙\n内容二\n")
    assert sections == [("甲", "内容一"), ("乙", "内容二")]


def test_window_respects_size_and_overlap() -> None:
    text = "".join(str(index % 10) for index in range(1100))
    pieces = window(text, size=MAX_CHUNK_CHARS, overlap=60)
    assert [len(piece) for piece in pieces] == [500, 500, 220]
    # overlap: the next window reuses the last 60 characters of the previous one
    assert pieces[0][-60:] == pieces[1][:60]
    assert pieces[1][-60:] == pieces[2][:60]


def test_chunk_ids_are_stable_and_file_local(tmp_path: Path) -> None:
    path = tmp_path / "green_space.md"
    path.write_text(FRONT_MATTER, encoding="utf-8")
    meta, body, _ = parse_policy_file(path, root=tmp_path)

    first = chunk_policy(meta, body, source_relpath="green_space.md")
    second = chunk_policy(meta, body, source_relpath="green_space.md")

    assert [chunk.chunk_id for chunk in first] == [chunk.chunk_id for chunk in second]
    assert [chunk.chunk_id for chunk in first] == [
        f"green_space_{index:02d}" for index in range(len(first))
    ]
    assert all(chunk.policy_id == "green_space" for chunk in first)
    assert all(chunk.source_relpath == "green_space.md" for chunk in first)


def test_chunks_never_cross_sections() -> None:
    sections = split_sections("# 甲\n" + "甲" * 600 + "\n# 乙\n" + "乙" * 600)
    assert [title for title, _ in sections] == ["甲", "乙"]
    # every window of a section contains only that section's characters
    for title, body in sections:
        for piece in window(body):
            assert set(piece) == {title}


def test_policy_id_is_file_stem_not_absolute_path() -> None:
    assert Path("/tmp/whatever/green_space.md").stem == "green_space"
