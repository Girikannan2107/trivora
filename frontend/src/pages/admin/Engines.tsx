import { useState } from "react";
import { api } from "../../api";
import type { PageProps } from "../../App";
import { Card, EngineChip, ErrorBox, fmtDate, Loading, PageHead, Rows, StepChip, useAsync } from "../../ui";

export function Engines({ nav }: PageProps) {
  const { data, error, loading, reload } = useAsync(() => api.get("/api/admin/engines"), []);
  const runs = useAsync(() => api.get("/api/admin/runs?experiment=evaluation&limit=8"), []);
  const [check, setCheck] = useState<any>(null);
  const [busy, setBusy] = useState("");
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;

  const doCheck = async () => { setBusy("check"); try { setCheck(await api.post("/api/admin/engines/check")); reload(); } finally { setBusy(""); } };
  const evaluate = async () => { setBusy("eval"); try { await api.post("/api/admin/evaluate"); runs.reload(); } finally { setBusy(""); } };
  const latest = runs.data?.runs?.[0];
  const ACTIONS: Record<string, [string, () => void]> = {
    extractor: ["Test connection", doCheck], embeddings: ["Re-index vectors", () => nav("data")], hipporag: ["Tune retrieval", () => nav("settings")],
    translator: ["Settings", () => nav("settings")], ocr: ["See ingest log", () => nav("flow")], tracking: ["Open run history", () => nav("flow")],
  };

  return (
    <div>
      <PageHead title="Engines" sub={`${data.engines.filter((e: any) => e.state === "ready").length} of ${data.engines.length} ready`} right={<button className="btn" disabled={!!busy} onClick={doCheck}>{busy === "check" ? "Checking…" : "Check all connections"}</button>} />
      {check && (
        <div className="card px-4 py-2.5 mb-3 text-[13px] flex flex-wrap gap-5">
          {Object.entries(check).map(([k, v]: [string, any]) => <span key={k}><b className="capitalize">{k}</b>: <span className={v.ok === false || v.state === "unreachable" ? "text-crit" : "text-good"}>{v.detail}</span></span>)}
        </div>
      )}
      <div className="grid grid-cols-1 md:grid-cols-2 2xl:grid-cols-3 gap-3 mb-3">
        {data.engines.map((e: any) => (
          <Card key={e.id} title={e.name} right={<EngineChip state={e.state} />}>
            <div className="px-4 py-3"><Rows rows={Object.entries(e.rows) as [string, string][]} /></div>
            <div className="px-4 py-2.5 border-t border-line flex items-center gap-3">
              <span className="text-[11.5px] text-faint flex-1">{e.foot}</span>
              <button className="btn" onClick={ACTIONS[e.id][1]}>{ACTIONS[e.id][0]}</button>
            </div>
          </Card>
        ))}
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-[360px_1fr_360px] gap-3">
        <Card title="Evaluate the engines">
          <div className="p-4 space-y-3 text-[13px]">
            <p>Two checks, logged as one run in the <span className="mono">evaluation</span> experiment:</p>
            <ul className="list-disc pl-5 space-y-1 text-muted">
              <li><b className="text-ink">Engine vs reviewers</b> — precision of the engine's proposals against the standing human decisions.</li>
              <li><b className="text-ink">HippoRAG vs dense</b> — each memory queried by its rationale; recall@5 and MRR for both retrievers.</li>
            </ul>
            <button className="btn btn-primary w-full" disabled={!!busy} onClick={evaluate}>{busy === "eval" ? "Running…" : "Run evaluation"}</button>
          </div>
        </Card>
        <Card title="Recent evaluation runs" sub="MLflow · trivora-evaluation">
          <table className="w-full text-[13px]">
            <thead><tr><th className="th">Run</th><th className="th">Started</th><th className="th">Precision</th><th className="th">HippoRAG R@5</th><th className="th">Dense R@5</th><th className="th">MRR h/d</th><th className="th">Status</th></tr></thead>
            <tbody>{(runs.data?.runs ?? []).map((r: any) => (
              <tr key={r.id} className="hover:bg-[#fafaf8] cursor-pointer" onClick={() => nav(`flow/${r.id}`)}>
                <td className="td mono">{r.id.slice(0, 6)}</td><td className="td whitespace-nowrap">{fmtDate(r.started_at, true)}</td>
                <td className="td mono">{r.metrics.engine_precision?.toFixed(3) ?? "—"}</td><td className="td mono">{r.metrics.hipporag_recall_at_5?.toFixed(3) ?? "—"}</td>
                <td className="td mono">{r.metrics.dense_recall_at_5?.toFixed(3) ?? "—"}</td><td className="td mono">{r.metrics.hipporag_mrr?.toFixed(2)}/{r.metrics.dense_mrr?.toFixed(2)}</td>
                <td className="td"><StepChip status={r.status} /></td>
              </tr>))}</tbody>
          </table>
        </Card>
        <Card title="Precision by trigger" sub={latest ? `run ${latest.id.slice(0, 6)}` : ""}>
          <div className="px-4 py-3 space-y-2">
            {latest ? Object.entries(latest.metrics).filter(([k]) => k.startsWith("precision.")).map(([k, v]) => (
              <div key={k} className="flex items-center gap-2 text-[13px]"><span className="w-28 capitalize">{k.slice(10).replace("_", " ")}</span><div className="flex-1 h-2.5 bg-[#f3f3f0]"><div className="h-full bg-navy" style={{ width: `${(v as number) * 100}%` }} /></div><span className="mono w-12 text-right">{(v as number).toFixed(2)}</span></div>
            )) : <div className="text-faint text-[13px]">Run an evaluation to see where the engine agrees with reviewers.</div>}
          </div>
        </Card>
      </div>
    </div>
  );
}
