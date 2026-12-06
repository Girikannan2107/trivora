import { type ReactNode, useEffect, useMemo, useRef, useState } from "react";
import { BookMarked, Crosshair, GitBranch, History, Maximize2, MessageSquareText, Minus, Network, Plus, Search, X } from "lucide-react";
import { api } from "../api";
import { BarChart, RadarChart, CHART, type Series } from "../charts";
import { useNav } from "../App";
import { Card, Chip, cx, ErrorBox, fmtDate, KIND, KindChip, Loading, PageHead, StatusChip, useAsync } from "../ui";

/* Memory Map: every decision, problem, fix and lesson the user can see, laid out as a graph around its startup,
   with the people, systems and policies named in it. Search runs Echo's own retrieval and lights up the matching
   memories and their neighbours. Layout and drawing run in the browser with no library: a small force simulation
   (clusters) or date lanes (timeline). */

type N = { id: string; type: "startup" | "memory" | "entity"; kind?: string; label: string; startup?: string | null;
  status?: string; date?: string; degree: number; has_why?: boolean; document?: string; document_id?: string };
type E = { source: string; target: string; relation: string; reasoning?: string };
type Match = { id: string; score: number; why: string; label: string; type: string; kind?: string };
type Graph = { nodes: N[]; edges: E[]; matches: Match[]; counts: Record<string, number>; total: { nodes: number; edges: number }; ms: number };
type P = { x: number; y: number };

// colours follow the chips used everywhere else (ui.tsx KIND)
const KIND_COLOR: Record<string, string> = {
  decision: "#1E3A5F", issue: "#B91C1C", solution: "#15803D", lesson: "#6D4BD8", stop: "#3F3F46",
  change: "#CD881A", fact: "#9CA3AF", idea: "#2563EB",
};
const ENTITY_COLOR: Record<string, string> = { person: "#0E7490", system: "#B45309", policy: "#7C3AED", project: "#0F766E", topic: "#64748B" };
const REL: Record<string, { label: string; color: string; dash?: string }> = {
  in: { label: "belongs to", color: "#E5E7EB" },
  named_in: { label: "named in", color: "#CBD5E1", dash: "2 3" },
  supersedes: { label: "replaces", color: "#CD881A" },
  contradicts: { label: "contradicts", color: "#B91C1C", dash: "6 3" },
  solves: { label: "solves", color: "#15803D" },
  lesson_from: { label: "lesson from", color: "#6D4BD8" },
  similar_to: { label: "same mechanism", color: "#2563EB", dash: "4 3" },
  caused_by: { label: "caused by", color: "#B91C1C" },
  depends_on: { label: "depends on", color: "#0E7490" },
  owned_by: { label: "owned by", color: "#64748B" },
  conflicts_with: { label: "conflicts with", color: "#B91C1C", dash: "6 3" },
};
const MEMORY_KINDS = ["decision", "issue", "solution", "lesson", "stop", "change", "fact"];
const W = 1200, H = 760;

const color = (n: N) => n.type === "startup" ? "#18181B" : n.type === "entity" ? ENTITY_COLOR[n.kind || ""] || "#64748B" : KIND_COLOR[n.kind || ""] || "#9CA3AF";
const radius = (n: N) => n.type === "startup" ? 20 : n.type === "entity" ? 7 + Math.min(n.degree, 8) * 0.6 : 6 + Math.min(n.degree, 6) * 0.8;

function hash(s: string) { let h = 2166136261; for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619); return (h >>> 0) / 4294967296; }

