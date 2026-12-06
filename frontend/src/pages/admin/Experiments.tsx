import { useMemo, useState } from "react";
import { FlaskConical, GitCompare, PlugZap } from "lucide-react";
import { api } from "../../api";
import { Card, Chip, cx, Drawer, Empty, ErrorBox, fmtDate, Loading, Notice, PageHead, StageChip, useAsync } from "../../ui";

/* MLflow-style view of Echo's own runs table: experiments, runs with params and metrics, a metric
   over time, side-by-side comparison, and the state of the optional mirror to a real MLflow server. */
export function Experiments() {
  const ex = useAsync(() => api.get("/api/admin/experiments"), []);
  const [exp, setExp] = useState("ingestion");
  const [metric, setMetric] = useState("");
  const runs = useAsync(() => api.get(`/api/admin/runs?limit=200&experiment=${exp}`), [exp]);
  const current = ex.data?.experiments.find((e: any) => e.name === exp);
  const m = metric && current?.metric_keys.includes(metric) ? metric : current?.metric_keys[0] || "";
  const series = useAsync(() => (m ? api.get(`/api/admin/experiments/${exp}/series?metric=${encodeURIComponent(m)}`) : Promise.resolve([])), [exp, m]);
  const [picked, setPicked] = useState<string[]>([]);
  const [compare, setCompare] = useState(false);
  const [open, setOpen] = useState<string | null>(null);
  const toggle = (id: string) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id].slice(-6)));

  return (
    <>
      <PageHead title="Experiments" icon={<FlaskConical size={20} />} sub="Every pipeline, answer, discovery and evaluation is a tracked run (MLflow model)"
        right={<button className="btn" disabled={picked.length < 2} onClick={() => setCompare(true)}><GitCompare size={16} />Compare {picked.length || ""} runs</button>} />
      {ex.error && <ErrorBox error={ex.error} />}
      {ex.data && <Mirror status={ex.data.mirror} counts={ex.data.mirror_counts} />}
      {ex.data && (
        <div className="grid sm:grid-cols-5 gap-3 mb-4">
          {ex.data.experiments.map((e: any) => (
            <button key={e.name} onClick={() => { setExp(e.name); setPicked([]); }} className={cx("card p-4 text-left", exp === e.name && "border-brand ring-1 ring-brand")}>
              <div className="font-medium capitalize">{e.name}</div><div className="text-[22px] font-semibold">{e.runs}</div>
              <div className="text-[12px] text-muted">{e.failed} failed · {e.mean_duration_ms} ms mean</div>
              <div className="text-[11.5px] text-faint mt-1">{e.last_run ? `last ${fmtDate(e.last_run, true)}` : "no runs yet"}</div>
            </button>
          ))}
        </div>
      )}
      <div className="grid lg:grid-cols-[1fr_340px] gap-4 mb-4">
        <Card title={<span className="capitalize">{exp}: {m || "no numeric metric yet"}</span>} sub={current?.description}
          right={current?.metric_keys.length ? (
            <select className="inp h-8" value={m} onChange={(e) => setMetric(e.target.value)} aria-label="Metric">
              {current.metric_keys.map((k: string) => <option key={k}>{k}</option>)}
            </select>) : null}>
          {series.data?.length ? <LineChart points={series.data} onPick={(id) => setOpen(id)} /> : <Empty>No runs with this metric yet.</Empty>}
        </Card>
        <Card title="Logged keys" sub="Across the last 200 runs">
          <div className="p-4 space-y-3 text-[12.5px]">
            <div><div className="lbl mb-1">Metrics</div><div className="flex flex-wrap gap-1">{(current?.metric_keys || []).map((k: string) => <Chip key={k} tone="brand">{k}</Chip>)}</div></div>
            <div><div className="lbl mb-1">Params</div><div className="flex flex-wrap gap-1">{(current?.param_keys || []).map((k: string) => <Chip key={k}>{k}</Chip>)}</div></div>
          </div>
        </Card>
      </div>
      <Card title="Runs" sub="Tick runs to compare them; click a row for its steps">
        {runs.loading && !runs.data ? <Loading /> : (
          <div className="overflow-x-auto"><table className="w-full text-[13px]"><thead><tr><th className="th w-8" /><th className="th">Run</th><th className="th">User</th><th className="th">Started</th><th className="th">Duration</th><th className="th">Status</th>{m && <th className="th">{m}</th>}<th className="th">MLflow</th></tr></thead>
            <tbody>{runs.data?.runs.map((r: any) => (
              <tr key={r.id} className="hover:bg-gray-50 cursor-pointer" onClick={() => setOpen(r.id)}>
                <td className="td" onClick={(e) => e.stopPropagation()}><input type="checkbox" checked={picked.includes(r.id)} onChange={() => toggle(r.id)} aria-label={`Compare ${r.name}`} /></td>
                <td className="td max-w-[380px] truncate">{r.name}</td><td className="td">{r.user}</td>
                <td className="td whitespace-nowrap">{fmtDate(r.started_at, true)}</td><td className="td mono">{r.duration_ms} ms</td><td className="td"><StageChip stage={r.status} /></td>
                {m && <td className="td mono">{r.metrics?.[m] ?? "—"}</td>}
                <td className="td text-[12px] text-muted">{r.mlflow_status || "—"}</td></tr>
            ))}</tbody></table></div>
        )}
        {runs.data && !runs.data.runs.length && <Empty>No runs in this experiment.</Empty>}
      </Card>
      {open && <RunDrawer id={open} onClose={() => setOpen(null)} />}
      {compare && <CompareDrawer ids={picked} onClose={() => setCompare(false)} />}
    </>
  );
}

