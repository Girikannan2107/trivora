import { useMemo, useState } from "react";
import { api } from "../api";
import type { PageProps } from "../App";
import { Card, Chip, cx, ErrorBox, fmtDate, Loading, PageHead, Rows, StatusChip, TYPE_COLOR, TYPE_LABEL, TypeChip, useAsync } from "../ui";

const REL_COLOR: Record<string, string> = { SUPERSEDES: "#d97706", INVALIDATES_CONSTRAINT: "#15803d", SOLVES: "#1f3a5f", RELATED_TO: "#a3a39c" };

export function Graph({ nav }: PageProps) {
  const { data, error, loading } = useAsync(() => api.get("/api/graph"), []);
  const [sel, setSel] = useState<string | null>(null);
  const [phrase, setPhrase] = useState<string | null>(null);
  const [showPending, setShowPending] = useState(true);

  const layout = useMemo(() => {
    if (!data) return null;
    const nodes = [...data.nodes].sort((a: any, b: any) => a.memory_date.localeCompare(b.memory_date));
    const lanes: string[] = Array.from(new Set(nodes.map((n: any) => n.project_name as string)));
    lanes.sort((a, b) => (a.startsWith("Hub") ? -1 : 0) - (b.startsWith("Hub") ? -1 : 0) || a.localeCompare(b));
    const t0 = new Date(nodes[0]?.memory_date ?? Date.now()).getTime();
    const t1 = new Date(nodes[nodes.length - 1]?.memory_date ?? Date.now()).getTime();
    const W = 1100, laneH = 62, L = 190, R = 40;
    const pos: Record<string, { x: number; y: number }> = {};
    const used: Record<string, number> = {};
    for (const n of nodes) {
      const lane = lanes.indexOf(n.project_name);
      let x = L + ((new Date(n.memory_date).getTime() - t0) / Math.max(1, t1 - t0)) * (W - L - R);
      const key = `${lane}:${Math.round(x / 18)}`;
      used[key] = (used[key] ?? 0) + 1;
      x += (used[key] - 1) * 18;
      pos[n.id] = { x, y: 30 + lane * laneH + laneH / 2 };
    }
    const months: { x: number; label: string }[] = [];
    const d = new Date(t0); d.setDate(1);
    while (d.getTime() <= t1) {
      months.push({ x: L + ((d.getTime() - t0) / Math.max(1, t1 - t0)) * (W - L - R), label: d.toLocaleDateString("en-GB", { month: "short", year: "2-digit" }) });
      d.setMonth(d.getMonth() + 3);
    }
    return { nodes, lanes, pos, W, H: 30 + lanes.length * laneH + 30, laneH, L, months };
  }, [data]);

  if (error) return <ErrorBox error={error} />;
  if (loading || !data || !layout) return <Loading />;
  const byId: Record<string, any> = Object.fromEntries(data.nodes.map((n: any) => [n.id, n]));
  const node = sel ? byId[sel] : null;
  const phraseMems = new Set<string>(phrase ? data.hipporag.phrases.find((p: any) => p.key === phrase)?.memory_ids ?? [] : []);
  const topPhrases = [...data.hipporag.phrases].sort((a: any, b: any) => b.memory_ids.length - a.memory_ids.length).slice(0, 24);
  const st = data.hipporag.stats;
  const edgesOf = (id: string) => data.edges.filter((e: any) => e.source_memory_id === id || e.target_memory_id === id);

  return (
    <div>
      <PageHead title="Memory Graph" sub={`${data.nodes.length} memories · ${data.edges.length} confirmed edges · ${data.pending.length} pending · HippoRAG: ${st.phrase_nodes} phrase nodes, ${st.mention_edges} mention, ${st.synonym_edges} synonym edges`}
        right={<label className="flex items-center gap-2 text-[13px]"><input type="checkbox" className="accent-navy" checked={showPending} onChange={(e) => setShowPending(e.target.checked)} />Show proposals awaiting review</label>} />
      <div className="grid grid-cols-1 2xl:grid-cols-[1fr_360px] gap-3 items-start">
        <Card title="Evolution timeline" sub="one lane per space · arrows point from the newer memory to the one it changes" right={
          <div className="flex flex-wrap gap-3 text-[11.5px]">{Object.entries(TYPE_LABEL).map(([t, l]) => <span key={t} className="flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full" style={{ background: TYPE_COLOR[t] }} />{l}</span>)}</div>}>
          <div className="overflow-x-auto">
            <svg viewBox={`0 0 ${layout.W} ${layout.H}`} className="w-full min-w-[900px]">
              <defs>{Object.entries(REL_COLOR).map(([r, c]) => <marker key={r} id={`a-${r}`} viewBox="0 0 10 10" refX="16" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill={c} /></marker>)}</defs>
              {layout.lanes.map((lane, i) => (
                <g key={lane}>
                  <rect x={0} y={30 + i * layout.laneH} width={layout.W} height={layout.laneH} fill={i % 2 ? "#fafaf8" : "#ffffff"} />
                  <text x={12} y={30 + i * layout.laneH + layout.laneH / 2 + 4} fontSize="12" fill="#3c3c38" className="cursor-pointer" onClick={() => nav(`learn/space/${encodeURIComponent(lane)}`)}>{lane.length > 24 ? lane.slice(0, 23) + "…" : lane}</text>
                </g>
              ))}
              {layout.months.map((m) => <g key={m.x}><line x1={m.x} x2={m.x} y1={24} y2={layout.H - 24} stroke="#ececE7" strokeDasharray="2 4" /><text x={m.x} y={18} fontSize="10" textAnchor="middle" fill="#a3a39c" fontFamily="JetBrains Mono">{m.label}</text></g>)}
              {[...data.edges.map((e: any) => ({ ...e, pending: false })), ...(showPending ? data.pending.map((p: any) => ({ ...p, pending: true })) : [])].map((e: any) => {
                const a = layout.pos[e.source_memory_id], b = layout.pos[e.target_memory_id];
                if (!a || !b) return null;
                const mx = (a.x + b.x) / 2, my = Math.min(a.y, b.y) - 26 - Math.abs(a.y - b.y) * 0.1;
                const hl = sel && (e.source_memory_id === sel || e.target_memory_id === sel);
                return <path key={e.id} d={`M${a.x},${a.y} Q${mx},${my} ${b.x},${b.y}`} fill="none" stroke={REL_COLOR[e.relation_type]} strokeWidth={hl ? 3 : 1.8} strokeDasharray={e.pending ? "5 4" : undefined} opacity={sel && !hl ? 0.25 : 0.9} markerEnd={`url(#a-${e.relation_type})`} />;
              })}
              {layout.nodes.map((n: any) => {
                const p = layout.pos[n.id];
                const dim = (phrase && !phraseMems.has(n.id)) || (sel && sel !== n.id && !edgesOf(sel).some((e: any) => e.source_memory_id === n.id || e.target_memory_id === n.id));
                return (
                  <g key={n.id} className="cursor-pointer" onClick={() => setSel(n.id === sel ? null : n.id)} opacity={dim ? 0.25 : 1}>
                    <circle cx={p.x} cy={p.y} r={sel === n.id ? 10 : 8} fill={n.status === "ACTIVE" ? TYPE_COLOR[n.memory_type] : "#fff"} stroke={TYPE_COLOR[n.memory_type]} strokeWidth={n.status === "ACTIVE" ? 0 : 3} />
                    {n.status === "REVOKED_CANDIDATE" && <circle cx={p.x} cy={p.y} r={13} fill="none" stroke="#15803d" strokeDasharray="2 2" />}
                    {!n.verified && <circle cx={p.x + 7} cy={p.y - 7} r={3} fill="#f59e0b" />}
                    <title>{`${TYPE_LABEL[n.memory_type]} · ${n.status}\n${n.summary}`}</title>
                  </g>
                );
              })}
            </svg>
          </div>
          <div className="px-4 py-2 border-t border-line flex flex-wrap gap-4 text-[11.5px] text-muted">
            {Object.entries(REL_COLOR).slice(0, 3).map(([r, c]) => <span key={r} className="flex items-center gap-1.5"><span className="w-5 h-[2px]" style={{ background: c }} />{r}</span>)}
            <span>- - - awaiting review</span><span>○ hollow = superseded / revoked</span><span><span className="text-accent">●</span> unverified</span>
          </div>
        </Card>
        <div className="space-y-3">
          <Card title={node ? "Memory" : "Select a memory"}>
            {node ? (
              <div className="p-4 space-y-3">
                <div className="flex flex-wrap gap-1.5"><TypeChip type={node.memory_type} /><StatusChip status={node.status} />{!node.verified && <Chip tone="amber">Unverified</Chip>}</div>
                <div className="font-semibold">{node.summary}</div>
                <div className="text-[13px] text-muted">{node.rationale_or_constraint}</div>
                <Rows rows={[["Space", node.project_name], ["Pod", node.team_name], ["Dated", fmtDate(node.memory_date)], ["Confidence", node.confidence_score.toFixed(2)], ["Phrases", node.phrases.join(", ") || "—"]]} />
                {edgesOf(node.id).map((e: any) => {
                  const o = byId[e.source_memory_id === node.id ? e.target_memory_id : e.source_memory_id];
                  return <div key={e.id} className="text-[12.5px] border-l-2 pl-2" style={{ borderColor: REL_COLOR[e.relation_type] }}><span className="mono">{e.source_memory_id === node.id ? `${e.relation_type} →` : `← ${e.relation_type}`}</span> {o?.summary}<div className="text-faint">{e.reasoning}</div></div>;
                })}
                <button className="btn w-full" onClick={() => nav(`learn/article/${node.document_id}`)}>Open source article</button>
              </div>
            ) : <div className="p-4 text-[13px] text-faint">Click a dot. Lines show confirmed evolution; dashed lines are engine proposals still waiting for a person.</div>}
          </Card>
          <Card title="Phrase nodes" sub="HippoRAG · click to highlight">
            <div className="p-3 flex flex-wrap gap-1.5">
              {topPhrases.map((p: any) => (
                <button key={p.key} onClick={() => setPhrase(phrase === p.key ? null : p.key)}
                  className={cx("mono text-[11.5px] px-2 py-1 rounded-[3px] border", phrase === p.key ? "bg-violet text-white border-violet" : "bg-[#f6f3fd] text-violet border-[#e3d9f7]")}>
                  {p.label} <span className="opacity-70">{p.memory_ids.length}</span>
                </button>
              ))}
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}
