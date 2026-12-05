import { useState } from "react";
import { GitBranch } from "lucide-react";
import { api } from "../../api";
import { Card, Drawer, Empty, ErrorBox, fmtDate, Loading, PageHead, Seg, StageChip, useAsync } from "../../ui";

export function FlowTrack() {
  const [exp, setExp] = useState("");
  const { data, error, loading } = useAsync(() => api.get(`/api/admin/runs?limit=200${exp ? `&experiment=${exp}` : ""}`), [exp]);
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <PageHead title="Flow Track" icon={<GitBranch size={20} />} sub={data ? `MLflow: ${data.mlflow.detail}` : "Every pipeline run with its steps"} />
      {error && <ErrorBox error={error} />}
      {data && (
        <div className="grid sm:grid-cols-5 gap-3 mb-4">
          {data.experiments.map((e: any) => (
            <button key={e.name} onClick={() => setExp(exp === e.name ? "" : e.name)} className={`card p-4 text-left ${exp === e.name ? "border-brand" : ""}`}>
              <div className="font-medium capitalize">{e.name}</div><div className="text-[22px] font-semibold">{e.runs}</div>
              <div className="text-[12px] text-muted">{e.failed} failed · {e.mean_duration_ms} ms mean</div>
            </button>
          ))}
        </div>
      )}
      <div className="mb-3"><Seg value={exp} onChange={setExp} options={[{ value: "", label: "All" }, ...["ingestion", "retrieval", "discovery", "evaluation", "maintenance"].map((v) => ({ value: v, label: v }))]} /></div>
      <Card>
        {loading && !data ? <Loading /> : (
          <table className="w-full text-[13px]"><thead><tr><th className="th">Run</th><th className="th">Experiment</th><th className="th">User</th><th className="th">Started</th><th className="th">Duration</th><th className="th">Status</th><th className="th">MLflow</th></tr></thead>
            <tbody>{data?.runs.map((r: any) => (
              <tr key={r.id} className="hover:bg-slate-50 cursor-pointer" onClick={() => setOpen(r.id)}>
                <td className="td max-w-[380px] truncate">{r.name}</td><td className="td">{r.experiment}</td><td className="td">{r.user}</td>
                <td className="td whitespace-nowrap">{fmtDate(r.started_at, true)}</td><td className="td mono">{r.duration_ms} ms</td><td className="td"><StageChip stage={r.status} /></td>
                <td className="td text-[12px] text-muted">{r.mlflow_status}</td></tr>
            ))}</tbody></table>
        )}
        {data && !data.runs.length && <Empty>No runs.</Empty>}
      </Card>
      {open && <RunDrawer id={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function RunDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { data } = useAsync(() => api.get(`/api/admin/runs/${id}`), [id]);
  return (
    <Drawer open onClose={onClose} title={data?.name ?? "Run"} width={680}>
      {!data ? <Loading /> : (
        <div className="space-y-4 text-[13px]">
          <ol className="space-y-1.5">{data.steps.map((s: any) => (
            <li key={s.index} className="flex gap-2"><span className="mono text-faint w-5">{s.index}</span><span className="w-44 font-medium">{s.name}</span><StageChip stage={s.status} />
              <span className="text-muted flex-1">{s.detail}{Object.keys(s.counts || {}).length ? ` · ${JSON.stringify(s.counts)}` : ""}</span><span className="mono text-faint">{s.duration_ms} ms</span></li>
          ))}</ol>
          <div><div className="lbl">Params</div><pre className="mono text-[12px] bg-slate-50 p-3 rounded-lg overflow-x-auto">{JSON.stringify(data.params, null, 1)}</pre></div>
          <div><div className="lbl">Metrics</div><pre className="mono text-[12px] bg-slate-50 p-3 rounded-lg overflow-x-auto">{JSON.stringify(data.metrics, null, 1)}</pre></div>
        </div>
      )}
    </Drawer>
  );
}
