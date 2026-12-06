import { useState } from "react";
import { CheckCircle2, Radar, ThumbsDown, ThumbsUp, User as UserIcon, XCircle } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { Card, Chip, cx, Empty, ErrorBox, fmtDate, Loading, Notice, PageHead, Seg, useAsync } from "../ui";

const CAT: Record<string, [string, "green" | "brand" | "amber" | "violet"]> = {
  past_solution: ["Solved before", "green"], recurring_problem: ["Seen before", "brand"],
  cemetery_warning: ["Tried before", "amber"], unused_lesson: ["Lesson applies", "violet"],
};

export function Discover() {
  const [verdict, setVerdict] = useState<"applicable" | "not_applicable">("applicable");
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/discoveries?verdict=${verdict}`), [verdict]);
  return (
    <>
      <PageHead title="Forgotten Knowledge" icon={<Radar size={20} />}
        sub="When a problem or idea arrives, Echo searches every startup's history for the same mechanism — not just the same words." />
      <Checker />
      <Card className="mt-4" title="Found for you" sub="Earlier records that share the mechanism, from documents you can read"
        right={<Seg value={verdict} onChange={setVerdict} options={[{ value: "applicable", label: "Applicable" }, { value: "not_applicable", label: "Rejected look-alikes" }]} />}>
        {error && <div className="p-4"><ErrorBox error={error} /></div>}
        {loading && !data ? <Loading /> : (
          <div className="p-4 space-y-3">
            {data?.map((d: any) => <DiscoveryCard key={d.id} d={d} onFeedback={reload} />)}
            {!data?.length && <Empty icon={<Radar size={18} />}>{verdict === "applicable" ? "Nothing yet. Upload an issue or idea in the Library, or describe one above." : "No rejected candidates."}</Empty>}
          </div>
        )}
      </Card>
    </>
  );
}

function Checker() {
  const [kind, setKind] = useState<"issue" | "idea">("issue");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<any[] | null>(null);
  const [error, setError] = useState("");
  const run = async () => {
    setBusy(true); setError("");
    try { setOut(await api.post("/api/discover/check", { kind, text })); } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <Card title="Has anyone in the hub seen this before?" sub="Nothing you type here is stored."
      right={<Seg value={kind} onChange={(v) => { setKind(v); setOut(null); }} options={[{ value: "issue", label: "A problem" }, { value: "idea", label: "An idea" }]} />}>
      <div className="p-5">
        <textarea className="txt w-full h-24" value={text} onChange={(e) => setText(e.target.value)}
          placeholder={kind === "issue" ? "e.g. Our sensor gateways go silent before dawn and the readings arrive in a burst after sunrise…" : "e.g. Refrigerated e-rickshaws to carry produce from farms to the market…"} />
        <div className="flex justify-between items-center mt-2">
          <span className="text-[12px] text-faint">Matches need a shared symptom and a shared technology or setting.</span>
          <button className="btn btn-primary" onClick={run} disabled={busy || text.trim().length < 20}>{busy ? "Checking…" : "Check the hub's memory"}</button>
        </div>
        {error && <Notice tone="red" className="mt-3">{error}</Notice>}
        {out && (
          <div className="mt-4 space-y-2">
            {out.filter((v) => v.applicable).map((v, i) => (
              <div key={i} className="rounded-[4px] border border-[#BBF7D0] bg-goodbg/40 p-3">
                <div className="flex items-center gap-2"><CheckCircle2 size={16} className="text-good" /><Chip tone={CAT[v.category]?.[1] ?? "brand"}>{CAT[v.category]?.[0]}</Chip>
                  <b className="text-[13.5px]">{v.match_title}</b><span className="text-[12px] text-muted">{v.match_startup ?? "Hub"} · {fmtDate(v.match_date)}</span></div>
                <div className="text-[13px] mt-1">{v.why}</div>
                {v.what_done && <div className="text-[12.5px] text-muted mt-1"><b>What they did:</b> {v.what_done}</div>}
                {v.differs && <div className="text-[12.5px] text-muted mt-0.5"><b>{v.category === "cemetery_warning" ? "Since then" : "Differences"}:</b> {v.differs}</div>}
                {v.contact && <div className="text-[12.5px] mt-0.5"><UserIcon size={13} className="inline text-faint" /> {v.contact}</div>}
              </div>
            ))}
            {out.filter((v) => !v.applicable).length > 0 && (
              <details className="text-[12.5px] text-muted"><summary className="cursor-pointer">{out.filter((v) => !v.applicable).length} look-alikes rejected</summary>
                {out.filter((v) => !v.applicable).map((v, i) => <div key={i} className="mt-1"><XCircle size={13} className="inline text-faint" /> <b>{v.match_title}</b> — {v.why}</div>)}
              </details>
            )}
            {!out.length && <div className="text-[13px] text-muted">The hub has no record of this yet. If you solve it, add your fix so the next team finds it.</div>}
          </div>
        )}
      </div>
    </Card>
  );
}

function DiscoveryCard({ d, onFeedback }: { d: any; onFeedback: () => void }) {
  const { go } = useNav();
  const [cat, tone] = CAT[d.category] ?? [d.category, "brand"];
  const ok = d.verdict === "applicable";
  return (
    <section className={cx("card p-5", !ok && "opacity-90")}>
      <div className="flex flex-wrap items-center gap-2 mb-2">
        <Chip tone={ok ? tone : "grey"}>{ok ? cat : "Not applicable"}</Chip>
        <span className="text-[12px] text-faint">for “{d.item.statement.slice(0, 90)}{d.item.statement.length > 90 ? "…" : ""}”</span>
        <span className="ml-auto text-[12px] text-faint">confidence {Math.round(d.confidence * 100)}% · {d.engine}</span>
      </div>
      <h3 className="text-[16px] font-semibold">{d.match.title}</h3>
      <div className="text-[12.5px] text-muted mb-2">{d.match.startup ?? "Hub"} · {fmtDate(d.match.date)}</div>
      <div className="grid md:grid-cols-2 gap-x-6 gap-y-2 text-[13.5px]">
        <Field label="Why it matches">{d.why}</Field>
        <Field label={d.category === "cemetery_warning" ? "What changed since" : "What is different"}>{d.differs || "—"}</Field>
        {d.what_done && <Field label={d.category === "cemetery_warning" ? "What they tried" : "What they did"}>{d.what_done}</Field>}
        {d.outcome && <Field label={d.category === "cemetery_warning" ? "Why it stopped" : "Outcome"}>{d.outcome}</Field>}
        {d.contact && <Field label="Who to talk to">{d.contact}</Field>}
      </div>
      {!!d.evidence.length && (
        <details className="mt-3">
          <summary className="text-[12.5px] text-brand cursor-pointer">Evidence ({d.evidence.length} passages)</summary>
          {d.evidence.map((e: any) => (
            <div key={e.chunk_id} className="mt-2 rounded-[4px] bg-slate-50 border border-line p-3 text-[12.5px] whitespace-pre-line">
              <div className="text-faint mb-1">{e.section}</div>{e.text}
              <button className="link block mt-1" onClick={() => go(`/library?doc=${e.document_id}`)}>Open document</button>
            </div>
          ))}
        </details>
      )}
      {ok && (
        <div className="flex items-center gap-2 mt-3 pt-3 border-t border-line">
          <span className="text-[12.5px] text-muted">Was this useful?</span>
          <button className={cx("btn btn-sm", d.feedback === "useful" && "bg-goodbg border-good text-good")} onClick={() => api.post(`/api/discoveries/${d.id}/feedback`, { value: "useful" }).then(onFeedback)}><ThumbsUp size={14} />Useful</button>
          <button className={cx("btn btn-sm", d.feedback === "not_useful" && "bg-critbg border-crit text-crit")} onClick={() => api.post(`/api/discoveries/${d.id}/feedback`, { value: "not_useful" }).then(onFeedback)}><ThumbsDown size={14} />Not useful</button>
        </div>
      )}
    </section>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <div><div className="text-[11.5px] uppercase tracking-wide text-faint">{label}</div><div className="mt-0.5">{children}</div></div>;
}
