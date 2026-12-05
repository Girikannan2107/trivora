import { useEffect, useState } from "react";
import { Check, HelpCircle, Inbox, Keyboard, Undo2, X } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { Card, Chip, cx, Empty, ErrorBox, fmtDate, KindChip, Loading, Notice, PageHead, Rows, Seg, StageChip, StatusChip, useAsync, VisChip } from "../ui";

const KIND_LABEL: Record<string, string> = {
  supersede: "Newer decision replaces older", contradiction: "Records disagree", cemetery: "Cemetery record",
  lesson: "Lesson for the hub", verify: "Verify extraction",
};

export function Review() {
  const { refreshCounts } = useNav();
  const [state, setState] = useState("open");
  const [kind, setKind] = useState("");
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/review?state=${state}&kind=${kind}`), [state, kind]);
  const [sel, setSel] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState("");
  const items: any[] = data ?? [];
  const cur = items.find((p) => p.id === sel) ?? items[0];

  useEffect(() => { setNote(""); setMsg(""); }, [cur?.id]);

  const decide = async (decision: string) => {
    if (!cur) return;
    try {
      await api.post(`/api/review/${cur.id}/decide`, { decision, note });
      const idx = items.findIndex((p) => p.id === cur.id);
      const next = items[idx + 1] ?? items[idx - 1];
      setSel(next?.id ?? null); reload(); refreshCounts();
    } catch (e: any) { setMsg(e.message); }
  };
  const undo = async () => { if (cur) { await api.post(`/api/review/${cur.id}/undo`).catch((e) => setMsg(e.message)); reload(); refreshCounts(); } };

  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT") return;
      const i = items.findIndex((p) => p.id === cur?.id);
      if (e.key === "j" && items[i + 1]) setSel(items[i + 1].id);
      if (e.key === "k" && items[i - 1]) setSel(items[i - 1].id);
      if (state === "open" && e.key === "c") decide("confirm");
      if (state === "open" && e.key === "r") decide("reject");
      if (e.key === "u" && state !== "open") undo();
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  });

  return (
    <>
      <PageHead title="Review Inbox" icon={<Inbox size={20} />} sub="Nothing the engine proposes changes the hub's memory until you confirm it. Every decision is audited and can be undone."
        right={<><Seg value={state} onChange={(v) => { setState(v); setSel(null); }} options={[{ value: "open", label: "Open" }, { value: "confirmed", label: "Confirmed" }, { value: "rejected", label: "Rejected" }]} />
          <select className="inp" value={kind} onChange={(e) => { setKind(e.target.value); setSel(null); }} aria-label="Kind"><option value="">Every kind</option>{Object.entries(KIND_LABEL).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></>} />
      {error && <ErrorBox error={error} />}
      <div className="grid lg:grid-cols-[340px_1fr] gap-4 items-start">
        <Card bodyClass="max-h-[calc(100vh-200px)] overflow-y-auto">
          {loading && !data ? <Loading /> : items.map((p) => (
            <button key={p.id} onClick={() => setSel(p.id)} className={cx("w-full text-left px-4 py-3 border-b border-line", cur?.id === p.id ? "bg-lav" : "hover:bg-slate-50")}>
              <div className="flex items-center gap-2"><span className="mono text-[12px] text-faint">{p.ref}</span><Chip tone={p.kind === "contradiction" ? "red" : p.kind === "cemetery" ? "dark" : p.kind === "lesson" ? "violet" : "brand"}>{KIND_LABEL[p.kind]}</Chip></div>
              <div className="text-[13px] mt-1 line-clamp-2">{p.reasoning}</div>
              <div className="text-[11.5px] text-faint mt-0.5">{fmtDate(p.created_at)} · {p.engine}</div>
            </button>
          ))}
          {data && !items.length && <Empty icon={<Inbox size={18} />}>Inbox zero.</Empty>}
        </Card>
        {cur && (
          <Card title={<span className="flex items-center gap-2"><span className="mono text-faint">{cur.ref}</span>{KIND_LABEL[cur.kind]}</span>} right={<StageChip stage={cur.state} />}>
            <div className="p-5 space-y-4">
              <Notice>{cur.reasoning}</Notice>
              {(cur.kind === "supersede" || cur.kind === "contradiction") && (
                <div className="grid md:grid-cols-2 gap-3">
                  {[["Older record", cur.target], [cur.kind === "supersede" ? "Newer decision" : "Newer record", cur.source]].map(([label, m]: any) => m && (
                    <div key={label} className="rounded-[4px] border border-line p-4">
                      <div className="text-[11.5px] uppercase tracking-wide text-faint mb-1">{label}</div>
                      <div className="flex items-center gap-2 mb-1"><KindChip kind={m.kind} /><StatusChip status={m.status} /></div>
                      <div className="text-[14px]">{m.statement}</div>
                      {m.why && <div className="text-[12.5px] text-muted mt-1">Why: {m.why}</div>}
                      <div className="text-[12px] text-faint mt-2">{m.document.title} · {fmtDate(m.valid_from)} <VisChip v={m.document.visibility} /></div>
                    </div>
                  ))}
                </div>
              )}
              {cur.kind === "verify" && cur.source && <div className="rounded-[4px] border border-line p-4"><KindChip kind={cur.source.kind} /><div className="mt-1">{cur.source.statement}</div><div className="text-[12px] text-faint mt-1">{cur.source.document.title}</div></div>}
              {cur.kind === "cemetery" && cur.record && (
                <Rows w={150} rows={[["Idea", cur.record.idea], ["Startup", cur.record.startup ?? "Hub"], ["Status", `${cur.record.status} · ${fmtDate(cur.record.stopped)}`],
                  ["Why it stopped", cur.record.why_stopped], ["Reason category", cur.record.reason], ["Lessons", cur.record.lessons], ["Viable now if", cur.record.viable_now],
                  ["Visibility", <VisChip key="v" v={cur.record.visibility} />]]} />
              )}
              {cur.kind === "lesson" && cur.lesson && <Rows rows={[["Lesson", cur.lesson.text], ["Context", cur.lesson.context || "—"], ["Proposed by", cur.lesson.owner], ["Will be visible to", <VisChip key="v" v={cur.lesson.visibility} />]]} />}
              {!!cur.history?.length && (
                <div className="text-[12.5px] text-muted">{cur.history.map((h: any) => <div key={h.id} className={cx(!h.standing && "line-through")}>{h.decided_by} · {h.decision} · {fmtDate(h.decided_at, true)}{h.note && ` — ${h.note}`}</div>)}</div>
              )}
              {msg && <Notice tone="red">{msg}</Notice>}
              {cur.state === "open" || cur.state === "need_info" ? (
                <div className="space-y-2">
                  <input className="inp w-full" placeholder="Note (required for 'needs info')" value={note} onChange={(e) => setNote(e.target.value)} />
                  <div className="flex flex-wrap gap-2">
                    <button className="btn btn-good" onClick={() => decide("confirm")}><Check size={15} />Confirm <kbd className="text-[11px] opacity-70">C</kbd></button>
                    <button className="btn btn-danger" onClick={() => decide("reject")}><X size={15} />Reject <kbd className="text-[11px] opacity-70">R</kbd></button>
                    <button className="btn" onClick={() => decide("need_info")}><HelpCircle size={15} />Needs info</button>
                  </div>
                </div>
              ) : <button className="btn" onClick={undo}><Undo2 size={15} />Undo decision <kbd className="text-[11px] opacity-70">U</kbd></button>}
              <div className="text-[12px] text-faint flex items-center gap-1.5"><Keyboard size={14} />J / K move · C confirm · R reject · U undo</div>
            </div>
          </Card>
        )}
      </div>
    </>
  );
}