/** Startups on a ring, their memories around them, entities pulled towards what names them. */
function clusterLayout(nodes: N[], edges: E[]): Record<string, P> {
  const starts = nodes.filter((n) => n.type === "startup").sort((a, b) => a.label.localeCompare(b.label));
  const anchor: Record<string, P> = {};
  const R = Math.min(W, H) * 0.36;
  starts.forEach((s, i) => {
    const a = (2 * Math.PI * i) / Math.max(1, starts.length) - Math.PI / 2;
    anchor[s.id] = starts.length === 1 ? { x: W / 2, y: H / 2 } : { x: W / 2 + Math.cos(a) * R * 1.25, y: H / 2 + Math.sin(a) * R };
  });
  const home = (n: N): P => anchor[`startup:${n.startup || "hub"}`] || { x: W / 2, y: H / 2 };
  const pos: Record<string, P> = {};
  for (const n of nodes) {
    const h = home(n), j = hash(n.id) * 2 * Math.PI, r = n.type === "entity" ? 40 : 30 + 60 * hash(n.id + "r");
    pos[n.id] = n.type === "startup" ? { ...anchor[n.id] } : n.type === "entity" ? { x: W / 2 + Math.cos(j) * 80, y: H / 2 + Math.sin(j) * 80 } : { x: h.x + Math.cos(j) * r, y: h.y + Math.sin(j) * r };
  }
  const ids = nodes.map((n) => n.id), byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const links = edges.filter((e) => pos[e.source] && pos[e.target]);
  const iters = nodes.length > 400 ? 120 : 220;
  for (let it = 0; it < iters; it++) {
    const alpha = 1 - it / iters, disp: Record<string, P> = {};
    for (const id of ids) disp[id] = { x: 0, y: 0 };
    for (let i = 0; i < ids.length; i++) {  // repulsion and collision
      const a = pos[ids[i]];
      for (let k = i + 1; k < ids.length; k++) {
        const b = pos[ids[k]];
        let dx = a.x - b.x, dy = a.y - b.y, d2 = dx * dx + dy * dy;
        if (d2 > 160 * 160) continue;
        if (d2 < 0.01) { dx = hash(ids[i] + ids[k]) - 0.5; dy = 0.5 - hash(ids[k] + ids[i]); d2 = 0.01; }
        const d = Math.sqrt(d2), min = radius(byId[ids[i]]) + radius(byId[ids[k]]) + 10;
        const f = (900 / d2) + (d < min ? (min - d) * 0.5 : 0);
        disp[ids[i]].x += (dx / d) * f; disp[ids[i]].y += (dy / d) * f;
        disp[ids[k]].x -= (dx / d) * f; disp[ids[k]].y -= (dy / d) * f;
      }
    }
    for (const e of links) {  // springs
      const a = pos[e.source], b = pos[e.target], len = e.relation === "in" ? 70 : 110;
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.sqrt(dx * dx + dy * dy) || 1, f = (d - len) * (e.relation === "in" ? 0.06 : 0.025);
      disp[e.source].x += (dx / d) * f; disp[e.source].y += (dy / d) * f;
      disp[e.target].x -= (dx / d) * f; disp[e.target].y -= (dy / d) * f;
    }
    for (const id of ids) {
      const n = byId[id];
      if (n.type === "startup") continue;  // anchors stay where the ring put them
      if (n.type === "memory") { const h = home(n); disp[id].x += (h.x - pos[id].x) * 0.02; disp[id].y += (h.y - pos[id].y) * 0.02; }
      const s = Math.min(8, Math.hypot(disp[id].x, disp[id].y)) * alpha, l = Math.hypot(disp[id].x, disp[id].y) || 1;
      pos[id].x = Math.max(20, Math.min(W - 20, pos[id].x + (disp[id].x / l) * s * 2));
      pos[id].y = Math.max(20, Math.min(H - 20, pos[id].y + (disp[id].y / l) * s * 2));
    }
  }
  return pos;
}

/** One lane per startup, time from left to right; records without a date sit in the last column. */
function timelineLayout(nodes: N[]): { pos: Record<string, P>; lanes: { label: string; y: number }[]; ticks: { label: string; x: number }[] } {
  const mems = nodes.filter((n) => n.type === "memory");
  const laneNames = [...new Set(mems.map((n) => n.startup || "Hub-wide"))].sort();
  const dated = mems.filter((n) => n.date).map((n) => Date.parse(n.date!)).filter((x) => !isNaN(x));
  const lo = Math.min(...dated), hi = Math.max(...dated), left = 150, right = W - 90;
  const xOf = (d?: string) => { const t = d ? Date.parse(d) : NaN; return isNaN(t) ? W - 45 : left + ((t - lo) / Math.max(1, hi - lo)) * (right - left); };
  const laneH = (H - 60) / Math.max(1, laneNames.length);
  const pos: Record<string, P> = {}, used: Record<string, number> = {};
  for (const n of [...mems].sort((a, b) => (a.date || "9").localeCompare(b.date || "9"))) {
    const lane = laneNames.indexOf(n.startup || "Hub-wide"), x = xOf(n.date), key = `${lane}:${Math.round(x / 16)}`;
    const k = (used[key] = (used[key] || 0) + 1) - 1;
    pos[n.id] = { x, y: 40 + lane * laneH + laneH / 2 + ((k % 2 ? 1 : -1) * Math.ceil(k / 2) * 15) };
  }
  for (const n of nodes) if (n.type === "startup") { const lane = laneNames.indexOf(n.label); if (lane >= 0) pos[n.id] = { x: 60, y: 40 + lane * laneH + laneH / 2 }; }
  const ticks: { label: string; x: number }[] = [];
  if (dated.length) {
    const d = new Date(lo); d.setDate(1);
    const step = (hi - lo) / (1000 * 3600 * 24 * 30) > 14 ? 3 : 1;
    while (d.getTime() <= hi) { ticks.push({ label: d.toLocaleDateString(undefined, { month: "short", year: "2-digit" }), x: xOf(d.toISOString().slice(0, 10)) }); d.setMonth(d.getMonth() + step); }
  }
  return { pos, lanes: laneNames.map((l, i) => ({ label: l, y: 40 + i * laneH + laneH / 2 })), ticks };
}

