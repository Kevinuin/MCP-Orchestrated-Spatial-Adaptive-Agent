import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { EvidenceList } from "./EvidenceList";
import { RefusalBanner } from "./RefusalBanner";
import { SpatialTable } from "./SpatialTable";
import { ToolTrace } from "./ToolTrace";
import type { Evidence, Reflection, SpatialResult, ToolTrace as ToolTraceModel } from "../types";

const evidence: Evidence = {
  policy_id: "urban_green_space_2026",
  doc_title: "城市绿地率控制与补建义务办法（示例）",
  section: "第三条 绿地率不足的补建义务",
  page: null,
  excerpt: "补建面积 = (规定下限 - 实际绿地率) × 用地面积。",
  effective_date: "2026-01-01",
  jurisdiction: "上海市",
  score: 7.747,
  score_kind: "bm25",
};

const spatial: SpatialResult = {
  rows: [
    {
      plot_id: "PLOT-0007",
      district: "杨浦区",
      area_m2: 22100,
      green_ratio: 0.56,
      far: 0.05,
      land_use: "G1",
      as_of: "2026-06-30",
      dataset_version: "2026.01",
    },
  ],
  matched_count: 1,
  returned_count: 1,
  truncated: false,
  dataset_version: "2026.01",
  as_of: "2026-06-30",
};

const tools: ToolTraceModel[] = [
  { name: "search_urban_policy", success: true, error: null, summary: "3 条证据", degraded: true },
  { name: "query_spatial_metrics", success: false, error: "SPATIAL_DATA_UNAVAILABLE", summary: "SPATIAL_DATA_UNAVAILABLE", degraded: false },
];

const reflection: Reflection = {
  status: "sufficient",
  action: "continue",
  reasons: ["evidence_ok"],
  missing_aspects: [],
  attempt: 0,
};

describe("structured surfaces", () => {
  it("renders evidence with section, jurisdiction and score kind", () => {
    const html = renderToStaticMarkup(<EvidenceList evidences={[evidence]} defaultOpen />);
    expect(html).toContain("政策依据");
    expect(html).toContain("第三条 绿地率不足的补建义务");
    expect(html).toContain("上海市");
    expect(html).toContain("关键词");
  });

  it("renders plot table with dataset version and percent conversion", () => {
    const html = renderToStaticMarkup(<SpatialTable spatial={spatial} />);
    expect(html).toContain("PLOT-0007");
    expect(html).toContain("56.0%");
    expect(html).toContain("2026.01");
  });

  it("marks failed tools and degraded mode in the trace", () => {
    const html = renderToStaticMarkup(
      <ToolTrace tools={tools} reflection={reflection} capabilities={["policy_search", "spatial_metrics"]} degraded />,
    );
    expect(html).toContain("trace-fail");
    expect(html).toContain("降级");
    expect(html).toContain("证据充足");
  });

  it("renders a refusal banner with the machine-readable code", () => {
    const html = renderToStaticMarkup(<RefusalBanner code="EVIDENCE_UNSUPPORTED" />);
    expect(html).toContain("不足以支持");
    expect(html).toContain("EVIDENCE_UNSUPPORTED");
  });
});
