import { CircleAlert } from "lucide-react";

const REASON_LABEL: Record<string, string> = {
  EVIDENCE_INSUFFICIENT: "现有资料没有找到足够信息",
  EVIDENCE_UNSUPPORTED: "找到相关资料，但不足以支持该结论",
  QUERY_OUT_OF_SCOPE: "该主题不在当前政策库覆盖范围内",
  POLICY_INDEX_UNAVAILABLE: "政策检索当前不可用",
  SPATIAL_DATA_UNAVAILABLE: "空间指标当前不可用",
  MCP_TIMEOUT: "工具响应超时",
  MCP_UNAVAILABLE: "工具服务不可用",
  HALLUCINATION_DETECTED: "答案未通过证据核验",
};

export function RefusalBanner({ code }: { code?: string | null }) {
  if (!code) return null;
  const label = REASON_LABEL[code] ?? "本次回答被停止";
  return <div className="refusal-banner" role="status">
    <CircleAlert size={16} />
    <span>{label}</span>
    <code className="refusal-code">{code}</code>
  </div>;
}
