import { Archive, BookOpen, FileText, GitMerge, Inbox, Lightbulb, MessageSquareText, Radar, TriangleAlert } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { Bars, Card, Chip, Empty, ErrorBox, fmtDate, KindChip, Loading, PageHead, Stat, StatusChip, useAsync, VisChip } from "../ui";

export function Dashboard() {
  const { go, user } = useNav();
  const { data, error, loading } = useAsync(() => api.get("/api/dashboard"), []);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const c = data.counts;
  const first = user.full_name.split(" ")[user.full_name.startsWith("Dr.") ? 1 : 0];
  return (
    <>
      <PageHead title={`Good to see you, ${first}`}
        sub={user.role === "founder" ? `${user.startups.join(", ")} · what the hub knows that can help you` : "The incubation hub's memory at a glance"}
        right={<><button className="btn" onClick={() => go("/library?upload=1")}><FileText size={16} />Add a document</button>
          <button className="btn btn-primary" onClick={() => go("/ask")}><MessageSquareText size={16} />Ask Echo</button></>} />

      {data.review && data.review.total > 0 && (
        <button onClick={() => go("/review")} className="w-full mb-4 rounded-[4px] border border-[#BFDBFE] bg-lav px-4 py-3 flex items-center gap-3 text-left hover:border-brand">
          <Inbox size={18} className="text-brand" />
          <span className="flex-1 text-[13.5px] text-[#1D4ED8]"><b>{data.review.total}</b> proposals wait for your review —
            {" "}{data.review.supersede} supersede · {data.review.contradiction} contradiction · {data.review.cemetery} cemetery · {data.review.lesson} lesson · {data.review.verify} to verify</span>
          <span className="text-brand text-[13px] font-medium">Open inbox →</span>
        </button>
      )}

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mb-4">
        <Stat label="Documents you can read" value={c.documents} sub={c.failed ? `${c.failed} failed to process` : "all processed"} icon={<BookOpen size={18} />} />
        <Stat label="Decisions remembered" value={c.decisions} sub={`${c.superseded} superseded · ${c.contested} contested`} icon={<GitMerge size={18} />} />
        <Stat label="Forgotten knowledge found for you" value={c.discoveries} sub={`${data.discovery_feedback.useful} rated useful`} tone="good" icon={<Radar size={18} />} />
        <Stat label="Cemetery records · lessons" value={`${c.cemetery} · ${c.lessons}`} sub="stopped ideas you can learn from" tone="warn" icon={<Archive size={18} />} />
      </div>

      <div className="grid lg:grid-cols-[1.4fr_1fr] gap-4">
        <Card title="Recent decisions and changes" sub="from the documents you can read" right={<button className="link text-[13px]" onClick={() => go("/timeline")}>Timeline →</button>}>
          <ul>
            {data.recent_memory.map((m: any) => (
              <li key={m.id} className="px-5 py-3 border-b border-line last:border-0">
                <div className="flex items-center gap-2 mb-1"><KindChip kind={m.kind} /><StatusChip status={m.status} />
                  <span className="text-[12px] text-faint">{m.startup ?? "Hub"} · {fmtDate(m.valid_from)}</span></div>
                <div className="text-[13.5px]">{m.statement}</div>
                {m.why && <div className="text-[12.5px] text-muted mt-0.5">Why: {m.why}</div>}
              </li>
            ))}
            {!data.recent_memory.length && <Empty>No decisions recorded yet.</Empty>}
          </ul>
        </Card>
        <div className="space-y-4">
          <Card title="Knowledge by startup">
            <Bars data={data.by_startup.filter((s: any) => s.documents > 0).map((s: any) => ({ label: s.startup, value: s.documents }))} />
          </Card>
          <Card title="Recently added" right={<button className="link text-[13px]" onClick={() => go("/library")}>Library →</button>}>
            <ul>
              {data.recent_documents.map((d: any) => (
                <li key={d.id} className="px-5 py-2.5 border-b border-line last:border-0 flex items-center gap-2">
                  <FileText size={15} className="text-faint shrink-0" />
                  <button className="flex-1 min-w-0 text-left text-[13px] truncate hover:text-brand" onClick={() => go(`/library?doc=${d.id}`)}>{d.title}</button>
                  <VisChip v={d.visibility} />
                </li>
              ))}
            </ul>
          </Card>
        </div>
      </div>

      <div className="grid md:grid-cols-3 gap-3 mt-4">
        {[
          { icon: <Radar size={18} />, title: "Has anyone seen this before?", text: "Describe a problem and Echo checks every startup's history for the same mechanism.", path: "/discover" },
          { icon: <TriangleAlert size={18} />, title: "Before you start an idea", text: "See if the hub tried it, why it stopped, and what has changed since.", path: "/cemetery" },
          { icon: <Lightbulb size={18} />, title: "Share a lesson", text: "Lessons are published to the hub after the programme manager approves them.", path: "/cemetery?tab=lessons" },
        ].map((t) => (
          <button key={t.title} className="card p-4 text-left hover:border-brand transition-colors" onClick={() => go(t.path)}>
            <div className="w-9 h-9 rounded-[4px] bg-lav text-brand flex items-center justify-center mb-2">{t.icon}</div>
            <div className="font-medium text-[14px]">{t.title}</div>
            <div className="text-[12.5px] text-muted mt-0.5">{t.text}</div>
          </button>
        ))}
      </div>
      <p className="text-[12px] text-faint mt-4"><Chip>SAMPLE</Chip> Every startup, person and number in the demo data is fictional.</p>
    </>
  );
}
