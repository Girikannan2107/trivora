import { useState } from "react";
import { api } from "../../api";
import type { PageProps } from "../../App";
import { Card, cx, Empty, ErrorBox, fmtDate, Loading, PageHead, Rows, Seg, StepChip, useAsync } from "../../ui";

const STEP_COLOR: Record<string, string> = { completed: "#15803d", skipped: "#a3a39c", stubbed: "#d97706", failed: "#d92d20", unavailable: "#d92d20" };

export function FlowTrack({ nav, path }: PageProps) {
  const [exp, setExp] = useState<string>("");
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/admin/runs?limit=200${exp ? `&experiment=${exp}` : ""}`), [exp]);
  const runId = path[0];
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  return (
    <div>
      <PageHead title="Flow Track" sub={`MLflow-style experiment tracking · ${data.mlflow.state === "connected" ? "mirrored to MLflow" : data.mlflow.state === "local" ? "recorded in TRIVORA's database (set MLFLOW_TRACKING_URI to mirror)" : "MLflow not reachable — " + (data.mlflow.detail ?? "")}`}
        right={<><Seg value={exp} onChange={setExp} options={[{ value: "", label: "All" }, ...data.experiments.map((e: any) => ({ value: e.name, label: e.name }))]} /><button className="btn" onClick={reload}>Refresh</button></>} />
      <div className="grid grid-cols-2 xl:grid-cols-4 gap-3 mb-3">
        {data.experiments.map((e: any) => (
          <button key={e.name} onClick={() => setExp(e.name === exp ? "" : e.name)} className={cx("card text-left px-4 py-3", exp === e.name && "border-navy")}>
            <div className="flex items-center justify-between"><span className="mono text-[12px] text-muted">trivora-{e.name}</span>{e.failed > 0 && <span className="text-[11.5px] text-crit">{e.failed} failed</span>}</div>
            <div className="text-[28px] font-bold leading-tight">{e.runs}<span className="text-[13px] font-normal text-muted"> runs</span></div>
            <div className="text-[11.5px] text-faint">{e.description}</div>
            <div className="mono text-[11px] text-faint mt-1">mean {e.mean_duration_ms} ms · last {fmtDate(e.last_run, true)}</div>
          </button>
        ))}
      </div>
      <div className="grid grid-cols-1 2xl:grid-cols-[1fr_640px] gap-3 items-start">
        <Card title="Runs" sub={`${data.runs.length} shown`}>
          <div className="max-h-[calc(100vh-330px)] overflow-auto">
            <table className="w-full text-[13px]">
              <thead className="sticky top-0 bg-white"><tr><th className="th">Run</th><th className="th">Experiment</th><th className="th">Name</th><th className="th">User</th><th className="th">Started</th><th className="th">ms</th><th className="th">Flow</th><th className="th">Status</th></tr></thead>
              <tbody>{data.runs.map((r: any) => (
                <tr key={r.id} onClick={() => nav(`flow/${r.id}`)} className={cx("cursor-pointer", runId === r.id ? "bg-[#eef3fa]" : "hover:bg-[#fafaf8]")}>
                  <td className="td mono">{r.id.slice(0, 6)}</td><td className="td mono text-[12px]">{r.experiment}</td>
                  <td className="td max-w-[280px] truncate" title={r.name}>{r.name}</td><td className="td">{r.user}</td>
                  <td className="td whitespace-nowrap mono text-[12px]">{fmtDate(r.started_at, true)}</td><td className="td mono">{r.duration_ms}</td>
                  <td className="td"><div className="flex gap-[3px]">{(r.steps ?? []).map((s: any) => <span key={s.index} title={`${s.name}: ${s.status}`} className="w-2.5 h-2.5 rounded-sm" style={{ background: STEP_COLOR[s.status] ?? "#ccc" }} />)}</div></td>
                  <td className="td"><StepChip status={r.status} /></td>
                </tr>))}</tbody>
            </table>
            {!data.runs.length && <Empty>No runs yet.</Empty>}
          </div>
        </Card>
        {runId ? <RunDetail id={runId} nav={nav} /> : <Card><Empty>Select a run to see its flow, parameters and metrics.</Empty></Card>}
      </div>
    </div>
  );
}

function RunDetail({ id, nav }: { id: string; nav: (to: string) => void }) {
  const { data, error, loading } = useAsync(() => api.get(`/api/admin/runs/${id}`), [id]);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Card><Loading /></Card>;
  const steps = data.steps ?? [];
  const total = Math.max(1, steps.reduce((a: number, s: any) => a + s.duration_ms, 0));
  return (
    <Card title={<span className="mono">run {data.id.slice(0, 8)}</span>} sub={data.name} right={<StepChip status={data.status} />}>
      <div className="p-4 space-y-4">
        <div className="mono text-[11.5px] text-faint">{data.experiment} · {data.user} · {fmtDate(data.started_at, true)} · {data.duration_ms} ms · MLflow: {data.mlflow_status || "—"}{data.mlflow_run_id ? ` (${data.mlflow_run_id.slice(0, 8)})` : ""}</div>
        <div>
          <div className="mono text-[11px] tracking-wider text-muted mb-2">FLOW</div>
          <div className="flex flex-wrap items-stretch gap-1">
            {steps.map((s: any, i: number) => (
              <div key={s.index} className="flex items-center gap-1">
                <div className="border rounded-[3px] px-2.5 py-1.5 min-w-[92px]" style={{ borderColor: STEP_COLOR[s.status], background: `${STEP_COLOR[s.status]}10` }}>
                  <div className="text-[12px] font-medium">{s.name}</div>
                  <div className="mono text-[10.5px]" style={{ color: STEP_COLOR[s.status] }}>{s.status} · {s.duration_ms}ms</div>
                </div>
                {i < steps.length - 1 && <span className="text-faint">→</span>}
              </div>
            ))}
          </div>
          <div className="flex h-2 mt-2 rounded overflow-hidden">{steps.map((s: any) => <div key={s.index} title={`${s.name} ${s.duration_ms} ms`} style={{ width: `${(s.duration_ms / total) * 100}%`, background: STEP_COLOR[s.status], opacity: 0.75 }} />)}</div>
        </div>
        <table className="w-full text-[12.5px]">
          <thead><tr><th className="th">#</th><th className="th">Step</th><th className="th">Detail</th><th className="th">Counts</th></tr></thead>
          <tbody>{steps.map((s: any) => (
            <tr key={s.index}><td className="td mono">{s.index}</td><td className="td font-medium whitespace-nowrap">{s.name}</td><td className="td text-muted">{s.detail}</td>
              <td className="td mono text-[11px]">{Object.entries(s.counts ?? {}).map(([k, v]) => `${k}=${v}`).join(" ")}</td></tr>
          ))}</tbody>
        </table>
        <div className="grid md:grid-cols-2 gap-4">
          <div><div className="mono text-[11px] tracking-wider text-muted mb-2">PARAMETERS</div><Rows rows={Object.entries(data.params).map(([k, v]) => [k, String(v)])} /></div>
          <div><div className="mono text-[11px] tracking-wider text-muted mb-2">METRICS</div><Rows rows={Object.entries(data.metrics).map(([k, v]) => [k, Number(v).toFixed(Number.isInteger(v) ? 0 : 3)])} /></div>
        </div>
        {Object.keys(data.tags ?? {}).length > 0 && <div><div className="mono text-[11px] tracking-wider text-muted mb-2">TAGS</div><Rows rows={Object.entries(data.tags).map(([k, v]) => [k, String(v)])} /></div>}
        {(data.documents.length > 0 || data.proposals.length > 0) && (
          <div className="text-[13px] space-y-1">
            {data.documents.map((d: any) => <div key={d.id}>Document: <span className="mono">{d.title}</span></div>)}
            {data.proposals.length > 0 && <div>Raised: {data.proposals.map((p: any) => `${p.ref} (${p.state})`).join(", ")}</div>}
          </div>
        )}
        <button className="btn" onClick={() => nav("flow")}>Close</button>
      </div>
    </Card>
  );
}
