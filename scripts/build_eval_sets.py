"""Generate and verify the spatial evaluation datasets (F5 T5).

The datasets are committed so runs are reproducible; this script is the single
source of truth. ``--check`` fails when the committed JSONL drifts.

Usage::

    python scripts/build_eval_sets.py            # write eval/dataset/*.jsonl
    python scripts/build_eval_sets.py --check    # verify, exit 2 on drift
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

DATASET_DIR = REPO_ROOT / "eval" / "dataset"
FIXTURE_CSV = REPO_ROOT / "data" / "fixtures" / "plots.csv"

METRICS = ["spatial_metrics"]
POLICY = ["policy_search"]
BOTH = ["spatial_metrics", "policy_search"]
DIRECT: list[str] = []


def _routing_rows() -> list[dict[str, Any]]:
    cases: list[tuple[str, list[str]]] = [
        # --- policy only (15)
        ("绿地率不足的补建义务是什么", POLICY),
        ("绿地率要求有哪些", POLICY),
        ("城市更新单元认定条件是什么", POLICY),
        ("申报材料需要哪些", POLICY),
        ("公示多少天", POLICY),
        ("绿地率的定义是什么", POLICY),
        ("数据版本怎么管理", POLICY),
        ("缺测值怎么处理", POLICY),
        ("引用数值要注明什么", POLICY),
        ("办法的适用范围是什么", POLICY),
        ("工业用地绿地率下限是多少", POLICY),
        ("屋顶绿化怎么折算", POLICY),
        ("单元内补建优先序怎么排", POLICY),
        ("本办法什么时候施行", POLICY),
        ("第三条规定了什么", POLICY),
        # --- metrics only (15)
        ("PLOT-0007 的绿地率是多少", METRICS),
        ("PLOT-0002 和 PLOT-0005 的面积", METRICS),
        ("哪些地块绿地率低于 30%", METRICS),
        ("杨浦区的平均容积率", METRICS),
        ("面积不小于 5000 平方米的地块", METRICS),
        ("容积率大于 2 的居住用地", METRICS),
        ("静安区绿地率最高的地块", METRICS),
        ("公共绿地的面积合计", METRICS),
        ("浦东新区容积率超过 3 的地块", METRICS),
        ("绿地率不超过 30% 的地块有多少", METRICS),
        ("面积小于 5000 平方米的地块清单", METRICS),
        ("徐汇区居住用地的数量", METRICS),
        ("PLOT-0031 的容积率", METRICS),
        ("绿地率高于 50% 的地块", METRICS),
        ("M0 用地的平均绿地率", METRICS),
        # --- both (15)
        ("哪些地块绿地率低于 30%，要承担什么补建义务", BOTH),
        ("PLOT-0002 是否符合绿地率要求", BOTH),
        ("容积率大于 2 的地块需要承担什么义务", BOTH),
        ("杨浦区绿地率不足 30% 的地块有什么补建要求", BOTH),
        ("哪些地块要补建，依据哪一条", BOTH),
        ("静安区绿地率低于 30% 的地块怎么处理", BOTH),
        ("找出容积率大于 2.0 且绿地率低于 30% 的居住用地，说明政策要求", BOTH),
        ("PLOT-0019 是否适用城市更新单元政策", BOTH),
        ("浦东新区低绿地率地块的补建义务", BOTH),
        ("哪些居住用地需要承担补建义务", BOTH),
        ("面积大于 30000 平方米的地块受什么政策约束", BOTH),
        ("公共绿地是否需要补建", POLICY),
        ("杨浦区容积率超过 2 的地块有哪些，政策怎么要求", BOTH),
        ("绿地率低于 30% 的工业用地依据哪条整改", BOTH),
        ("PLOT-0016 的绿地率是否达标，不达标怎么处理", BOTH),
        # --- direct (15)
        ("你好", DIRECT),
        ("您好", DIRECT),
        ("hi", DIRECT),
        ("hello", DIRECT),
        ("在吗", DIRECT),
        ("谢谢", DIRECT),
        ("多谢", DIRECT),
        ("你好！", DIRECT),
        ("您好。", DIRECT),
        ("hi!", DIRECT),
        ("hello.", DIRECT),
        ("在吗？", DIRECT),
        ("谢谢！", DIRECT),
        ("多谢。", DIRECT),
        ("您好！", DIRECT),
    ]
    return [
        {"id": f"routing-{index:02d}", "query": query, "expected_capabilities": expected}
        for index, (query, expected) in enumerate(cases, start=1)
    ]


def _retrieval_rows() -> list[dict[str, Any]]:
    cases: list[tuple[str, str, str]] = [
        # green_space_2026
        ("补建面积怎么计算", "urban_green_space_2026", "第三条"),
        ("绿地率低于 30% 要承担什么", "urban_green_space_2026", "第三条"),
        ("新建居住用地绿地率不得低于多少", "urban_green_space_2026", "第二条"),
        ("工业用地绿地率上下限", "urban_green_space_2026", "第二条"),
        ("屋顶绿化可以折算多少", "urban_green_space_2026", "第四条"),
        ("补建绿地什么时候验收", "urban_green_space_2026", "第四条"),
        ("城市更新单元绿地率如何统一核算", "urban_green_space_2026", "第五条"),
        ("本办法适用范围", "urban_green_space_2026", "第一条"),
        ("改建居住用地绿地率下限", "urban_green_space_2026", "第二条"),
        ("补建面积不足 3% 怎么算", "urban_green_space_2026", "第三条"),
        ("垂直绿化折算比例", "urban_green_space_2026", "第四条"),
        ("绿地率数据口径", "urban_green_space_2026", "第六条"),
        ("本办法什么时候施行", "urban_green_space_2026", "附则"),
        # urban_renewal_unit_2026
        ("城市更新单元认定条件", "urban_renewal_unit_2026", "第二条"),
        ("单元平均绿地率低于 30%", "urban_renewal_unit_2026", "第二条"),
        ("建成年代 2000 年以前", "urban_renewal_unit_2026", "第二条"),
        ("单元用地面积不小于 5000", "urban_renewal_unit_2026", "第二条"),
        ("单元内补建优先序", "urban_renewal_unit_2026", "第三条"),
        ("公共绿地相邻地块优先", "urban_renewal_unit_2026", "第三条"),
        ("跨地块平衡绿地率", "urban_renewal_unit_2026", "第三条"),
        ("申报材料清单", "urban_renewal_unit_2026", "第四条"),
        ("公示多少天", "urban_renewal_unit_2026", "第六条"),
        ("专家论证程序", "urban_renewal_unit_2026", "第六条"),
        ("单元补建总量 90%", "urban_renewal_unit_2026", "第五条"),
        ("杨浦区更新单元办法适用范围", "urban_renewal_unit_2026", "附则"),
        ("单元认定目的", "urban_renewal_unit_2026", "第一条"),
        # plot_data_guideline_2026
        ("绿地率定义", "plot_data_guideline_2026", "第二条"),
        ("用地面积是否含代征道路", "plot_data_guideline_2026", "第二条"),
        ("绿地面积怎么反算", "plot_data_guideline_2026", "第二条"),
        ("绿地率保留几位小数", "plot_data_guideline_2026", "第三条"),
        ("数据版本格式", "plot_data_guideline_2026", "第四条"),
        ("数据截面日期是什么", "plot_data_guideline_2026", "第四条"),
        ("缺测值如何处理", "plot_data_guideline_2026", "第五条"),
        ("绿地率大于 1 怎么办", "plot_data_guideline_2026", "第五条"),
        ("政策阈值如何判断", "plot_data_guideline_2026", "第六条"),
        ("数值与条文如何配合", "plot_data_guideline_2026", "第六条"),
        ("引用数值要注明什么", "plot_data_guideline_2026", "第七条"),
        ("引用条文要注明什么", "plot_data_guideline_2026", "第七条"),
        ("无法给出证据怎么办", "plot_data_guideline_2026", "第七条"),
        ("指引适用范围", "plot_data_guideline_2026", "第一条"),
    ]
    return [
        {
            "id": f"retrieval-{index:02d}",
            "query": query,
            "expected_policy_id": policy_id,
            "expected_section_contains": section,
        }
        for index, (query, policy_id, section) in enumerate(cases, start=1)
    ]


SPATIAL_QUERIES: list[dict[str, Any]] = [
    {"plot_ids": ["PLOT-0007"]},
    {"plot_ids": ["PLOT-0002", "PLOT-0005"]},
    {"plot_ids": ["PLOT-0039"]},
    {"filters": {"district_in": ["杨浦区"]}},
    {"filters": {"district_in": ["徐汇区"]}},
    {"filters": {"district_in": ["浦东新区"]}},
    {"filters": {"district_in": ["静安区"]}},
    {"filters": {"land_use_in": ["R2"]}},
    {"filters": {"land_use_in": ["R1"]}},
    {"filters": {"land_use_in": ["G1"]}},
    {"filters": {"land_use_in": ["M0"]}},
    {"filters": {"land_use_in": ["B1", "C2"]}},
    {"filters": {"green_ratio": {"lt": 0.30}}},
    {"filters": {"green_ratio": {"lte": 0.30}}},
    {"filters": {"green_ratio": {"gt": 0.50}}},
    {"filters": {"green_ratio": {"gte": 0.50, "lte": 0.60}}},
    {"filters": {"far": {"gt": 2.5}}},
    {"filters": {"far": {"gte": 3.0}}},
    {"filters": {"far": {"lt": 1.0}}},
    {"filters": {"area_m2": {"gte": 30000}}},
    {"filters": {"area_m2": {"lt": 5000}}},
    {"filters": {"area_m2": {"gte": 10000, "lte": 20000}}},
    {
        "filters": {
            "land_use_in": ["R1", "R2"],
            "green_ratio": {"lt": 0.30},
            "far": {"gt": 2.0},
        }
    },
    {"filters": {"district_in": ["浦东新区"], "land_use_in": ["R2"]}},
    {"filters": {"district_in": ["静安区"], "green_ratio": {"gt": 0.50}}},
    {"filters": {"land_use_in": ["G1"], "area_m2": {"gt": 30000}}},
    {"order_by": "far", "descending": True, "limit": 5},
    {"order_by": "plot_id", "descending": False, "limit": 3},
    {"filters": {"land_use_in": ["B1"], "green_ratio": {"lt": 0.30}, "far": {"gt": 2.0}}},
    {"filters": {"district_in": ["杨浦区"], "green_ratio": {"lt": 0.30}}},
]


def _load_rows() -> list[dict[str, str]]:
    with FIXTURE_CSV.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _matches(row: dict[str, str], query: dict[str, Any]) -> bool:
    plot_ids = query.get("plot_ids") or []
    if plot_ids and row["plot_id"] not in plot_ids:
        return False
    filters = query.get("filters") or {}
    district_in = filters.get("district_in") or []
    if district_in and row["district"] not in district_in:
        return False
    land_use_in = filters.get("land_use_in") or []
    if land_use_in and row["land_use"] not in land_use_in:
        return False
    for field in ("green_ratio", "far", "area_m2"):
        bounds = filters.get(field) or {}
        value = float(row[field])
        for operator, bound in bounds.items():
            if operator == "gte" and not value >= bound:
                return False
            if operator == "gt" and not value > bound:
                return False
            if operator == "lte" and not value <= bound:
                return False
            if operator == "lt" and not value < bound:
                return False
    return True


def _expected(rows: list[dict[str, str]], query: dict[str, Any]) -> tuple[list[str], int]:
    matched = [row for row in rows if _matches(row, query)]
    order_by = query.get("order_by", "plot_id")
    descending = bool(query.get("descending", False))
    matched.sort(
        key=lambda row: float(row[order_by]) if order_by != "plot_id" else row["plot_id"],
        reverse=descending,
    )
    limit = int(query.get("limit", 10))
    return [row["plot_id"] for row in matched[:limit]], len(matched)


def _spatial_rows() -> list[dict[str, Any]]:
    rows = _load_rows()
    output: list[dict[str, Any]] = []
    for index, query in enumerate(SPATIAL_QUERIES, start=1):
        plot_ids, matched = _expected(rows, query)
        output.append(
            {
                "id": f"spatial-{index:02d}",
                "query": query,
                "expected_plot_ids": plot_ids,
                "expected_matched_count": matched,
            }
        )
    return output


def _e2e_rows() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = [
        {
            "query": "绿地率不足的补建义务是什么",
            "expect_refused": False,
            "expect_tools": ["search_urban_policy"],
            "must_contain": ["补建"],
            "min_evidence": 1,
        },
        {
            "query": "PLOT-0007 的绿地率是多少",
            "expect_refused": False,
            "expect_tools": ["query_spatial_metrics"],
            "must_contain": ["PLOT-0007", "2026.01"],
            "min_evidence": 0,
        },
        {
            "query": "哪些地块绿地率低于 30%，要承担什么补建义务",
            "expect_refused": False,
            "expect_tools": ["query_spatial_metrics", "search_urban_policy"],
            "must_contain": ["地块", "补建"],
            "min_evidence": 1,
        },
        {
            "query": "补建比例是多少",
            "expect_refused": True,
            "expect_error_code": "EVIDENCE_UNSUPPORTED",
            "expect_tools": ["search_urban_policy"],
            "must_contain": ["不足以支持"],
            "min_evidence": 0,
        },
        {
            "query": "充电桩补贴怎么申请",
            "expect_refused": True,
            "expect_error_code": "QUERY_OUT_OF_SCOPE",
            "expect_tools": ["search_urban_policy"],
            "must_contain": ["覆盖范围"],
            "min_evidence": 0,
        },
        {
            "query": "不存在区的绿地率要求是什么",
            "expect_refused": True,
            "expect_error_code": "EVIDENCE_INSUFFICIENT",
            "expect_tools": ["query_spatial_metrics", "search_urban_policy"],
            "must_contain": ["没有找到"],
            "min_evidence": 0,
        },
        {
            "query": "第三条规定了什么",
            "expect_refused": False,
            "expect_tools": ["search_urban_policy"],
            "must_contain": ["第三条"],
            "min_evidence": 1,
        },
        {
            "query": "哪些地块容积率大于 2",
            "expect_refused": False,
            "expect_tools": ["query_spatial_metrics"],
            "must_contain": ["地块"],
            "min_evidence": 0,
        },
        {
            "query": "静安区绿地率低于 30% 的地块",
            "expect_refused": False,
            "expect_tools": ["query_spatial_metrics"],
            "must_contain": ["地块"],
            "min_evidence": 0,
        },
        {
            "query": "你好",
            "expect_refused": False,
            "expect_tools": [],
            "must_contain": [],
            "min_evidence": 0,
        },
        {
            "query": "绿地率要求是什么",
            "expect_refused": False,
            "expect_tools": ["search_urban_policy"],
            "must_contain": ["绿地率"],
            "min_evidence": 1,
        },
        {
            "query": "PLOT-9999 的绿地率",
            "expect_refused": True,
            "expect_error_code": "EVIDENCE_INSUFFICIENT",
            "expect_tools": ["query_spatial_metrics"],
            "must_contain": ["没有找到"],
            "min_evidence": 0,
        },
        {
            "query": "公共绿地要满足什么绿地率",
            "expect_refused": False,
            "expect_tools": ["search_urban_policy"],
            "must_contain": ["绿地率"],
            "min_evidence": 1,
        },
        {
            "query": "面积大于 30000 平方米的地块受什么政策约束",
            "expect_refused": False,
            "expect_tools": ["query_spatial_metrics", "search_urban_policy"],
            "must_contain": ["地块"],
            "min_evidence": 1,
        },
        {
            "query": "容积率大于 2.5 的居住用地有哪些",
            "expect_refused": False,
            "expect_tools": ["query_spatial_metrics"],
            "must_contain": ["地块"],
            "min_evidence": 0,
        },
    ]
    return [{"id": f"e2e-{index:02d}", **case} for index, case in enumerate(cases, start=1)]


DATASETS: dict[str, list[dict[str, Any]]] = {}


def build() -> dict[str, list[dict[str, Any]]]:
    return {
        "routing_60.jsonl": _routing_rows(),
        "retrieval_40.jsonl": _retrieval_rows(),
        "spatial_30.jsonl": _spatial_rows(),
        "e2e_15.jsonl": _e2e_rows(),
    }


def write(dataset_dir: Path) -> list[Path]:
    dataset_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, rows in build().items():
        path = dataset_dir / name
        text = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n"
        path.write_text(text, encoding="utf-8", newline="\n")
        written.append(path)
    return written


def check(dataset_dir: Path) -> list[str]:
    problems: list[str] = []
    for name, rows in build().items():
        path = dataset_dir / name
        if not path.exists():
            problems.append(f"missing: {name}")
            continue
        expected = "\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n"
        if path.read_text(encoding="utf-8") != expected:
            problems.append(f"drift: {name}")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build/verify spatial evaluation datasets.")
    parser.add_argument("--check", action="store_true", help="verify committed files")
    args = parser.parse_args(argv)

    if args.check:
        problems = check(DATASET_DIR)
        if problems:
            for problem in problems:
                print(problem)
            return 2
        print("eval datasets in sync")
        return 0

    for path in write(DATASET_DIR):
        print(f"wrote {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