export function MemoryMap() {
  const { go, query } = useNav();
  const [startup, setStartup] = useState(query.get("startup") || "");
  const [kinds, setKinds] = useState<string[]>([]);
  const [since, setSince] = useState(""), [until, setUntil] = useState("");
  const [showEntities, setShowEntities] = useState(true);
  const [layout, setLayout] = useState<"clusters" | "timeline">("clusters");
  const [input, setInput] = useState(query.get("q") || ""), [q, setQ] = useState(query.get("q") || "");
  const [sel, setSel] = useState<string | null>(query.get("node"));
  const [hover, setHover] = useState<string | null>(null);
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const [dragged, setDragged] = useState<Record<string, P>>({});
  const startups = useAsync(() => api.get<any[]>("/api/startups"), []);
  const params = `startup=${encodeURIComponent(startup)}&kinds=${kinds.join(",")}&since=${since}&until=${until}&entities=${showEntities}`;
  const g = useAsync(() => api.get<Graph>(`/api/memory/map?${params}&q=${encodeURIComponent(q)}`), [params, q]);
  const detail = useAsync(() => (sel ? api.get<any>(`/api/memory/map/node?id=${encodeURIComponent(sel)}`) : Promise.resolve(null)), [sel]);
  const svg = useRef<SVGSVGElement>(null);
  const pan = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);
  const drag = useRef<string | null>(null);

  const data = g.data;
  // layout depends on the nodes and edges, not on the search: searching never moves the map
  const shapeKey = data ? data.nodes.map((n) => n.id).sort().join() + "|" + data.edges.length + layout : "";
  const placed = useMemo(() => {
    if (!data) return null;
    if (layout === "timeline") return timelineLayout(data.nodes);
    return { pos: clusterLayout(data.nodes, data.edges), lanes: [], ticks: [] };
  }, [shapeKey]);  // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { setDragged({}); setView({ x: 0, y: 0, k: 1 }); }, [shapeKey]);

  // nodes glide to their new place when the layout or the filters change; new nodes grow out of their startup
  const [anim, setAnim] = useState<Record<string, P>>({});
  const animRef = useRef<Record<string, P>>({});
  useEffect(() => {
    if (!placed || !data) return;
    const to = placed.pos, from = animRef.current, byId = Object.fromEntries(data.nodes.map((n) => [n.id, n]));
    const origin = (id: string): P => from[id] || to[`startup:${byId[id]?.startup || "hub"}`] || to[id];
    const start = performance.now(), ms = Object.keys(from).length ? 650 : 500;
    let raf = 0;
    const step = (t: number) => {
      const k = Math.min(1, (t - start) / ms), e = 1 - (1 - k) ** 3, cur: Record<string, P> = {};
      for (const id in to) { const a = origin(id), b = to[id]; cur[id] = { x: a.x + (b.x - a.x) * e, y: a.y + (b.y - a.y) * e }; }
      animRef.current = cur; setAnim(cur);
      if (k < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [placed]);  // eslint-disable-line react-hooks/exhaustive-deps
  const pos = (id: string): P | undefined => dragged[id] || anim[id] || placed?.pos[id];
  const target = (id: string): P | undefined => dragged[id] || placed?.pos[id];

  // the camera eases to where it is sent (fit, centre on a node, frame the search results)
  const viewRef = useRef(view); viewRef.current = view;
  const glideRaf = useRef(0);
  const glide = (to: { x: number; y: number; k: number }) => {
    const a = viewRef.current, start = performance.now();
    cancelAnimationFrame(glideRaf.current);
    const step = (t: number) => {
      const k = Math.min(1, (t - start) / 520), e = 1 - (1 - k) ** 3;
      setView({ x: a.x + (to.x - a.x) * e, y: a.y + (to.y - a.y) * e, k: a.k + (to.k - a.k) * e });
      if (k < 1) glideRaf.current = requestAnimationFrame(step);
    };
    glideRaf.current = requestAnimationFrame(step);
  };
  const frame = (ids: string[]) => {
    const ps = ids.map(target).filter(Boolean) as P[];
    if (!ps.length) return;
    const x0 = Math.min(...ps.map((p) => p.x)) - 90, x1 = Math.max(...ps.map((p) => p.x)) + 90;
    const y0 = Math.min(...ps.map((p) => p.y)) - 70, y1 = Math.max(...ps.map((p) => p.y)) + 70;
    const k = Math.max(0.8, Math.min(1.7, W / (x1 - x0), H / (y1 - y0)));
    glide({ k, x: W / 2 - ((x0 + x1) / 2) * k, y: H / 2 - ((y0 + y1) / 2) * k });
  };

  const matchRank = useMemo(() => Object.fromEntries((data?.matches || []).map((m, i) => [m.id, i + 1])), [data]);
  const focus = sel || hover;
  const lit = useMemo(() => {  // what stays bright: search hits or the focused node, with their neighbours
    if (!data) return null;
    const seeds = new Set<string>(focus ? [focus] : q ? Object.keys(matchRank) : []);
    if (!seeds.size) return null;
    const out = new Set(seeds);
    for (const e of data.edges) {
      if (e.relation === "in") continue;
      if (seeds.has(e.source)) out.add(e.target);
      if (seeds.has(e.target)) out.add(e.source);
    }
    return out;
  }, [data, focus, q, matchRank]);

  const toggleKind = (k: string) => setKinds((ks) => (ks.includes(k) ? ks.filter((x) => x !== k) : [...ks, k]));
  const toSvg = (ev: { clientX: number; clientY: number }): P => {
    const r = svg.current!.getBoundingClientRect();
    return { x: ((ev.clientX - r.left) / r.width) * W, y: ((ev.clientY - r.top) / r.height) * H };
  };
  const zoom = (f: number, at?: P) => setView((v) => {
    const k = Math.max(0.4, Math.min(4, v.k * f)), c = at || { x: W / 2, y: H / 2 };
    return { k, x: c.x - ((c.x - v.x) * k) / v.k, y: c.y - ((c.y - v.y) * k) / v.k };
  });
  useEffect(() => {
    const el = svg.current;
    if (!el) return;
    const wheel = (ev: WheelEvent) => { ev.preventDefault(); zoom(ev.deltaY < 0 ? 1.15 : 1 / 1.15, toSvg(ev)); };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  });
  const centreOn = (id: string) => { const p = target(id), k = Math.max(viewRef.current.k, 1.3); if (p) glide({ k, x: W / 2 - p.x * k, y: H / 2 - p.y * k }); };
  // a new search frames its results; clearing it shows the whole map again
  const matchKey = (data?.matches || []).map((m) => m.id).join();
  useEffect(() => {
    if (!placed) return;
    if (q && data?.matches.length) {  // frame the best match's neighbourhood: its startup's other matches
      const home = (id: string) => { const n = data.nodes.find((x) => x.id === id); return n?.type === "memory" ? (n.startup || "hub") : id; };
      const h = home(data.matches[0].id);
      frame(data.matches.slice(0, 8).map((m) => m.id).filter((id) => home(id) === h).concat(h === "hub" ? [] : [`startup:${h}`]));
    }
    else if (!q) glide({ x: 0, y: 0, k: 1 });
  }, [q, matchKey, placed]);  // eslint-disable-line react-hooks/exhaustive-deps
  const pick = (id: string) => { setSel(id); centreOn(id); };

  const label = (n: N) => n.type !== "memory" || view.k >= 2.4 || focus === n.id || (matchRank[n.id] && (matchRank[n.id] <= 3 || view.k >= 1.8)) || (!q && lit?.has(n.id) && view.k >= 1.2);

  return (
    <>
      <PageHead title="Memory Map" icon={<Network size={20} />}
        sub="Every decision, problem, fix and lesson you can see, organised around its startup and linked to the people, systems and policies in it. Search lights up what Echo would retrieve." />

      <Card className="mb-3" bodyClass="p-3">
        <div className="flex flex-wrap items-center gap-2 p-3">
          <form className="flex items-center gap-2 flex-1 min-w-[280px]" onSubmit={(e) => { e.preventDefault(); setQ(input.trim()); setSel(null); }}>
            <div className="relative flex-1"><Search size={15} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-faint" />
              <input className="inp w-full pl-8" placeholder="Find in memory: a question, a name, a problem…" value={input} onChange={(e) => setInput(e.target.value)} aria-label="Find in memory" /></div>
            <button className="btn btn-primary">Find</button>
            {q && <button type="button" className="btn" onClick={() => { setInput(""); setQ(""); }}><X size={14} /> Clear</button>}
          </form>
          <select className="inp" value={startup} onChange={(e) => setStartup(e.target.value)} aria-label="Startup">
            <option value="">All startups</option>{startups.data?.map((s: any) => <option key={s.id} value={s.name}>{s.name}</option>)}<option value="hub">Hub-wide</option>
          </select>
          <label className="flex items-center gap-1 text-[12.5px] text-muted">From <input type="date" className="inp" value={since} onChange={(e) => setSince(e.target.value)} /></label>
          <label className="flex items-center gap-1 text-[12.5px] text-muted">to <input type="date" className="inp" value={until} onChange={(e) => setUntil(e.target.value)} /></label>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 px-3 pb-3">
          {MEMORY_KINDS.map((k) => (
            <button key={k} onClick={() => toggleKind(k)} className={cx("chip border", kinds.length && !kinds.includes(k) ? "opacity-40 bg-white border-line" : "bg-white border-line2")}>
              <span className="inline-block w-2.5 h-2.5 rounded-full" style={{ background: KIND_COLOR[k] }} />{KIND[k]?.[1] || k}{data?.counts[k] ? <span className="text-faint ml-1">{data.counts[k]}</span> : null}
            </button>
          ))}
          <label className="flex items-center gap-1.5 text-[12.5px] text-muted ml-2"><input type="checkbox" checked={showEntities} onChange={(e) => setShowEntities(e.target.checked)} /> People, systems &amp; policies</label>
          <div className="ml-auto flex items-center rounded-[4px] border border-line2 overflow-hidden text-[12.5px]">
            {(["clusters", "timeline"] as const).map((l) => (
              <button key={l} onClick={() => setLayout(l)} className={cx("px-3 py-1.5 flex items-center gap-1.5", layout === l ? "bg-brand text-white" : "bg-white text-muted")}>
                {l === "clusters" ? <GitBranch size={13} /> : <History size={13} />}{l === "clusters" ? "By startup" : "Over time"}</button>
            ))}
          </div>
        </div>
      </Card>

      {g.error && <ErrorBox error={g.error} />}
      <div className="grid gap-3 items-start" style={{ gridTemplateColumns: "minmax(0,1fr) 360px" }}>
        <Card bodyClass="p-0" className="relative overflow-hidden">
          {!data ? <div className="h-[560px] flex items-center justify-center"><Loading /></div> : (
            <>
              <div className="absolute top-2 left-3 text-[12px] text-faint z-10">{data.nodes.length} nodes · {data.edges.length} links · {data.ms} ms{g.loading && " · updating…"}</div>
              <div className="absolute top-2 right-2 z-10 flex flex-col gap-1">
                <button className="btn btn-sm bg-white" title="Zoom in" onClick={() => glide({ k: Math.min(4, view.k * 1.3), x: W / 2 - ((W / 2 - view.x) * Math.min(4, view.k * 1.3)) / view.k, y: H / 2 - ((H / 2 - view.y) * Math.min(4, view.k * 1.3)) / view.k })}><Plus size={14} /></button>
                <button className="btn btn-sm bg-white" title="Zoom out" onClick={() => glide({ k: Math.max(0.4, view.k / 1.3), x: W / 2 - ((W / 2 - view.x) * Math.max(0.4, view.k / 1.3)) / view.k, y: H / 2 - ((H / 2 - view.y) * Math.max(0.4, view.k / 1.3)) / view.k })}><Minus size={14} /></button>
                <button className="btn btn-sm bg-white" title="Fit" onClick={() => glide({ x: 0, y: 0, k: 1 })}><Maximize2 size={14} /></button>
                {sel && <button className="btn btn-sm bg-white" title="Centre on selection" onClick={() => centreOn(sel)}><Crosshair size={14} /></button>}
              </div>
              <svg ref={svg} viewBox={`0 0 ${W} ${H}`} className="w-full block select-none bg-[#FCFCFB]" style={{ height: "min(68vh, 760px)", cursor: pan.current ? "grabbing" : "grab" }}
                role="img" aria-label="Memory map"
                onPointerDown={(e) => { if (e.target === svg.current || (e.target as Element).getAttribute("data-bg")) { const p = toSvg(e); pan.current = { x: p.x, y: p.y, vx: view.x, vy: view.y }; } }}
                onPointerMove={(e) => {
                  const p = toSvg(e);
                  if (drag.current) setDragged((d) => ({ ...d, [drag.current!]: { x: (p.x - view.x) / view.k, y: (p.y - view.y) / view.k } }));
                  else if (pan.current) setView((v) => ({ ...v, x: pan.current!.vx + p.x - pan.current!.x, y: pan.current!.vy + p.y - pan.current!.y }));
                }}
                onPointerUp={() => { pan.current = null; drag.current = null; }} onPointerLeave={() => { pan.current = null; drag.current = null; }}>
                <rect data-bg="1" x={0} y={0} width={W} height={H} fill="transparent" onClick={() => setSel(null)} />
                <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
                  {layout === "timeline" && placed && <g>
                    {placed.lanes.map((l, i) => <g key={l.label}><rect x={0} y={l.y - (H - 60) / placed.lanes.length / 2} width={W} height={(H - 60) / placed.lanes.length} fill={i % 2 ? "#F7F7F5" : "transparent"} /></g>)}  {/* the startup node at the lane start carries the name */}
                    {placed.ticks.map((t) => <g key={t.label + t.x}><line x1={t.x} x2={t.x} y1={30} y2={H - 20} stroke="#EEF0F3" /><text x={t.x} y={22} fontSize={10.5} fill="#9CA3AF" textAnchor="middle">{t.label}</text></g>)}
                    <text x={W - 45} y={22} fontSize={10.5} fill="#9CA3AF" textAnchor="middle">no date</text>
                  </g>}
                  {data.edges.map((e, i) => {
                    const a = pos(e.source), b = pos(e.target);
                    if (!a || !b || (layout === "timeline" && e.relation === "in")) return null;
                    const r = REL[e.relation] || { label: e.relation, color: "#CBD5E1" };
                    const on = !lit || (lit.has(e.source) && lit.has(e.target));
                    const curve = layout === "timeline" ? `M${a.x},${a.y} Q${(a.x + b.x) / 2},${Math.min(a.y, b.y) - 30} ${b.x},${b.y}` : `M${a.x},${a.y} L${b.x},${b.y}`;
                    const flow = !!lit && on && e.relation !== "in";
                    return <path key={i} d={curve} fill="none" stroke={r.color} strokeWidth={e.relation === "in" ? 1 : flow ? 2.4 : 1.6}
                      strokeDasharray={r.dash || (flow ? "6 4" : undefined)} className={flow ? "mm-flow" : undefined} opacity={on ? 1 : 0.08}
                      style={{ transition: "opacity .35s, stroke-width .35s" }}>
                      <title>{r.label}{e.reasoning ? `: ${e.reasoning}` : ""}</title></path>;
                  })}
                  {data.nodes.map((n) => {
                    const p = pos(n.id);
                    if (!p) return null;
                    const r = radius(n), on = !lit || lit.has(n.id), rank = matchRank[n.id];
                    return (
                      <g key={n.id} transform={`translate(${p.x},${p.y})`} opacity={on ? 1 : 0.13} style={{ cursor: "pointer", transition: "opacity .35s" }}
                        onPointerDown={(e) => { e.stopPropagation(); drag.current = n.id; }}
                        onClick={(e) => { e.stopPropagation(); setSel(n.id); }}
                        onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}>
                        {rank && <circle r={r + 5} fill="none" stroke="#CD881A" strokeWidth={2} className="mm-pulse" />}
                        {(rank || sel === n.id) && <circle r={r + 5} fill="none" stroke={sel === n.id ? "#1E3A5F" : "#CD881A"} strokeWidth={2.5} />}
                        {hover === n.id && <circle r={r + 9} fill={color(n)} opacity={0.12} />}
                        {n.type === "entity"
                          ? <rect x={-r} y={-r} width={2 * r} height={2 * r} rx={3} fill="#fff" stroke={color(n)} strokeWidth={2.2} />
                          : <circle r={r} fill={color(n)} stroke="#fff" strokeWidth={n.type === "startup" ? 3 : 1.5} opacity={n.status === "superseded" ? 0.45 : 1} />}
                        {n.type === "memory" && n.status === "contested" && <circle r={r + 2} fill="none" stroke="#B91C1C" strokeDasharray="2 2" />}
                        {rank && <text y={-r - 8} fontSize={10} fontWeight={700} fill="#CD881A" textAnchor="middle">{rank}</text>}
                        {label(n) && <text y={r + 13} fontSize={n.type === "startup" ? 13 : 10.5} fontWeight={n.type === "startup" ? 700 : 500}
                          fill={n.type === "startup" ? "#111827" : "#374151"} textAnchor="middle" paintOrder="stroke" stroke="#FCFCFB" strokeWidth={3}>
                          {n.label.length > 42 ? n.label.slice(0, 40) + "…" : n.label}</text>}
                        <title>{n.label}</title>
                      </g>
                    );
                  })}
                </g>
              </svg>
              <div className="flex flex-wrap gap-x-4 gap-y-1 px-3 py-2 border-t border-line text-[11.5px] text-muted">
                <span className="flex items-center gap-1"><span className="w-3 h-3 rounded-full bg-top inline-block" /> Startup</span>
                <span className="flex items-center gap-1"><span className="w-3 h-3 rounded-full inline-block" style={{ background: KIND_COLOR.decision }} /> Memory (colour = kind, faded = replaced)</span>
                {Object.entries(ENTITY_COLOR).slice(0, 3).map(([k, c]) => <span key={k} className="flex items-center gap-1"><span className="w-3 h-3 rounded-[2px] inline-block border-2 bg-white" style={{ borderColor: c }} /> {k[0].toUpperCase() + k.slice(1)}</span>)}
                {["supersedes", "contradicts", "solves", "depends_on", "named_in"].map((k) => <span key={k} className="flex items-center gap-1">
                  <svg width="22" height="6"><line x1="0" y1="3" x2="22" y2="3" stroke={REL[k].color} strokeWidth="2" strokeDasharray={REL[k].dash} /></svg>{REL[k].label}</span>)}
                <span className="ml-auto">Drag to pan · scroll to zoom · drag a node to move it</span>
              </div>
            </>
          )}
        </Card>

        <Card className="sticky top-0 max-h-[calc(100vh-120px)] overflow-y-auto" bodyClass="p-0">
          {sel ? <Detail d={detail.data} loading={detail.loading} error={detail.error} onPick={pick} onClose={() => setSel(null)} go={go} /> : (
            <div className="p-4">
              {q ? <>
                <div className="text-[12px] text-muted mb-2">Echo's retrieval for <b className="text-ink">"{q}"</b>, mapped onto the graph</div>
                {data?.matches.length ? data.matches.map((m, i) => (
                  <button key={m.id} onClick={() => pick(m.id)} className="w-full text-left p-2.5 rounded-[4px] hover:bg-page border-b border-line last:border-0">
                    <div className="flex items-center gap-2 mb-0.5"><span className="text-amber font-bold text-[12px] w-4">{i + 1}</span>
                      {m.type === "memory" ? <KindChip kind={m.kind || ""} /> : <Chip>{m.kind || m.type}</Chip>}<span className="text-[11px] text-faint ml-auto">{m.why}</span></div>
                    <div className="text-[13px] pl-6">{m.label}</div>
                  </button>)) : <div className="text-[13px] text-muted">Nothing in what you can see matches this.</div>}
                <button className="btn btn-sm mt-3" onClick={() => go(`/ask?q=${encodeURIComponent(q)}`)}><MessageSquareText size={14} /> Ask Echo this question</button>
              </> : <>
                <div className="text-[14px] font-semibold mb-1">How to read the map</div>
                <ul className="text-[13px] text-muted list-disc pl-5 space-y-1">
                  <li>Each dark circle is a startup (or the hub); the coloured dots around it are what it decided, ran into, fixed and learned.</li>
                  <li>Squares are people, systems and policies, linked to every record that names them, so shared people and systems connect startups.</li>
                  <li>Coloured lines are the links Echo keeps: what replaced what, contradictions, fixes, dependencies.</li>
                  <li>Search with a question: the numbered rings are what Echo would retrieve, and their neighbours stay lit.</li>
                  <li>Switch to <b>Over time</b> to see each startup's memory as a lane from oldest to newest.</li>
                </ul>
                {data && <div className="grid grid-cols-2 gap-2 mt-4">{Object.entries(data.counts).sort((a, b) => b[1] - a[1]).map(([k, v]) => (
                  <div key={k} className="rounded-[4px] border border-line p-2"><div className="text-[18px] font-semibold">{v}</div><div className="text-[11.5px] text-muted capitalize">{KIND[k]?.[1] || k}</div></div>))}</div>}
              </>}
            </div>
          )}
        </Card>
      </div>
      {data && <Profile data={data} q={q} kinds={kinds} startup={startup} focus={focus}
        onKind={toggleKind} onStartup={(s) => setStartup((cur) => (cur === s ? "" : s))} onPick={pick} sel={sel} />}
    </>
  );
}

/** Charts of the same view the map shows, so every number on them is a set of dots on the map. */
function Profile({ data, q, kinds, startup, focus, sel, onKind, onStartup, onPick }: {
  data: Graph; q: string; kinds: string[]; startup: string; focus: string | null; sel: string | null;
  onKind: (k: string) => void; onStartup: (s: string) => void; onPick: (id: string) => void;
}) {
  const byId = useMemo(() => Object.fromEntries(data.nodes.map((n) => [n.id, n])), [data]);
  const mems = data.nodes.filter((n) => n.type === "memory");
  const matched = new Set(data.matches.map((m) => m.id));
  const count = (ns: N[]) => MEMORY_KINDS.map((k) => ns.filter((n) => n.kind === k).length);
  // the startup in focus: the filter, else the startup of the node under the pointer or selected
  const f = focus ? byId[focus] : undefined;
  const fStartup = startup ? (startup === "hub" ? "Hub-wide" : startup)
    : f?.type === "startup" ? f.label : f?.type === "memory" ? (f.startup || "Hub-wide") : "";
  const inStartup = (n: N) => (n.startup || "Hub-wide") === fStartup;
  const series: Series[] = [{ name: "All in view", color: CHART.grey, values: count(mems), fill: 0.16 }];
  if (fStartup && !startup) series.push({ name: fStartup, color: CHART.navy, values: count(mems.filter(inStartup)), fill: 0.22 });
  if (q) series.push({ name: "Search matches", color: CHART.red, values: count(mems.filter((n) => matched.has(n.id))), fill: 0.1, dash: "5 3" });

  const starts = data.nodes.filter((n) => n.type === "startup").map((s) => {
    const name = s.label, own = mems.filter((n) => (n.startup || "Hub-wide") === name);
    return { key: name === "Hub-wide" ? "hub" : name, label: name, value: own.length,
      overlay: q ? own.filter((n) => matched.has(n.id)).length : 0,
      hint: `${own.filter((n) => n.kind === "decision").length} decisions · ${own.filter((n) => n.kind === "lesson").length} lessons` };
  }).sort((a, b) => b.value - a.value);

  const degree: Record<string, number> = {}, reach: Record<string, Set<string>> = {};
  for (const e of data.edges) for (const [a, b] of [[e.source, e.target], [e.target, e.source]]) {
    if (byId[a]?.type !== "entity") continue;
    degree[a] = (degree[a] || 0) + 1;
    const o = byId[b];
    (reach[a] ||= new Set()).add(o?.type === "memory" ? (o.startup || "Hub-wide") : o?.type === "startup" ? o.label : "");
  }
  const ents = data.nodes.filter((n) => n.type === "entity").map((n) => ({
    key: n.id, label: n.label, value: degree[n.id] || 0, color: ENTITY_COLOR[n.kind || ""] || "#64748B",
    hint: `${n.kind} · across ${[...(reach[n.id] || [])].filter(Boolean).length} startup(s)` }))
    .sort((a, b) => b.value - a.value).slice(0, 8);

  const rels: Record<string, number> = {};
  for (const e of data.edges) if (e.relation !== "in") rels[e.relation] = (rels[e.relation] || 0) + 1;
  const links = Object.entries(rels).map(([k, v]) => ({ key: k, label: REL[k]?.label || k, value: v, color: REL[k]?.color === "#CBD5E1" ? "#94A3B8" : REL[k]?.color }))
    .sort((a, b) => b.value - a.value);

  return (
    <div className="grid gap-3 mt-3 items-start" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(300px, 1fr))" }}>
      <Card title="Memory profile" bodyClass="p-3">
        <div className="text-[11.5px] text-faint mb-1">Share of each kind of record in this view{fStartup && !startup ? `, with ${fStartup}` : ""}{q ? " and the search matches" : ""}. Click a kind to filter the map.</div>
        <RadarChart axes={MEMORY_KINDS.map((k) => ({ key: k, label: KIND[k]?.[1] || k }))} series={series} onAxis={onKind} share
          dimmed={kinds.length ? MEMORY_KINDS.filter((k) => !kinds.includes(k)) : []} />
      </Card>
      <Card title="Records by startup" bodyClass="p-3">
        <div className="text-[11.5px] text-faint mb-1">{q ? "Amber: search matches. " : ""}Click a startup to show only it.</div>
        <BarChart items={starts} onBar={onStartup} active={startup || undefined} unit=" records" overlayName="matched" />
      </Card>
      <Card title="Most connected people & systems" bodyClass="p-3">
        <div className="text-[11.5px] text-faint mb-1">Links to records in this view. Click one to open it on the map.</div>
        <BarChart items={ents} onBar={onPick} active={sel && byId[sel]?.type === "entity" ? sel : undefined} unit=" links" />
      </Card>
      <Card title="Links Echo keeps" bodyClass="p-3">
        <div className="text-[11.5px] text-faint mb-1">Every line on the map other than "belongs to", by type.</div>
        <BarChart items={links} unit=" links" />
      </Card>
    </div>
  );
}

