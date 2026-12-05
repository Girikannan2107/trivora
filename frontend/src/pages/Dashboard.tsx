import { useState } from "react";
import { api } from "../api";
import type { PageProps } from "../App";
import { Card, Chip, ErrorBox, fmtDate, HBars, Kpis, LANG, LineChart, Loading, PageHead, Radar, Seg, TYPE_COLOR, TYPE_LABEL, useAsync } from "../ui";

export function Dashboard({ nav }: PageProps) {
  const [days, setDays] = useState(0);
  const [space, setSpace] = useState("");
  const [kind, setKind] = useState<"line" | "bar">("line");
  const [profile, setProfile] = useState<"type" | "space">("type");
  const { data, error, loading } = useAsync(() => api.get(`/api/dashboard?days=${days}&space=${encodeURIComponent(space)}`), [days, space]);
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  const k = data.kpis;
  const rangeLabel = days ? `Last ${days === 365 ? "12 months" : `${days} days`}` : "All time";
  const trendLabels = data.trend.map((b: any) => b.label);
  const types = ["DECISION", "REJECTED_DECISION", "PROBLEM_SOLUTION", "CONSTRAINT_CHANGE"];
  const radarAxes = profile === "type" ? types.map((t) => TYPE_LABEL[t]) : data.by_space.slice(0, 8).map((s: any) => s.space.replace(/-\d{4}$/, ""));
  const radarVals = profile === "type" ? data.by_type.map((t: any) => t.count) : data.by_space.slice(0, 8).map((s: any) => s.REJECTED_DECISION ?? 0);
  const radarCmp = profile === "type" ? undefined : data.by_space.slice(0, 8).map((s: any) => s.total);

  return (
    <div>
      <PageHead title="Dashboard" sub={`${rangeLabel} · ${space || "all spaces"} · engine extractions, reviewer decisions`}
        right={<>
          <Seg value={days} onChange={setDays} options={[{ value: 90, label: "Last 90 days" }, { value: 365, label: "12 months" }, { value: 0, label: "All" }]} />
          <select className="inp w-56" value={space} onChange={(e) => setSpace(e.target.value)}>
            <option value="">All spaces</option>{data.spaces.map((s: string) => <option key={s}>{s}</option>)}
          </select>
          <button className="btn" onClick={() => { setDays(0); setSpace(""); }}>Clear filters</button>
          <button className="btn" onClick={() => api.download("/api/dashboard/export", "trivora-memories.csv")}>Export CSV</button>
        </>} />
      <Kpis items={[
        { label: "Documents", value: k.documents, sub: "ingested in range" },
        { label: "Memories", value: k.memories, sub: `mean confidence ${k.mean_confidence}` },
        { label: "Worth revisiting", value: k.revisit, tone: k.revisit ? "good" : undefined, sub: "blocker lifted" },
        { label: "Superseded", value: k.superseded, tone: k.superseded ? "amber" : undefined, sub: "replaced decisions" },
        { label: "Awaiting review", value: k.open_cases, tone: k.open_cases ? "crit" : undefined, sub: k.engine_precision == null ? "no decisions yet" : `engine precision ${(k.engine_precision * 100).toFixed(0)}%` },
      ]} />
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3 mb-3">
        <Card title="Memories by type" sub={rangeLabel}>
          <HBars labelWidth={120} data={data.by_type.map((t: any) => ({ label: TYPE_LABEL[t.type], value: t.count, color: TYPE_COLOR[t.type] }))} />
        </Card>
        <Card title="Most-mentioned phrases" sub="HippoRAG phrase nodes">
          <HBars labelWidth={140} color="#6d28d9" data={data.top_phrases.slice(0, 8).map((p: any) => ({ label: p.phrase, value: p.count }))} />
        </Card>
        <Card title="Recent documents" right={<button className="link text-[13px]" onClick={() => nav("ingest")}>Ingest</button>}>
          <div className="max-h-[260px] overflow-auto">
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 bg-white"><tr><th className="th">Space</th><th className="th">Dated</th><th className="th">Lang</th><th className="th">Stage</th></tr></thead>
              <tbody>{data.recent_documents.map((d: any) => (
                <tr key={d.id} className="hover:bg-[#fafaf8] cursor-pointer" onClick={() => nav(`learn/article/${d.id}`)}>
                  <td className="td mono truncate max-w-[140px]" title={d.title}>{d.project_name}</td>
                  <td className="td whitespace-nowrap">{fmtDate(d.doc_date)}</td>
                  <td className="td">{LANG[d.original_language]?.slice(0, 7) ?? d.original_language}</td>
                  <td className="td"><Chip tone={d.stage === "Review" ? "blue" : "green"}>{d.stage === "Review" ? "Awaiting" : "Done"}</Chip></td>
                </tr>))}</tbody>
            </table>
          </div>
        </Card>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_440px] gap-3 mb-3">
        <Card title="Memory trend — rejections & constraint changes" right={<Seg value={kind} onChange={setKind} options={[{ value: "line", label: "↗ Line" }, { value: "bar", label: "▆ Bar" }]} />}>
          <div className="mono text-[11.5px] text-faint px-4 pt-2 flex flex-wrap gap-4">
            <span>{trendLabels[0]} → {trendLabels[trendLabels.length - 1]}</span>
            <span className="ml-auto"><span style={{ color: "#1f3a5f" }}>— memories</span> · <span style={{ color: "#d92d20" }}>— rejected</span> · <span style={{ color: "#6d28d9" }}>— constraint changes</span> · <span className="text-faint">- - documents</span></span>
          </div>
          <div className="px-2 pb-2">
            <LineChart kind={kind} labels={trendLabels} series={[
              { name: "memories", color: "#1f3a5f", values: data.trend.map((b: any) => b.memories) },
              { name: "rejected", color: "#d92d20", values: data.trend.map((b: any) => b.rejected) },
              { name: "constraints", color: "#6d28d9", values: data.trend.map((b: any) => b.constraint_changes) },
              { name: "documents", color: "#b8b8b0", values: data.trend.map((b: any) => b.documents), dashed: true },
            ]} />
          </div>
        </Card>
        <Card title="Knowledge profile" right={<Seg value={profile} onChange={setProfile} options={[{ value: "type", label: "By type" }, { value: "space", label: "Rejections by space" }]} />}>
          <div className="mono text-[11.5px] text-faint px-4 pt-2">{profile === "type" ? `${k.memories} memories by type` : "red: rejected · navy: all memories"}</div>
          <div className="p-2">{radarAxes.length >= 3 ? <Radar axes={radarAxes} values={radarVals} compare={radarCmp} /> : <div className="text-faint text-center py-10 text-[13px]">Needs at least three spaces.</div>}</div>
        </Card>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-3">
        <Card title="Memories by space">
          <div className="px-4 py-3 space-y-2">
            {data.by_space.map((s: any) => (
              <div key={s.space} className="flex items-center gap-2 text-[12.5px]">
                <button className="w-44 text-right truncate link" onClick={() => nav(`learn/space/${encodeURIComponent(s.space)}`)}>{s.space}</button>
                <div className="flex-1 h-3 flex bg-[#f3f3f0]">
                  {types.map((t) => s[t] ? <div key={t} title={`${TYPE_LABEL[t]}: ${s[t]}`} style={{ width: `${(s[t] / Math.max(...data.by_space.map((x: any) => x.total))) * 100}%`, background: TYPE_COLOR[t] }} /> : null)}
                </div>
                <span className="mono w-6 text-right">{s.total}</span>
              </div>
            ))}
          </div>
        </Card>
        <Card title="Languages of source documents">
          <HBars labelWidth={140} color="#15803d" data={data.languages.map((l: any) => ({ label: LANG[l.language] ?? l.language, value: l.count }))} />
        </Card>
      </div>
    </div>
  );
}