function Mirror({ status, counts }: { status: any; counts: Record<string, number> }) {
  const [test, setTest] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const run = () => { setBusy(true); api.post("/api/admin/mlflow/test").then(setTest).catch((e) => setTest({ state: "unreachable", detail: e.message })).finally(() => setBusy(false)); };
  return (
    <Notice tone={status.configured ? (status.enabled ? "green" : "amber") : "brand"} className="mb-4">
      <div className="flex flex-wrap items-center gap-3">
        <PlugZap size={16} />
        <span className="flex-1">
          {status.configured
            ? <>Mirroring to <b>{status.kind}</b> at <span className="mono">{status.host}</span> (auth: {status.auth}, experiments <span className="mono">{status.experiment_prefix}-*</span>){!status.enabled && " — turned off in Settings"}.</>
            : <>Runs are kept in Echo&apos;s database. To mirror them to MLflow (DagsHub, Databricks or your own server), set <span className="mono">MLFLOW_TRACKING_URI</span> and a token in the environment.</>}
          {" "}{Object.entries(counts).map(([k, v]) => `${v} ${k}`).join(" · ")}
        </span>
        <button className="btn btn-sm" onClick={run} disabled={busy}>{busy ? "Testing…" : "Test connection"}</button>
      </div>
      {test && <div className="mt-2 text-[12.5px]"><StageChip stage={test.state === "connected" ? "completed" : test.state === "local" ? "skipped" : "failed"} /> {test.detail}</div>}
    </Notice>
  );
}

