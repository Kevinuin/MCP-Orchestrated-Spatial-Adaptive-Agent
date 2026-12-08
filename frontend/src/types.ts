export type Strategy = "direct" | "single" | "multi" | "agent" | "refuse";

export interface Citation {
  document_id: string;
  title: string;
  chunk_id: string;
  section: string | null;
}

export interface Evidence {
  policy_id: string;
  doc_title: string;
  section: string | null;
  page: number | null;
  excerpt: string;
  effective_date: string | null;
  jurisdiction: string | null;
  score: number;
  score_kind: string;
}

export interface SpatialFact {
  plot_id: string;
  district: string;
  area_m2: number;
  green_ratio: number;
  far: number;
  land_use: string;
  as_of: string;
  dataset_version: string;
}

export interface SpatialResult {
  rows: SpatialFact[];
  matched_count: number;
  returned_count: number;
  truncated: boolean;
  dataset_version: string;
  as_of: string;
}

export interface Reflection {
  status: "sufficient" | "empty" | "unsupported" | "out_of_scope" | "tool_unavailable";
  action: "continue" | "retry" | "replan" | "refuse";
  reasons: string[];
  missing_aspects: string[];
  attempt: number;
}

export interface ToolTrace {
  name: string;
  success: boolean;
  error: string | null;
  summary: string;
  degraded: boolean;
}

export interface ActionProposal {
  action_id: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  risk: string;
  summary: string;
}

export interface ChatResponse {
  answer: string;
  session_id: string;
  trace_id: string;
  intent: string | null;
  complexity: string | null;
  strategy: Strategy | null;
  citations: Citation[];
  pending_action: ActionProposal | null;
  refused: boolean;
  error_code: string | null;
  latency: { total_ms: number };
  // F5 additive fields; older backends omit them, so every field is optional.
  capabilities?: string[];
  capability_rationale?: string;
  evidences?: Evidence[];
  spatial?: SpatialResult | null;
  reflection?: Reflection | null;
  tools?: ToolTrace[];
  degraded?: boolean;
  index_version?: string | null;
}

export interface ChatRequest {
  message: string;
  session_id?: string;
  user_id: string;
  confirm_action_id?: string;
}

export interface Capabilities {
  database: string;
  cache: string;
  vector_store: string;
  retriever: string;
  reranker: string;
  llm: string;
  degraded: boolean;
}

export type StreamEvent =
  | { event: "started"; trace_id: string }
  | { event: "node"; node: string; intent?: string; strategy?: Strategy; reflection?: Reflection }
  | { event: "tool"; name: string; success: boolean; summary: string; degraded: boolean }
  | { event: "token"; text: string }
  | { event: "answer"; data: ChatResponse }
  | { event: "done"; trace_id: string };

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  state: "complete" | "streaming" | "error" | "stopped";
  citations?: Citation[];
  pendingAction?: ActionProposal | null;
  strategy?: Strategy | null;
  traceId?: string;
  latencyMs?: number;
  evidences?: Evidence[];
  spatial?: SpatialResult | null;
  reflection?: Reflection | null;
  tools?: ToolTrace[];
  capabilities?: string[];
  degraded?: boolean;
  refused?: boolean;
  errorCode?: string | null;
  progress?: string | null;
}

export interface Conversation {
  id: string;
  title: string;
  updatedAt: number;
  sessionId?: string;
  messages: Message[];
}
