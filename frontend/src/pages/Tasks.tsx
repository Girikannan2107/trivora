import { ListChecks, RefreshCw, TriangleAlert } from "lucide-react";
import { useEffect, useState } from "react";
import { api, untilProcessed } from "../api";
import { useNav } from "../App";
import { Card, cx, Empty, ErrorBox, fmtDate, Loading, Notice, PageHead, PageActive, StageChip, Stat, useAsync, VisChip } from "../ui";
import { useContext } from "react";

/* The processing queue: documents waiting, running, stuck or failed, with each step of their run. */
export function Tasks() {
  const { go } = useNav();
  const active = useContext(PageActive);
  const { data, error, loading, reload } = useAsync(() => api.get("/api/tasks"), []);
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState("");
  const open = data ? data.counts.Queued + data.counts.Processing : 0;
  useEffect(() => {
    if (!active || !open) return;
    const t = window.setInterval(reload, 3000);  // live while something runs
    return () => window.clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, open]);
  const retry = async (id: string) => {
    setBusy(id); setMsg("");
    try { await untilProcessed(await api.post(`/api/documents/${id}/reprocess`), () => reload()); reload(); } catch (e: any) { setMsg(e.message); } finally { setBusy(null); }
  };
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  const c = data.counts;
  return (
    <>
      <PageHead title="Task Queue" icon={<ListChecks size={20} />} sub="Documents being processed, and any that need attention"
        right={<button className="btn" onClick={reload}><RefreshCw size={15} />Refresh</button>} />
      <div className="grid grid-cols-2 lg:grid-cols-5 gap-3 mb-4">
        <Stat label="Queued" value={c.Queued} /><Stat label="Processing" value={c.Processing} tone="brand" />
        <Stat label="Stuck" value={data.stuck} tone={data.stuck ? "warn" : "good"} sub={`no progress for ${data.stuck_after_s / 60} min`} />
        <Stat label="Failed" value={c.Failed} tone={c.Failed ? "crit" : "good"} /><Stat label="Ready" value={c.Ready} tone="good" />
      </div>
      {msg && <Notice tone="red" className="mb-3">{msg}</Notice>}
      <Card title="Needs attention" sub="Queued, running, stuck and failed documents">
        {!data.items.length ? <Empty icon={<ListChecks size={18} />}>Nothing is waiting. Every document is ready.</Empty> : (
          <ul className="divide-y divide-line">{data.items.map((d: any) => (
            <li key={d.id} className="px-5 py-3">
              <div className="flex flex-wrap items-center gap-2">
                <StageChip stage={d.stage} />{d.stuck && <span className="chip bg-warnbg text-warn"><TriangleAlert size={12} />stuck</span>}
                <button className="font-medium text-[13.5px] hover:text-brand truncate max-w-[480px]" onClick={() => go(`/library?doc=${d.id}`)}>{d.title}</button>
                <VisChip v={d.visibility} /><span className="text-[12px] text-muted">{d.startup ?? "Hub"} · {d.owner} · {fmtDate(d.created_at, true)}</span>
                <button className="btn btn-sm ml-auto" disabled={busy === d.id} onClick={() => retry(d.id)}><RefreshCw size={13} />{busy === d.id ? "Retrying…" : "Retry"}</button>
              </div>
              {d.error && <div className="text-[12.5px] text-crit mt-1">{d.error}</div>}
              {!!d.steps.length && (
                <ol className="flex flex-wrap gap-1.5 mt-2">{d.steps.map((s: any) => (
                  <li key={s.index} className={cx("rounded-[4px] border px-2 py-0.5 text-[11.5px]", s.status === "failed" ? "border-crit/40 bg-critbg" : s.status === "running" ? "border-brand/40 bg-lav" : "border-line")} title={s.detail}>
                    {s.name} <span className="mono text-faint">{s.duration_ms} ms</span></li>))}</ol>
              )}
            </li>))}</ul>
        )}
      </Card>
      <Card title="Recently finished" className="mt-4">
        <ul className="divide-y divide-line">{data.recent.map((d: any) => (
          <li key={d.id} className="px-5 py-2 flex items-center gap-3 text-[13px]">
            <button className="flex-1 text-left truncate hover:text-brand" onClick={() => go(`/library?doc=${d.id}`)}>{d.title}</button>
            <span className="mono text-faint text-[12px]">{d.duration_ms ?? "—"} ms</span><span className="text-[12px] text-muted">{fmtDate(d.created_at, true)}</span>
          </li>))}</ul>
      </Card>
    </>
  );
}
