import { api } from "../api";
import type { PageProps } from "../App";
import { ago, Card, Chip, cx, Empty, ErrorBox, fmtDate, fmtTime, Kpis, LANG, Loading, PageHead, StateChip, useAsync } from "../ui";

const SEV: Record<string, { icon: string; color: string; bg: string }> = {
  high: { icon: "▲", color: "#d92d20", bg: "bg-[#fdf1ef]" },
  medium: { icon: "◆", color: "#d97706", bg: "bg-[#fffaf0]" },
  low: { icon: "●", color: "#1f3a5f", bg: "bg-[#f5f7fa]" },
  info: { icon: "✕", color: "#73736d", bg: "bg-white" },
  opportunity: { icon: "◆", color: "#15803d", bg: "bg-[#f0f9f3]" },
};

export function Home({ user, nav }: PageProps) {
  const { data, error, loading, reload } = useAsync(() => api.get("/api/home"), []);
  const now = new Date();
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const k = data.kpis;
  const learner = user.role === "learner";
  return (
    <div>
      <PageHead title="Home" sub={`${now.toLocaleDateString("en-GB", { weekday: "short", day: "2-digit", month: "short", year: "numeric" })} · ${fmtTime(now.toISOString())}`}
        right={<><span className="text-[13px] text-muted">Updated {now.toLocaleTimeString("en-GB")}</span><button className="btn" onClick={reload}>Refresh</button></>} />
      <Kpis items={[
        { label: "Documents ingested", value: k.documents, sub: `${k.documents_today} today` },
        { label: "Institutional memories", value: k.memories, sub: `${k.verified_pct}% verified by a person` },
        { label: "Worth revisiting", value: k.revisit, tone: k.revisit ? "good" : undefined, sub: "rejections whose blocker was lifted" },
        learner
          ? { label: "Superseded decisions", value: k.superseded, tone: k.superseded ? "amber" : undefined, sub: "replaced by a newer decision" }
          : { label: "Awaiting your review", value: k.open_cases, tone: k.open_cases ? "crit" : undefined, sub: `+${k.need_info} needs info · oldest ${ago(k.oldest_case)}` },
      ]} />

      <div className="grid grid-cols-1 xl:grid-cols-[1fr_360px] gap-3 mb-3">
        {learner ? (
          <Card title="Your courses" sub="continue where you left off" right={<button className="link text-[13px]" onClick={() => nav("learn/courses")}>All courses</button>}>
            {data.courses.length ? data.courses.map((c: any) => (
              <div key={c.id} className="flex items-center gap-4 px-4 py-3 border-b border-line">
                <div className="flex-1 min-w-0">
                  <div className="font-medium truncate">{c.title}</div>
                  <div className="text-[12.5px] text-muted truncate">{c.description}</div>
                </div>
                <div className="w-40"><div className="h-1.5 bg-[#eee]"><div className="h-full bg-navy" style={{ width: `${c.percent}%` }} /></div><div className="mono text-[11px] text-muted mt-1">{c.completed}/{c.lesson_count} lessons</div></div>
                <button className="btn" onClick={() => nav(`learn/course/${c.id}`)}>{c.completed ? "Continue" : "Start"}</button>
              </div>
            )) : <Empty>No courses yet.</Empty>}
            <div className="px-4 py-3 text-[13px] text-muted">Planning something new? <button className="link" onClick={() => nav("radar")}>Run it through the Déjà Vu Radar</button> first.</div>
          </Card>
        ) : (
          <Card title="Requires your attention" sub="engine proposals first, then failures and opportunities">
            <div className="p-3 space-y-2">
              {data.attention.map((a: any, i: number) => {
                const s = SEV[a.severity] ?? SEV.low;
                return (
                  <div key={i} className={cx("flex items-start gap-3 px-3 py-2.5 border border-line/60", s.bg)}>
                    <span className="mt-0.5 text-[12px]" style={{ color: s.color }}>{s.icon}</span>
                    <div className="flex-1 text-[13.5px]">
                      {a.ref && <b className="mono mr-1">{a.ref}</b>}
                      {a.ref && <span className="mr-1">·</span>}
                      <b>{a.text.split(". ")[0]}.</b> {a.text.split(". ").slice(1).join(". ")}
                      {a.state === "need_info" && <span className="ml-2"><StateChip state="need_info" /></span>}
                    </div>
                    {a.kind === "case" && <button className="btn" onClick={() => nav(`review/${a.id}`)}>Review case</button>}
                    {a.kind === "more" && <button className="btn" onClick={() => nav("review")}>Open review</button>}
                    {a.kind === "failed" && <button className="btn" onClick={() => nav("ingest")}>Open in Ingest</button>}
                    {a.kind === "revisit" && <button className="btn" onClick={() => nav("graph")}>See in graph</button>}
                  </div>
                );
              })}
              {!data.attention.length && <Empty>Nothing needs you now. The review queue is clear.</Empty>}
            </div>
          </Card>
        )}
        <Card title={learner ? "Before you build" : "Open cases by trigger"} right={!learner && <button className="link text-[13px]" onClick={() => nav("review")}>Queue</button>}>
          {learner ? (
            <div className="p-4 text-[13.5px] space-y-3">
              <p>Earlier cohorts have already tried — and rejected — many ideas. Describe what you plan and TRIVORA shows what happened last time, and what has changed since.</p>
              <button className="btn btn-primary w-full" onClick={() => nav("radar")}>Open Déjà Vu Radar</button>
              <button className="btn w-full" onClick={() => nav("ask")}>Ask the hub's memory</button>
            </div>
          ) : (
            <div className="px-4 py-2">
              {data.by_trigger.map((t: any) => (
                <button key={t.trigger} className="w-full flex items-center justify-between py-2 text-[15px] hover:text-navy" onClick={() => nav(`review/filter/${t.trigger}`)}>
                  <span>{t.label}</span><b>{t.count}</b>
                </button>
              ))}
            </div>
          )}
        </Card>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[1fr_360px] gap-3">
        <Card title="Recent documents" right={<button className="link text-[13px]" onClick={() => nav(learner ? "learn" : "ingest")}>{learner ? "All spaces" : "All documents"}</button>}>
          <div className="overflow-x-auto">
            <table className="w-full text-[13.5px]">
              <thead><tr><th className="th">Document</th><th className="th">Space</th><th className="th">Dated</th><th className="th">Language</th><th className="th">Memories</th><th className="th">Stage</th></tr></thead>
              <tbody>
                {data.recent_documents.map((d: any) => (
                  <tr key={d.id} className="hover:bg-[#fafaf8] cursor-pointer" onClick={() => nav(`learn/article/${d.id}`)}>
                    <td className="td max-w-[380px]"><span className="link truncate block">{d.title}</span></td>
                    <td className="td whitespace-nowrap">{d.project_name}</td>
                    <td className="td mono whitespace-nowrap">{fmtDate(d.doc_date)}</td>
                    <td className="td whitespace-nowrap">{LANG[d.original_language] ?? d.original_language}</td>
                    <td className="td mono">{d.memories}</td>
                    <td className="td"><Chip tone={d.stage === "Review" ? "blue" : d.stage === "Failed" ? "red" : "green"}>{d.stage === "Review" ? "In review" : d.stage}</Chip></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title="Recent activity" sub="yours">
          <div className="px-4 py-2">
            {data.activity.map((a: any, i: number) => (
              <div key={i} className="flex gap-4 py-2 border-b border-line/60 last:border-0">
                <span className="mono text-[11.5px] text-faint w-11 pt-0.5">{fmtTime(a.at)}</span>
                <div className="text-[13.5px]"><div>{a.action}{a.object ? `: ${a.object}` : ""}</div>{a.new_value && <div className="text-[12px] text-faint line-clamp-1">{a.new_value}</div>}</div>
              </div>
            ))}
            {!data.activity.length && <Empty>No activity yet.</Empty>}
          </div>
        </Card>
      </div>
    </div>
  );
}
