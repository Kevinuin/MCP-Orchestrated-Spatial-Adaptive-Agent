import type { Reflection, ToolTrace } from "../types";

const TOOL_LABEL: Record<string, string> = {
  search_urban_policy: "政策检索",
  query_spatial_metrics: "地块指标",
};

const STATUS_LABEL: Record<Reflection["status"], string> = {
  sufficient: "证据充足",
  empty: "未检索到",
  unsupported: "证据不支撑",
  out_of_scope: "超出覆盖",
  tool_unavailable: "能力不可用",
};

const ACTION_LABEL: Record<Reflection["action"], string> = {
  continue: "继续生成",
  retry: "补查一次",
  replan: "补能力重规划",
  refuse: "拒答",
};

export function ToolTrace({ tools, reflection, capabilities, degraded }: {
  tools: ToolTrace[];
  reflection?: Reflection | null;
  capabilities?: string[];
  degraded?: boolean;
}) {
  if (!tools.length && !reflection) return null;

  return <div className="trace-bar" aria-label="执行轨迹">
    {(capabilities ?? []).length > 0 && <span className="trace-chip trace-capability">
      能力：{capabilities!.map((item) => TOOL_LABEL[item] ?? item).join(" + ")}
    </span>}
    {tools.map((tool, index) => <span
      key={`${tool.name}-${index}`}
      className={`trace-chip ${tool.success ? "trace-ok" : "trace-fail"}`}
      title={tool.error ?? tool.summary}
    >
      {TOOL_LABEL[tool.name] ?? tool.name}：{tool.success ? tool.summary : (tool.error ?? "失败")}
    </span>)}
    {reflection && <span className={`trace-chip ${reflection.action === "refuse" ? "trace-fail" : "trace-reflect"}`}>
      反思：{STATUS_LABEL[reflection.status] ?? reflection.status} → {ACTION_LABEL[reflection.action] ?? reflection.action}
    </span>}
    {degraded && <span className="trace-chip trace-degraded" title="缺少向量模型或精排模型">降级：仅关键词检索</span>}
  </div>;
}