function LineChart({ points, onPick }: { points: { run_id: string; name: string; at: string; value: number; status: string }[]; onPick: (id: string) => void }) {
  const W = 760, H = 220, P = { l: 48, r: 16, t: 14, b: 28 };
  const vals = points.map((p) => p.value);
  const lo = Math.min(...vals), hi = Math.max(...vals);
  const span = hi - lo || Math.abs(hi) || 1;
  const x = (i: number) => P.l + (points.length === 1 ? (W - P.l - P.r) / 2 : (i * (W - P.l - P.r)) / (points.length - 1));
  const y = (v: number) => P.t + (H - P.t - P.b) * (1 - (v - (lo - span * 0.05)) / (span * 1.1));
  const d = points.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(p.value).toFixed(1)}`).join(" ");
  const ticks = [lo, lo + span / 2, hi];
  const [hover, setHover] = useState<number | null>(null);
  const fmt = useMemo(() => (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(2)), []);
  return (
    <div className="p-3 relative">
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[220px]" role="img" aria-label="Metric over runs">
        {ticks.map((v) => <g key={v}><line x1={P.l} x2={W - P.r} y1={y(v)} y2={y(v)} stroke="#E5E7EB" /><text x={P.l - 6} y={y(v) + 4} textAnchor="end" fontSize="11" fill="#6B7280">{fmt(v)}</text></g>)}
        <path d={d} fill="none" stroke="#1E3A5F" strokeWidth="2" />
        {points.map((p, i) => (
          <circle key={p.run_id} cx={x(i)} cy={y(p.value)} r={hover === i ? 5 : 3.2} fill={p.status === "FAILED" ? "#B91C1C" : "#1E3A5F"} stroke="#fff" strokeWidth="1.5"
            className="cursor-pointer" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} onClick={() => onPick(p.run_id)} />
        ))}
        <text x={P.l} y={H - 8} fontSize="11" fill="#6B7280">{fmtDate(points[0].at)}</text>
        <text x={W - P.r} y={H - 8} fontSize="11" fill="#6B7280" textAnchor="end">{fmtDate(points[points.length - 1].at)}</text>
      </svg>
      {hover !== null && (
        <div className="absolute top-3 right-4 card px-3 py-2 text-[12px] max-w-[320px]">
          <div className="font-medium truncate">{points[hover].name}</div>
          <div className="text-muted">{fmtDate(points[hover].at, true)} · <span className="mono text-ink">{fmt(points[hover].value)}</span></div>
        </div>
      )}
    </div>
  );
}

function RunDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { data } = useAsync(() => api.get(`/api/admin/runs/${id}`), [id]);
  return (
    <Drawer open onClose={onClose} title={data?.name ?? "Run"} width={680}>
      {!data ? <Loading /> : (
        <div className="space-y-4 text-[13px]">
          <div className="flex flex-wrap gap-2"><StageChip stage={data.status} /><Chip>{data.experiment}</Chip><Chip>{data.duration_ms} ms</Chip>{data.mlflow_run_id && <Chip tone="green">MLflow {data.mlflow_run_id.slice(0, 8)}</Chip>}</div>
          <ol className="space-y-1.5">{data.steps.map((s: any) => (
            <li key={s.index} className="flex gap-2"><span className="mono text-faint w-5">{s.index}</span><span className="w-40 font-medium">{s.name}</span><StageChip stage={s.status} />
              <span className="text-muted flex-1">{s.detail}{Object.keys(s.counts || {}).length ? ` · ${JSON.stringify(s.counts)}` : ""}</span><span className="mono text-faint">{s.duration_ms} ms</span></li>
          ))}</ol>
          <KV title="Params" obj={data.params} /><KV title="Metrics" obj={data.metrics} /><KV title="Tags" obj={data.tags} />
        </div>
      )}
    </Drawer>
  );
}

function KV({ title, obj }: { title: string; obj: Record<string, unknown> }) {
  const e = Object.entries(obj || {});
  return (
    <div><div className="lbl mb-1">{title}</div>
      {e.length ? <table className="w-full text-[12.5px]"><tbody>{e.map(([k, v]) => <tr key={k}><td className="py-1 pr-3 text-muted w-48 align-top">{k}</td><td className="py-1 mono break-all">{typeof v === "object" ? JSON.stringify(v) : String(v)}</td></tr>)}</tbody></table>
        : <div className="text-faint text-[12.5px]">none</div>}
    </div>
  );
}

function CompareDrawer({ ids, onClose }: { ids: string[]; onClose: () => void }) {
  const { data, error } = useAsync(() => api.get(`/api/admin/compare?ids=${ids.join(",")}`), [ids.join(",")]);
  const [diffOnly, setDiffOnly] = useState(true);
  return (
    <Drawer open onClose={onClose} title={`Compare ${ids.length} runs`} width={980}>
      {error && <ErrorBox error={error} />}
      {!data ? <Loading /> : (
        <div className="text-[12.5px] overflow-x-auto">
          <label className="flex items-center gap-2 mb-3"><input type="checkbox" checked={diffOnly} onChange={(e) => setDiffOnly(e.target.checked)} />Only params that differ</label>
          <table className="w-full">
            <thead><tr><th className="th">Key</th>{data.runs.map((r: any) => <th key={r.id} className="th normal-case max-w-[200px] truncate" title={r.name}>{r.name}</th>)}</tr></thead>
            <tbody>
              <tr><td className="td text-muted">started</td>{data.runs.map((r: any) => <td key={r.id} className="td">{fmtDate(r.started_at, true)}</td>)}</tr>
              <tr><td className="td text-muted">duration</td>{data.runs.map((r: any) => <td key={r.id} className="td mono">{r.duration_ms} ms</td>)}</tr>
              {data.metrics.map((mm: any) => {
                const best = Math.max(...mm.values.filter((v: any) => v !== null));
                return <tr key={mm.key}><td className="td font-medium">{mm.key}</td>{mm.values.map((v: any, i: number) => <td key={i} className={cx("td mono", v === best && "text-good font-semibold")}>{v ?? "—"}</td>)}</tr>;
              })}
              {data.params.filter((p: any) => !diffOnly || p.differs).map((p: any) => (
                <tr key={p.key}><td className="td text-muted">{p.key}</td>{p.values.map((v: any, i: number) => <td key={i} className={cx("td break-all", p.differs && "bg-warnbg/60")}>{v === null || v === undefined ? "—" : typeof v === "object" ? JSON.stringify(v) : String(v)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Drawer>
  );
}
