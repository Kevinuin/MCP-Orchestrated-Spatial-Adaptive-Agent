import { useState } from "react";
import type { Evidence } from "../types";

const SCORE_LABEL: Record<string, string> = {
  bm25: "关键词",
  rrf: "融合",
  rerank: "精排",
};

export function EvidenceList({ evidences, defaultOpen = false }: {
  evidences: Evidence[];
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  if (!evidences.length) return null;

  return <section className="evidence-block" aria-label="政策证据">
    <button className="evidence-toggle" onClick={() => setOpen(!open)} aria-expanded={open}>
      <span>政策依据</span>
      <span className="evidence-count">{evidences.length} 条</span>
      <span className="evidence-caret">{open ? "收起" : "展开"}</span>
    </button>
    {open && <ol className="evidence-list">
      {evidences.map((item, index) => <li className="evidence-card" key={`${item.policy_id}-${index}`}>
        <div className="evidence-head">
          <strong>{item.doc_title}</strong>
          {item.section && <span className="evidence-section">{item.section}</span>}
          {item.page !== null && <span className="evidence-page">第 {item.page} 页</span>}
          <span className="score-chip" title={`score_kind=${item.score_kind}`}>
            {SCORE_LABEL[item.score_kind] ?? item.score_kind} {item.score.toFixed(2)}
          </span>
        </div>
        <p className="evidence-excerpt">{item.excerpt}</p>
        <div className="evidence-meta">
          {item.jurisdiction && <span>{item.jurisdiction}</span>}
          {item.effective_date && <span>生效 {item.effective_date}</span>}
          <span className="evidence-id">{item.policy_id}</span>
        </div>
      </li>)}
    </ol>}
  </section>;
}
