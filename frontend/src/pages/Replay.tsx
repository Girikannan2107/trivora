import { useState, useEffect } from "react";
import { CalendarClock, Clapperboard } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { Card, Chip, cx, Empty, ErrorBox, fmtDate, Loading, Notice, PageHead, useAsync } from "../ui";

const TYPE_TONE: Record<string, "red" | "brand" | "green" | "amber" | "violet" | "grey"> = {
  problem: "red", decision: "brand", rollout: "green", "dependency/blocker": "amber", "change/reversal": "violet", "current state": "grey",
};

export function Replay() {
  const { query, go } = useNav();
  const [topic, setTopic] = useState(query.get("topic") || "PayKirana credit lines");
  const qTopic = query.get("topic");
  useEffect(() => { if (qTopic) setTopic(qTopic); }, [qTopic]);
  const [input, setInput] = useState(topic);
  const [asOf, setAsOf] = useState("");
  const { data, error, loading } = useAsync(() => api.get(`/api/replay?topic=${encodeURIComponent(topic)}${asOf ? `&as_of=${asOf}` : ""}`), [topic, asOf]);
  return (
    <>
      <PageHead title="Project Replay" icon={<Clapperboard size={20} />}
        sub="One click: every decision, rollout, blocker and reversal for a project, in order — and what was true on any date." />
      <form className="flex flex-wrap items-center gap-2 mb-4" onSubmit={(e) => { e.preventDefault(); setTopic(input); }}>
        <input className="inp w-[340px]" value={input} onChange={(e) => setInput(e.target.value)} aria-label="Topic" placeholder="A project, topic or startup" />
        <button className="btn btn-primary">Replay</button>
        <label className="flex items-center gap-2 text-[13px] text-muted ml-auto"><CalendarClock size={16} />State on
          <input type="date" className="inp" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
          {asOf && <button type="button" className="link" onClick={() => setAsOf("")}>clear</button>}</label>
      </form>
      {error && <ErrorBox error={error} />}
      {loading && !data ? <Loading /> : data && (
        <div className="grid xl:grid-cols-[1fr_380px] gap-4">
          <Card title={data.summary}>
            <ol className="p-5 border-l-2 border-line ml-6 space-y-3">
              {data.data.events.map((e: any) => {
                const after = asOf && e.date > asOf;
                return (
                  <li key={e.claim_id} className={cx("relative pl-4", after && "opacity-40")}>
                    <span className="absolute -left-[27px] top-1.5 w-3 h-3 rounded-full bg-brand border-2 border-white" />
                    <div className="flex flex-wrap items-center gap-2 text-[12px] text-faint"><b className="text-ink">{fmtDate(e.date)}</b><Chip tone={TYPE_TONE[e.type]}>{e.type}</Chip>
                      <button className="mono hover:text-brand" onClick={() => go(`/library?doc=${e.evidence[0]?.document_id}`)}>{e.doc}</button>
                      {e.actor !== "not found in knowledge base" && <span>· {e.actor}</span>}{after && <span>· after the snapshot date</span>}</div>
                    <div className={cx("text-[14px] mt-0.5", e.struck && "line-through decoration-warn/70 text-muted")}>{e.event}</div>
                    {e.struck && e.superseded_by && <div className="text-[12px] text-warn">Replaced by: {e.superseded_by}</div>}
                  </li>
                );
              })}
            </ol>
            {!data.data.events.length && <Empty>Nothing about this topic in the documents you can read.</Empty>}
          </Card>
          <Card title={asOf ? `State on ${fmtDate(asOf)}` : "Current state"}>
            <div className="p-4 space-y-2 text-[13.5px]">
              {asOf ? (data.data.snapshot?.state.length ? data.data.snapshot.state.map((s: any, i: number) => (
                <div key={i} className="rounded-[4px] border border-line p-2.5"><div className="text-[11.5px] text-faint">{fmtDate(s.date)} · {s.kind} · {s.doc}</div>{s.claim}</div>
              )) : <Notice>Nothing was recorded yet on that date.</Notice>)
                : data.data.current_state.map((e: any) => (
                  <div key={e.claim_id} className="rounded-[4px] border border-line p-2.5"><div className="text-[11.5px] text-faint">{fmtDate(e.date)} · {e.doc}</div>{e.event}</div>
                ))}
            </div>
          </Card>
        </div>
      )}
    </>
  );
}
