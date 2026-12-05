import { useEffect, useRef, useState } from "react";
import { BookmarkPlus, CalendarClock, FileText, GitBranch, HelpCircle, MessageSquareText, Plus, Send, ShieldCheck, Trash2, Undo2 } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { AskExtras } from "../features";
import { FaqEditor } from "./Faq";
import { Chip, Cited, cx, Empty, fmtDate, ago, Notice, VisChip } from "../ui";

type Citation = { n: number; chunk_id: string; document_id: string; title: string; section: string; page: number | null;
  startup: string | null; date: string | null; visibility: string; text: string; score: number; signals: Record<string, number | string> };
type Turn = { id?: string; role: "user" | "assistant"; content: string; meta?: any };

const STARTERS = [
  "Why did PayKirana switch away from Northbank?",
  "How did VitalLink fix the night-time data gaps?",
  "Why was the AI cough screening feature abandoned?",
  "What changed in the state EV subsidy policy?",
];

export function Ask() {
  const { query, go, user } = useNav();
  const staff = user.role === "manager" || user.role === "admin";
  const [parent, setParent] = useState<string | null>(null);
  const [faqDraft, setFaqDraft] = useState<any>(null);
  const [convs, setConvs] = useState<any[]>([]);
  const [convId, setConvId] = useState<string | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [q, setQ] = useState("");
  const [asOf, setAsOf] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [active, setActive] = useState<{ cites: Citation[]; n: number | null } | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const started = useRef<string | null>(null);

  const loadConvs = () => api.get("/api/conversations").then(setConvs).catch(() => {});
  useEffect(() => { loadConvs(); }, []);
  useEffect(() => { bottom.current?.scrollIntoView({ behavior: "smooth" }); }, [turns, busy]);
  // a question from the search box (/ask?q=…); the tab stays open, so this follows every new one
  const incoming = query.get("q");
  useEffect(() => {
    if (incoming && started.current !== incoming) { started.current = incoming; reset(); ask(incoming, null); go("/ask"); }
    if (!incoming) started.current = null;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [incoming]);

  const open = async (id: string) => {
    const c = await api.get(`/api/conversations/${id}`);
    setConvId(id);
    setTurns(c.messages.map((m: any) => ({ id: m.id, role: m.role, content: m.content, meta: m.meta })));
    const last = [...c.messages].reverse().find((m: any) => m.role === "assistant");
    setActive(last ? { cites: last.meta.citations || [], n: null } : null);
    api.get(`/api/conversations/${id}/lineage`).then((l) => setParent(l.parent_id)).catch(() => setParent(null));
  };

  // fork: a new conversation with the turns up to this one. Rewind: up to just before a question,
  // which is then put back in the box to change and ask again. The original conversation stays.
  const fork = async (i: number, rewind: boolean) => {
    if (!convId || !turns[i]?.id) return;
    const f = await api.post(`/api/conversations/${convId}/fork`, { message_id: turns[i].id, include: !rewind });
    await open(f.conversation_id);
    loadConvs();
    if (rewind) setQ(turns[i].content);
  };

  const ask = async (question: string, conv: string | null = convId) => {
    if (!question.trim() || busy) return;
    setBusy(true); setError(""); setQ("");
    setTurns((t) => [...t, { role: "user", content: question }]);
    try {
      const r = await api.post("/api/ask", { question, conversation_id: conv, as_of: asOf || null });
      setConvId(r.conversation_id);
      setTurns((t) => [...t, { role: "assistant", content: r.answer, meta: r }]);
      setActive({ cites: r.citations, n: null });
      loadConvs();
      // pick up the stored message ids, so any turn can be forked or rewound
      api.get(`/api/conversations/${r.conversation_id}`).then((c) => setTurns((t) => t.map((x, k) => ({ ...x, id: c.messages[k]?.id ?? x.id })))).catch(() => {});
    } catch (e: any) {
      setError(e.message);
      setTurns((t) => t.slice(0, -1));
    } finally { setBusy(false); }
  };

  const reset = () => { setConvId(null); setTurns([]); setActive(null); setParent(null); };

  return (
    <div className="grid xl:grid-cols-[230px_1fr_380px] lg:grid-cols-[1fr_360px] gap-4 h-[calc(100vh-112px)]">
      <aside className="hidden xl:flex flex-col card overflow-hidden">
        <div className="p-3 border-b border-line"><button className="btn w-full" onClick={reset}><Plus size={15} />New conversation</button></div>
        <div className="flex-1 overflow-y-auto">
          {convs.map((c) => (
            <div key={c.id} className={cx("group flex items-center gap-1 px-3 py-2.5 border-b border-line cursor-pointer hover:bg-slate-50", convId === c.id && "bg-lav")} onClick={() => open(c.id)}>
              <div className="flex-1 min-w-0">
                <div className="text-[13px] truncate">{c.title}</div>
                <div className="text-[11.5px] text-faint">{ago(c.updated_at)}</div>
              </div>
              <button className="opacity-0 group-hover:opacity-100 text-faint hover:text-crit" aria-label="Delete conversation"
                onClick={(e) => { e.stopPropagation(); api.del(`/api/conversations/${c.id}`).then(() => { if (convId === c.id) reset(); loadConvs(); }); }}>
                <Trash2 size={14} />
              </button>
            </div>
          ))}
          {!convs.length && <div className="p-4 text-[12.5px] text-faint">Your conversations appear here.</div>}
        </div>
      </aside>

      <section className="card flex flex-col overflow-hidden">
        <div className="card-h">
          <div className="flex items-center gap-2"><MessageSquareText size={18} className="text-brand" /><span className="card-t">Ask Echo</span></div>
          <label className="flex items-center gap-2 text-[12.5px] text-muted" title="Answer from what the hub knew on this date">
            <CalendarClock size={15} />As of
            <input type="date" className="inp h-8" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
            {asOf && <button className="link" onClick={() => setAsOf("")}>today</button>}
          </label>
        </div>
        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
          {!turns.length && (
            <div className="max-w-[560px] mx-auto text-center pt-8">
              <div className="w-12 h-12 rounded-2xl bg-lav text-brand flex items-center justify-center mx-auto mb-3"><MessageSquareText size={22} /></div>
              <h2 className="text-[18px] font-semibold">What would you like to know?</h2>
              <p className="text-muted text-[13.5px] mt-1">Echo answers only from documents you are allowed to read, cites every claim, and says so when it lacks evidence.</p>
              <div className="grid sm:grid-cols-2 gap-2 mt-5">
                {STARTERS.map((s) => <button key={s} className="card px-3 py-2.5 text-left text-[13px] hover:border-brand" onClick={() => ask(s)}>{s}</button>)}
              </div>
            </div>
          )}
          {parent && <button className="text-[12px] text-muted flex items-center gap-1 hover:text-brand" onClick={() => open(parent)}><GitBranch size={13} />Forked from an earlier conversation · open it</button>}
          {turns.map((t, i) => t.role === "user" ? (
            <div key={i} className="group flex justify-end items-center gap-2">
              {t.id && !busy && <button className="opacity-0 group-hover:opacity-100 focus:opacity-100 text-[12px] text-muted hover:text-brand flex items-center gap-1" onClick={() => fork(i, true)} title="Rewind: a copy of this conversation up to here, with this question back in the box to change"><Undo2 size={13} />Edit and ask again</button>}
              <div className="max-w-[80%] rounded-2xl rounded-br-md bg-brand text-white px-4 py-2.5 text-[14px]">{t.content}</div></div>
          ) : (
            <div key={i} className="max-w-[92%]">
              {!!t.meta?.faq?.length && (
                <div className="rounded-[4px] border border-[#BFDBFE] bg-lav px-3 py-2 mb-2 text-[13px]">
                  <div className="flex items-center gap-1.5 text-[11.5px] font-semibold uppercase tracking-wide text-[#1D4ED8] mb-1"><HelpCircle size={13} />From the FAQ</div>
                  {t.meta.faq.map((f: any) => <div key={f.id}><div className="font-medium">{f.question}</div><div className="whitespace-pre-line">{f.answer}</div></div>)}
                </div>
              )}
              <div className={cx("rounded-2xl rounded-bl-md border px-4 py-3 text-[14px] leading-relaxed whitespace-pre-line",
                t.meta?.enough_evidence === false ? "bg-warnbg border-[#FDE68A]" : "bg-white border-line")}>
                <Cited text={t.content} onCite={(n) => setActive({ cites: t.meta?.citations || [], n })} />
              </div>
              <div className="flex flex-wrap items-center gap-1.5 mt-1.5 text-[11.5px] text-faint">
                {t.meta?.enough_evidence === false ? <Chip tone="amber">Not enough evidence</Chip> : <Chip tone="green">{t.meta?.citations?.length ?? 0} sources</Chip>}
                {t.meta?.engine && <Chip>{t.meta.engine === "llm" ? "Gemma answer" : t.meta.engine === "extractive" ? "Extractive answer" : "No answer"}</Chip>}
                {t.meta?.as_of && <Chip tone="violet">as of {fmtDate(t.meta.as_of)}</Chip>}
                {t.meta?.rewritten && t.meta.rewritten !== t.meta.question && <span title="Follow-up rewritten as a standalone question">↳ {t.meta.rewritten}</span>}
                {!!t.meta?.citations?.length && <button className="link" onClick={() => setActive({ cites: t.meta.citations, n: null })}>Show sources</button>}
                {t.id && !busy && <button className="link flex items-center gap-0.5" onClick={() => fork(i, false)} title="Continue in a copy of this conversation from this answer"><GitBranch size={12} />Fork from here</button>}
                {staff && t.meta?.enough_evidence !== false && <button className="link flex items-center gap-0.5" onClick={() => setFaqDraft({
                  question: turns[i - 1]?.content ?? "", answer: t.content.replace(/\s*\[\d+\]/g, ""),
                  sources: [...new Set((t.meta?.citations || []).map((c: Citation) => c.document_id))] })}><BookmarkPlus size={12} />Save as FAQ</button>}
              </div>
              <AskExtras extras={t.meta?.extras} />
              {i === turns.length - 1 && !!t.meta?.followups?.length && (
                <div className="flex flex-wrap gap-2 mt-2">
                  {t.meta.followups.map((f: string) => <button key={f} className="btn btn-sm" onClick={() => ask(f)}>{f}</button>)}
                </div>
              )}
            </div>
          ))}
          {busy && <div className="text-[13px] text-faint">Searching keyword, vector and graph indexes…</div>}
          {error && <Notice tone="red">{error}</Notice>}
          <div ref={bottom} />
        </div>
        <form className="border-t border-line p-3 flex gap-2" onSubmit={(e) => { e.preventDefault(); ask(q); }}>
          <input className="inp flex-1 h-11" placeholder="Ask about a decision, a problem, a lesson…" value={q} onChange={(e) => setQ(e.target.value)} maxLength={1000} aria-label="Question" />
          <button className="btn btn-primary h-11 px-4" disabled={busy || !q.trim()} aria-label="Send"><Send size={16} /></button>
        </form>
      </section>

      {faqDraft && <FaqEditor faq={faqDraft} onClose={() => setFaqDraft(null)} onSaved={() => setFaqDraft(null)} />}
      <aside className="hidden lg:flex flex-col card overflow-hidden">
        <div className="card-h"><span className="card-t">Sources</span><span className="flex items-center gap-1 text-[12px] text-muted"><ShieldCheck size={14} className="text-good" />checked against your access</span></div>
        <div className="flex-1 overflow-y-auto">
          {!active?.cites.length && <Empty icon={<FileText size={18} />}>Cited passages appear here. Click a number in an answer to jump to it.</Empty>}
          {active?.cites.map((c) => (
            <div key={c.n} className={cx("px-4 py-3 border-b border-line", active.n === c.n && "bg-lav/60")} ref={(el) => { if (el && active.n === c.n) el.scrollIntoView({ block: "nearest" }); }}>
              <div className="flex items-center gap-2 mb-1">
                <span className="cite">{c.n}</span>
                <button className="text-[13px] font-medium truncate flex-1 text-left hover:text-brand" onClick={() => go(`/library?doc=${c.document_id}`)}>{c.title}</button>
              </div>
              <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] text-faint mb-1.5">
                <span>{c.startup ?? "Hub"}</span>·<span>{fmtDate(c.date)}</span>{c.section && <>·<span className="truncate max-w-[140px]">{c.section}</span></>}<VisChip v={c.visibility} />
              </div>
              <div className="text-[12.5px] text-slate-700 whitespace-pre-line line-clamp-[10]">{c.text}</div>
              {typeof c.signals?.keyword === "number" && (
                <div className="flex gap-2 mt-1.5 text-[11px] mono text-faint">
                  <span>kw {Number(c.signals.keyword).toFixed(2)}</span><span>vec {Number(c.signals.vector).toFixed(2)}</span><span>graph {Number(c.signals.graph).toFixed(2)}</span>
                </div>
              )}
            </div>
          ))}
        </div>
      </aside>
    </div>
  );
}