function Detail({ d, loading, error, onPick, onClose, go }: { d: any; loading: boolean; error: string; onPick: (id: string) => void; onClose: () => void; go: (p: string) => void }) {
  if (error) return <div className="p-4"><ErrorBox error={error} /></div>;
  if (!d) return <div className="p-4">{loading ? <Loading /> : null}</div>;
  const n = d.node, m = d.memory;
  const groups: Record<string, any[]> = {};
  for (const l of d.links) (groups[l.relation] ||= []).push(l);
  return (
    <div>
      <div className="flex items-start gap-2 p-4 border-b border-line">
        <div className="flex-1 min-w-0">
          <div className="flex flex-wrap items-center gap-1.5 mb-1">
            {n.type === "memory" ? <><KindChip kind={n.kind} /><StatusChip status={n.status} /></> : <Chip>{n.type === "startup" ? "Startup" : n.kind}</Chip>}
            {n.startup !== undefined && n.type === "memory" && <span className="text-[12px] text-faint">{n.startup || "Hub"} · {fmtDate(n.date)}</span>}
          </div>
          <div className="text-[15px] font-semibold leading-snug">{m?.statement || n.label}</div>
        </div>
        <button className="btn btn-sm" onClick={onClose} aria-label="Close"><X size={14} /></button>
      </div>
      <div className="p-4 space-y-3 text-[13px]">
        {m && <>
          <Field label="Why">{m.why || <span className="text-faint">not stated in the source</span>}</Field>
          <Field label="Who">{m.who && m.who !== "unknown" ? m.who : <span className="text-faint">unknown</span>}</Field>
          {m.alternatives && <Field label="Alternatives considered">{m.alternatives}</Field>}
          {d.evidence && <div className="rounded-[4px] border border-line bg-page p-3">
            <div className="text-[11.5px] text-muted mb-1">Source · {d.evidence.document} · {fmtDate(d.evidence.date)}</div>
            <div className="text-[12.5px] whitespace-pre-wrap">{d.evidence.span}</div></div>}
        </>}
        {d.kinds && <div className="flex flex-wrap gap-1.5">{Object.entries(d.kinds).map(([k, v]: any) => <span key={k}><KindChip kind={k} /> <span className="text-muted">{v}</span></span>)}</div>}
        {d.mentions && <Field label="Named in">{d.mentions.slice(0, 5).map((x: any, i: number) => <div key={i} className="text-[12.5px] text-muted mb-1">“{x.span}” <span className="text-faint">({x.role})</span></div>)}</Field>}
        {Object.entries(groups).sort(([a], [b]) => Number(a === "in") - Number(b === "in")).map(([rel, ls]) => (
          <Field key={rel} label={`${REL[rel]?.label || rel} (${ls.length})`}>
            {ls.slice(0, 12).map((l: any) => (
              <button key={l.node.id + l.direction} onClick={() => onPick(l.node.id)} className="w-full text-left flex items-start gap-2 py-1 hover:text-brand">
                <span className="mt-1 inline-block w-2.5 h-2.5 shrink-0" style={{ background: color(l.node), borderRadius: l.node.type === "entity" ? 2 : 99 }} />
                <span className="flex-1">{l.node.label}{l.reasoning && <span className="block text-[11.5px] text-faint">{l.reasoning}</span>}</span>
              </button>))}
            {ls.length > 12 && <div className="text-[12px] text-faint">and {ls.length - 12} more</div>}
          </Field>
        ))}
        <div className="flex flex-wrap gap-2 pt-1">
          <button className="btn btn-sm" onClick={() => go(`/ask?q=${encodeURIComponent(n.type === "memory" ? `Why: ${m?.statement || n.label}` : `What do we know about ${n.label}?`)}`)}><MessageSquareText size={14} /> Ask Echo</button>
          {n.type === "memory" && n.kind === "decision" && <button className="btn btn-sm" onClick={() => go(`/timeline?memory=${n.id}`)}><History size={14} /> History</button>}
          {n.type === "entity" && <button className="btn btn-sm" onClick={() => go(`/wiki?page=${n.id}`)}><BookMarked size={14} /> Wiki page</button>}
          {n.type === "startup" && <button className="btn btn-sm" onClick={() => go(`/timeline?startup=${encodeURIComponent(n.startup || "__hub__")}`)}><History size={14} /> Timeline</button>}
        </div>
      </div>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <div><div className="text-[11px] uppercase tracking-wide text-faint font-semibold mb-0.5">{label}</div><div>{children}</div></div>;
}
