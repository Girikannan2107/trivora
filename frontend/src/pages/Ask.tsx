import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { PageProps } from "../App";
import { Card, Chip, cx, Empty, fmtDate, PageHead, StatusChip, TypeChip, useAsync } from "../ui";

type Msg = { role: "user" | "assistant"; content: string; meta?: any };

function renderAnswer(text: string) {
  // Bold (**x**) and inline citations [Title, date] rendered as chips — no HTML injection.
  return text.split("\n").map((line, i) => {
    const parts = line.split(/(\*\*[^*]+\*\*|\[[^\]]+,\s*\d{4}-\d{2}-\d{2}\])/g);
    return (
      <div key={i} className={cx(line.startsWith("- ") && "pl-3", "mb-1")}>
        {parts.map((p, j) => p.startsWith("**") ? <b key={j}>{p.slice(2, -2)}</b>
          : /^\[.+\]$/.test(p) ? <span key={j} className="mono text-[11px] bg-[#eaf0f8] text-navy px-1 py-0.5 rounded mx-0.5">{p.slice(1, -1)}</span>
          : <span key={j}>{p.replace(/^- /, "• ")}</span>)}
      </div>
    );
  });
}

export function Ask({ nav }: PageProps) {
  const spaces = useAsync(() => api.get("/api/learn/spaces"), []);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [q, setQ] = useState("");
  const [space, setSpace] = useState("");
  const [busy, setBusy] = useState(false);
  const [sel, setSel] = useState<number | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { end.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs]);

  const send = async (text = q) => {
    if (text.trim().length < 2) return;
    const history = msgs.map(({ role, content }) => ({ role, content }));
    setMsgs((m) => [...m, { role: "user", content: text }]);
    setQ("");
    setBusy(true);
    try {
      const r = await api.post("/api/ask", { question: text, history, project_filter: space || null });
      setMsgs((m) => { setSel(m.length); return [...m, { role: "assistant", content: r.answer, meta: r }]; });
    } catch (e: any) {
      setMsgs((m) => [...m, { role: "assistant", content: `Error: ${e.message}` }]);
    } finally { setBusy(false); }
  };
  const meta = sel != null ? msgs[sel]?.meta : null;

  return (
    <div>
      <PageHead title="Ask" sub="Answers only from the hub's memory · every claim cited · grounding checked claim by claim"
        right={<select className="inp w-60" value={space} onChange={(e) => setSpace(e.target.value)}><option value="">All spaces</option>{(spaces.data ?? []).map((s: any) => <option key={s.name}>{s.name}</option>)}</select>} />
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_420px] gap-3 items-start">
        <Card bodyClass="flex flex-col h-[calc(100vh-190px)] min-h-[460px]">
          <div className="flex-1 overflow-auto p-4 space-y-3">
            {!msgs.length && (
              <div className="text-center text-muted text-[13.5px] pt-8">
                <div className="mb-4">Ask what the hub already knows.</div>
                {["Why did FinSetu reject digital credit underwriting, and has anything changed?", "What did MedScan learn about offline sync?", "What pricing models have startups rejected?"].map((x) => (
                  <button key={x} className="block mx-auto mb-2 px-3 py-2 border border-line rounded-[3px] hover:bg-[#f6f6f3] text-ink" onClick={() => send(x)}>{x}</button>
                ))}
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={cx("flex", m.role === "user" ? "justify-end" : "justify-start")}>
                <div onClick={() => m.meta && setSel(i)} className={cx("max-w-[82%] rounded-[3px] px-4 py-3 text-[14px]", m.role === "user" ? "bg-navy text-white" : cx("bg-[#f7f7f4] border", sel === i ? "border-navy" : "border-line", m.meta && "cursor-pointer"))}>
                  {m.role === "assistant" ? renderAnswer(m.content) : m.content}
                  {m.meta && (
                    <div className="flex items-center gap-2 mt-2 pt-2 border-t border-line">
                      <Chip tone={m.meta.grounding_score >= 75 ? "green" : m.meta.grounding_score >= 45 ? "amber" : "red"}>Grounding {m.meta.grounding_score}%</Chip>
                      <span className="text-[11.5px] text-muted">{m.meta.citations.length} sources · {m.meta.traversed_edges_count} evolution edge(s) · {m.meta.retrieval_mode}</span>
                    </div>
                  )}
                </div>
              </div>
            ))}
            {busy && <div className="mono text-[12px] text-faint">retrieving through the memory graph…</div>}
            <div ref={end} />
          </div>
          <form className="border-t border-line p-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); send(); }}>
            <input className="inp flex-1 h-10" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about a decision, a rejection, a fix…" />
            <button className="btn btn-primary h-10" disabled={busy || q.trim().length < 2}>Ask</button>
          </form>
        </Card>
        <div className="space-y-3">
          <Card title="Grounding check" sub={meta ? meta.grounding_explanation : ""}>
            {meta ? (
              <div className="divide-y divide-line max-h-64 overflow-auto">
                {meta.claims.map((c: any, i: number) => (
                  <div key={i} className="px-4 py-2 text-[12.5px] flex gap-2">
                    <span className={c.supported ? "text-good" : "text-crit"}>{c.supported ? "✓" : "✕"}</span>
                    <span className="flex-1">{c.claim.replace(/\*\*/g, "")}</span>
                    <span className="mono text-faint">{c.cited ? c.support.toFixed(2) : "no cite"}</span>
                  </div>
                ))}
              </div>
            ) : <Empty>Ask something to see each claim checked against its cited source.</Empty>}
          </Card>
          <Card title="Sources" sub={meta ? `${meta.citations.length}` : ""}>
            {meta?.citations.map((c: any) => (
              <button key={c.memory_id} className="block w-full text-left px-4 py-2.5 border-b border-line/70 hover:bg-[#fafaf8]" onClick={() => nav(`learn/article/${c.document_id}`)}>
                <div className="flex gap-1.5 mb-1"><TypeChip type={c.memory_type} /><StatusChip status={c.status} />{c.hop_depth === 1 && <Chip tone="violet">1-hop</Chip>}<span className="mono text-[11px] text-faint ml-auto">{c.relevance.toFixed(2)}</span></div>
                <div className="text-[13px] font-medium">{c.summary}</div>
                <div className="text-[11.5px] text-muted">{c.doc_title} · {fmtDate(c.doc_date)}</div>
              </button>
            )) ?? <Empty>—</Empty>}
          </Card>
        </div>
      </div>
    </div>
  );
}
