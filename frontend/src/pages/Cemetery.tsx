import { useState } from "react";
import { Archive, Lightbulb, Sparkles, ThumbsDown, ThumbsUp } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { Card, Chip, Drawer, Empty, ErrorBox, fmtDate, Loading, Notice, PageHead, Rows, StageChip, Tabs, useAsync, VisChip } from "../ui";

const REASON: Record<string, "red" | "amber" | "violet" | "brand" | "grey"> = {
  technical: "red", funding: "amber", market: "violet", team: "brand", regulation: "brand", timing: "brand", other: "grey", unknown: "grey",
};

export function Cemetery() {
  const { query, go } = useNav();
  const tab = query.get("tab") || "records";
  return (
    <>
      <PageHead title="Knowledge Cemetery" icon={<Archive size={20} />}
        sub="Ideas, features and pilots the hub stopped — what was tried, why it stopped, what worked, and what might make it viable now." />
      <Tabs value={tab} onChange={(v) => go(`/cemetery?tab=${v}`)} options={[{ value: "records", label: "Stopped ideas" }, { value: "lessons", label: "Hub lessons" }]} />
      {tab === "lessons" ? <Lessons /> : <Records />}
    </>
  );
}

function Records() {
  const [q, setQ] = useState("");
  const [reason, setReason] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const { data, error, loading } = useAsync(() => api.get(`/api/cemetery?q=${encodeURIComponent(q)}&reason=${reason}`), [q, reason]);
  return (
    <>
      <div className="flex flex-wrap gap-2 mb-4">
        <input className="inp w-[280px]" placeholder="Search ideas, lessons, assets…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
        <select className="inp" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason">
          <option value="">Every reason</option>{Object.keys(REASON).map((r) => <option key={r} value={r}>{r}</option>)}
        </select>
      </div>
      {error && <ErrorBox error={error} />}
      {loading && !data ? <Loading /> : (
        <Card title="Stopped ideas" sub="Click a row for what was tried, what worked and the sources" right={<span className="text-[12px] text-faint">{data?.length ?? 0} records</span>}>
          {data?.length ? (
            <div className="overflow-x-auto"><table className="w-full text-[13px]">
              <thead><tr><th className="th">Idea</th><th className="th">Startup</th><th className="th">Stopped</th><th className="th">Reason</th><th className="th">Status</th><th className="th">Why it stopped</th><th className="th">Viable now if</th></tr></thead>
              <tbody>{data.map((r: any) => (
                <tr key={r.id} className="cursor-pointer hover:bg-lav/50" onClick={() => setOpen(r.id)}>
                  <td className="td"><button className="font-medium text-left hover:text-brand" onClick={(e) => { e.stopPropagation(); setOpen(r.id); }}>{r.idea}</button><div className="mono text-[11.5px] text-faint">{r.ref}</div></td>
                  <td className="td whitespace-nowrap">{r.startup ?? "Hub"}<div className="text-[12px] text-faint">{r.cohort}</div></td>
                  <td className="td whitespace-nowrap">{fmtDate(r.stopped)}</td>
                  <td className="td"><Chip tone={REASON[r.reason]}>{r.reason === "unknown" ? "reason unknown" : r.reason}</Chip></td>
                  <td className="td"><Chip tone="dark">{r.status}</Chip></td>
                  <td className="td max-w-[320px]"><div className="line-clamp-2">{r.why_stopped === "unknown" ? <i className="text-muted">The documents do not say.</i> : r.why_stopped}</div></td>
                  <td className="td max-w-[260px]">{r.viable_now === "unknown" ? <span className="text-faint">unknown</span> : <div className="line-clamp-2 text-[#1D4ED8]"><Sparkles size={13} className="inline" /> {r.viable_now}</div>}</td>
                </tr>))}</tbody>
            </table></div>
          ) : <Empty icon={<Archive size={18} />}>No records match.</Empty>}
        </Card>
      )}
      {open && <RecordDrawer id={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function RecordDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { go } = useNav();
  const { data, error, loading } = useAsync(() => api.get(`/api/cemetery/${id}`), [id]);
  const u = (v: string) => (v && v !== "unknown" ? v : <i className="text-faint">unknown — not stated in the documents</i>);
  return (
    <Drawer open onClose={onClose} title={data ? `${data.ref} · ${data.idea}` : "Record"} width={700}>
      {error && <ErrorBox error={error} />}
      {loading && !data ? <Loading /> : data && (
        <div className="space-y-5">
          <div className="flex flex-wrap gap-2"><Chip tone={REASON[data.reason]}>{data.reason}</Chip><Chip tone="dark">{data.status}</Chip><StageChip stage={data.state} /><VisChip v={data.visibility} /></div>
          {!!data.changed_since?.length && (
            <Notice tone="green"><b>What changed since it stopped:</b>
              {data.changed_since.map((c: any) => (
                <div key={c.memory_id} className="mt-1">{c.statement} <button className="link" onClick={() => go(`/library?doc=${c.document_id}`)}>({c.title}, {fmtDate(c.date)})</button></div>
              ))}
            </Notice>
          )}
          <Rows w={150} rows={[
            ["Startup", `${data.startup ?? "Hub"} · ${data.cohort}`], ["Started", u(data.started ?? "unknown")], ["Stopped", fmtDate(data.stopped)],
            ["Goal", u(data.goal)], ["What was tried", u(data.tried)], ["Why it stopped", u(data.why_stopped)], ["What worked", u(data.worked)],
            ["What failed", u(data.failed)], ["Lessons", u(data.lessons)], ["Reusable assets", u(data.assets)], ["Viable now if", u(data.viable_now)],
            ["Who to talk to", u(data.contact)], ["Related concepts", data.concept_labels.join(", ")],
          ]} />
          <div>
            <div className="lbl mb-1">Sources</div>
            {data.sources.map((s: any) => <button key={s.chunk_id} className="link block text-[13px]" onClick={() => go(`/library?doc=${s.document_id}`)}>Open source document</button>)}
          </div>
        </div>
      )}
    </Drawer>
  );
}

function Lessons() {
  const { user } = useNav();
  const { data, error, loading, reload } = useAsync(() => api.get("/api/lessons"), []);
  const [text, setText] = useState("");
  const [context, setContext] = useState("");
  const [msg, setMsg] = useState<{ tone: "green" | "red"; text: string } | null>(null);
  const submit = async () => {
    try {
      await api.post("/api/lessons", { text, context });
      setText(""); setContext(""); setMsg({ tone: "green", text: "Thanks — the programme manager will review it before it is published to the hub." }); reload();
    } catch (e: any) { setMsg({ tone: "red", text: e.message }); }
  };
  return (
    <div className="grid lg:grid-cols-[1fr_360px] gap-4">
      <Card title="Hub lessons" sub="Lessons from stopped work, reviewed before they are published" className="self-start">
        {error && <div className="p-4"><ErrorBox error={error} /></div>}
        {loading && !data ? <Loading /> : data?.map((l: any) => (
          <div key={l.id} className="px-5 py-4 border-b border-line last:border-0">
            <div className="flex items-center gap-2 mb-1"><Lightbulb size={16} className="text-violet" /><StageChip stage={l.status === "owner_approved" ? "proposed" : l.status} />
              <span className="text-[12px] text-faint">{l.startup ?? "Hub"} · {l.context}</span></div>
            <p className="text-[14px]">{l.text}</p>
            {l.status === "published" && (
              <div className="flex items-center gap-2 mt-2 text-[12.5px] text-muted">
                <button className="btn btn-sm" onClick={() => api.post(`/api/lessons/${l.id}/feedback`, { helped: true }).then(reload)}><ThumbsUp size={13} />Helped {l.helped}</button>
                <button className="btn btn-sm" onClick={() => api.post(`/api/lessons/${l.id}/feedback`, { helped: false }).then(reload)}><ThumbsDown size={13} />{l.not_helped}</button>
              </div>
            )}
          </div>
        ))}
        {data && !data.length && <Empty>No published lessons yet.</Empty>}
      </Card>
      <Card title="Share a lesson with the hub" sub={user.role === "founder" ? "Reviewed by the programme manager first" : undefined}>
        <div className="p-4 space-y-2">
          <textarea className="txt w-full h-28" placeholder="What should the next team do differently?" value={text} onChange={(e) => setText(e.target.value)} />
          <input className="inp w-full" placeholder="Context (e.g. fundraising, hardware pilots)" value={context} onChange={(e) => setContext(e.target.value)} />
          {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
          <button className="btn btn-primary w-full" disabled={text.trim().length < 20} onClick={submit}>Propose lesson</button>
        </div>
      </Card>
    </div>
  );
}
