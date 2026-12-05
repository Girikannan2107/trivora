import { useState } from "react";
import { api } from "../api";
import type { PageProps } from "../App";
import { Card, Chip, cx, Empty, ErrorBox, fmtDate, LANG, PageHead, StatusChip, TypeChip } from "../ui";

const KIND: Record<string, { label: string; color: string; bg: string }> = {
  "repeat-risk": { label: "Repeat risk — tried and rejected", color: "#d92d20", bg: "#fdf3f2" },
  opportunity: { label: "Opportunity — the blocker was lifted", color: "#15803d", bg: "#f2faf5" },
  superseded: { label: "Superseded — follow the newer decision", color: "#d97706", bg: "#fffaf0" },
  reuse: { label: "Reuse — someone solved this", color: "#1f3a5f", bg: "#f4f7fb" },
  changed: { label: "The ground changed", color: "#6d28d9", bg: "#f6f2fd" },
};

const EXAMPLES = [
  "We plan instant digital credit for rural kirana stores using Account Aggregator bank statements",
  "Let farmers book cold storage slots over WhatsApp and pay by UPI",
  "Launch a freemium test-prep app for vernacular students",
  "Build realtime sync for ASHA workers' tablets in villages with 2G",
];

export function RadarPage({ nav }: PageProps) {
  const [project, setProject] = useState("Cohort-05 new venture");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [res, setRes] = useState<any>(null);

  const run = async (q = text) => {
    if (q.trim().length < 3) return;
    setText(q);
    setBusy(true);
    setError("");
    try {
      setRes(await api.post("/api/deja-vu", { current_project: project, query_text: q, top_k: 6 }));
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };

  return (
    <div>
      <PageHead title="Déjà Vu Radar" sub="Describe a plan · TRIVORA finds what earlier cohorts tried, why, and what has changed since (HippoRAG graph retrieval)" />
      <div className="grid grid-cols-1 xl:grid-cols-[400px_1fr] gap-3 items-start">
        <Card title="Your plan">
          <div className="p-4 space-y-3">
            <div><div className="lbl mb-1">Venture / initiative</div><input className="inp w-full" value={project} onChange={(e) => setProject(e.target.value)} /></div>
            <div><div className="lbl mb-1">What are you planning? (any language)</div>
              <textarea className="inp w-full h-32 py-2 leading-snug" value={text} onChange={(e) => setText(e.target.value)} placeholder="We want to…" /></div>
            <button className="btn btn-primary w-full" disabled={busy || text.trim().length < 3} onClick={() => run()}>{busy ? "Scanning memory…" : "Scan for déjà vu"}</button>
            {error && <div className="text-crit text-[13px]">{error}</div>}
            <div className="pt-1">
              <div className="lbl mb-1.5">Try one</div>
              {EXAMPLES.map((e) => <button key={e} className="block w-full text-left text-[13px] px-3 py-2 mb-1.5 border border-line rounded-[3px] hover:bg-[#f6f6f3]" onClick={() => run(e)}>{e}</button>)}
            </div>
          </div>
        </Card>
        <div className="min-w-0">
          {!res && !busy && <Card><Empty>Results appear here: each match says what happened then, why, what changed since, and what to do now.</Empty></Card>}
          {res && (
            <>
              <div className={cx("card px-4 py-3 mb-3 border-l-4", res.deja_vu_detected ? "border-l-crit" : "border-l-good")}>
                <div className="flex flex-wrap items-center gap-3">
                  <b className="text-[16px]">{res.deja_vu_detected ? "Institutional déjà vu detected" : "No déjà vu — nothing in memory matches closely"}</b>
                  {res.deja_vu_detected && <span className="text-[13px] text-muted">{res.alerts.length} match(es) across {res.projects_referenced_count} startup(s) · top score {(res.top_relevance_score * 100).toFixed(0)}</span>}
                  <span className="ml-auto mono text-[11.5px] text-faint">{res.retrieval_mode} · run {res.run_id.slice(0, 8)}</span>
                </div>
                {res.linked_phrases.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5 items-center"><span className="text-[12px] text-muted">Linked phrase nodes:</span>{res.linked_phrases.map(([p, w]: [string, number]) => <span key={p} className="mono text-[11.5px] bg-[#f1ecfb] text-violet px-1.5 py-0.5 rounded">{p} {w.toFixed(2)}</span>)}</div>}
              </div>
              <div className="space-y-3">
                {res.alerts.map((a: any) => {
                  const k = KIND[a.kind] ?? KIND.reuse;
                  return (
                    <section key={a.memory_id} className="card border-l-4" style={{ borderLeftColor: k.color }}>
                      <div className="px-4 py-2.5 flex flex-wrap items-center gap-2 border-b border-line" style={{ background: k.bg }}>
                        <b className="text-[13.5px]" style={{ color: k.color }}>{k.label}</b>
                        <span className="ml-auto mono text-[12px]">score {(a.relevance_score * 100).toFixed(0)} <span className="text-faint">= 0.5·ppr {a.score_breakdown.ppr} + 0.3·dense {a.score_breakdown.dense} + 0.2·kw {a.score_breakdown.keyword}</span></span>
                      </div>
                      <div className="p-4 grid md:grid-cols-[1fr_1fr] gap-4">
                        <div>
                          <div className="flex flex-wrap gap-1.5 mb-1.5"><TypeChip type={a.memory_type} /><StatusChip status={a.status} />{!a.verified && <Chip tone="amber">Unverified</Chip>}{a.original_language !== "en" && <Chip tone="violet">{LANG[a.original_language]}</Chip>}</div>
                          <div className="font-semibold text-[15px]">{a.past_match}</div>
                          <div className="text-[12.5px] text-muted mt-0.5">{a.past_project} · {a.past_team} · {fmtDate(a.past_date)}</div>
                          <div className="mt-3"><div className="mono text-[11px] tracking-wider text-muted">WHY, THEN</div><div className="text-[13.5px]">{a.why_it_happened_then}</div></div>
                        </div>
                        <div>
                          <div className="mono text-[11px] tracking-wider text-muted">WHAT HAS CHANGED SINCE</div>
                          <div className="text-[13.5px] mb-3">{a.what_has_changed_since}</div>
                          <div className="mono text-[11px] tracking-wider text-muted">WHAT TO DO NOW</div>
                          <div className="text-[13.5px] font-medium" style={{ color: k.color }}>{a.recommended_action}</div>
                        </div>
                      </div>
                      {a.evolution.length > 0 && (
                        <div className="px-4 pb-3">
                          {a.evolution.map((e: any, i: number) => <div key={i} className="text-[12.5px] text-[#3c3c38]"><span className="mono text-navy">{e.direction === "in" ? `← ${e.relation_type}` : `${e.relation_type} →`}</span> {e.summary} <span className="text-faint">({e.project}, {fmtDate(e.date)})</span></div>)}
                        </div>
                      )}
                      <div className="px-4 py-2 border-t border-line flex items-center gap-3 text-[12.5px]">
                        <button className="link" onClick={() => nav(`learn/article/${a.source_doc_id}`)}>Source: {a.source_doc_title}</button>
                        {a.pending_proposals > 0 && <Chip tone="blue">{a.pending_proposals} change(s) awaiting review</Chip>}
                      </div>
                    </section>
                  );
                })}
              </div>
            </>
          )}
          {error && <ErrorBox error={error} />}
        </div>
      </div>
    </div>
  );
}
