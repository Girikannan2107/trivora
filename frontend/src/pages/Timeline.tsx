import { useState, useEffect } from "react";
import { ArrowRight, CalendarClock, GitMerge, History, Scale } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { Card, Chip, cx, Drawer, Empty, ErrorBox, fmtDate, KindChip, KIND, Loading, Notice, PageHead, StatusChip, useAsync } from "../ui";

export function Timeline() {
  const { query, go, user } = useNav();
  const [startup, setStartup] = useState(query.get("startup") || "");
  const qStartup = query.get("startup");
  useEffect(() => { if (qStartup !== null) setStartup(qStartup); }, [qStartup]);
  const [kind, setKind] = useState("");
  const [asOf, setAsOf] = useState("");
  const startups = useAsync(() => api.get("/api/startups"), []);
  const { data, error, loading } = useAsync(() => api.get(`/api/memory/timeline?startup=${encodeURIComponent(startup)}&kind=${kind}&as_of=${asOf}`), [startup, kind, asOf]);
  const contra = useAsync(() => api.get("/api/memory/contradictions"), []);
  const memoryId = query.get("memory");

  const byMonth: Record<string, any[]> = {};
  for (const m of data?.items ?? []) (byMonth[(m.valid_from || "unknown").slice(0, 7)] ||= []).push(m);
  const months = Object.keys(byMonth).sort().reverse();

  return (
    <>
      <PageHead title="Decision Timeline" icon={<History size={20} />}
        sub="Every decision, problem, fix and change in time order — with what replaced what, and what the hub believed on any date." />
      <div className="flex flex-wrap items-center gap-2 mb-4">
        <select className="inp" value={startup} onChange={(e) => setStartup(e.target.value)} aria-label="Startup">
          <option value="">All startups</option>{startups.data?.map((s: any) => <option key={s.id} value={s.name}>{s.name}</option>)}<option value="__hub__">Hub-wide</option>
        </select>
        <select className="inp" value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Kind">
          <option value="">Every kind</option>{Object.entries(KIND).map(([k, [, l]]) => <option key={k} value={k}>{l}</option>)}
        </select>
        <label className="flex items-center gap-2 text-[13px] text-muted ml-auto"><CalendarClock size={16} />What did we believe on
          <input type="date" className="inp" value={asOf} onChange={(e) => setAsOf(e.target.value)} />
          {asOf && <button className="link" onClick={() => setAsOf("")}>clear</button>}</label>
      </div>
      {asOf && <Notice className="mb-4">Showing the memory as of <b>{fmtDate(asOf)}</b>: later records are hidden and decisions superseded after that date show as current.</Notice>}

      {!!contra.data?.filter((c: any) => !c.resolved).length && (
        <Card title={<span className="flex items-center gap-2"><Scale size={16} className="text-crit" />Contested facts</span>} className="mb-4">
          {contra.data.filter((c: any) => !c.resolved).map((c: any) => (
            <div key={c.edge.id} className="p-4 border-b border-line last:border-0">
              <div className="text-[12.5px] text-muted mb-2">{c.edge.reasoning}</div>
              <div className="grid md:grid-cols-2 gap-3">
                {[c.older, c.newer].map((m: any) => (
                  <div key={m.id} className="rounded-lg border border-line p-3">
                    <div className="text-[12px] text-faint mb-1">{m.document?.title} · {fmtDate(m.valid_from)}</div>
                    <div className="text-[13.5px]">{m.statement}</div>
                    {(user.role === "manager" || user.role === "admin") && (
                      <button className="btn btn-sm mt-2" onClick={() => api.post(`/api/memory/contradictions/${c.edge.id}/resolve`, { keep_id: m.id }).then(() => { contra.reload(); go("/timeline"); })}>Keep this one</button>
                    )}
                  </div>
                ))}
              </div>
            </div>
          ))}
        </Card>
      )}

      {error && <ErrorBox error={error} />}
      {loading && !data ? <Loading /> : (
        <div className="relative">
          {months.map((mo) => (
            <div key={mo} className="mb-6">
              <div className="sticky top-0 z-10 bg-page py-1 text-[12px] uppercase tracking-wider font-semibold text-faint">{mo === "unknown" ? "Date unknown" : fmtDate(mo)}</div>
              <div className="border-l-2 border-line ml-2 pl-5 space-y-3 mt-2">
                {byMonth[mo].map((m) => {
                  const st = asOf ? m.status_as_of : m.status;
                  return (
                    <div key={m.id} className={cx("card p-4 relative", st === "superseded" && "opacity-75")}>
                      <span className={cx("absolute -left-[29px] top-5 w-3.5 h-3.5 rounded-full border-2 border-white", st === "superseded" ? "bg-warn" : st === "contested" ? "bg-crit" : "bg-brand")} />
                      <div className="flex flex-wrap items-center gap-2 mb-1"><KindChip kind={m.kind} /><StatusChip status={st} />
                        <span className="text-[12px] text-faint">{m.startup ?? "Hub"} · {fmtDate(m.valid_from)} · {m.document?.title}</span>
                        {m.kind === "decision" && (m.links_in.length + m.links_out.length > 0) && <button className="link text-[12.5px] ml-auto" onClick={() => go(`/timeline?memory=${m.id}`)}>history →</button>}</div>
                      <div className={cx("text-[14px]", st === "superseded" && "line-through decoration-warn/60")}>{m.statement}</div>
                      {m.why && <div className="text-[12.5px] text-muted mt-1">Why: {m.why}</div>}
                      {m.links_in.filter((e: any) => e.relation === "supersedes").map((e: any) => <div key={e.id} className="text-[12.5px] text-warn mt-1"><GitMerge size={13} className="inline" /> Replaced by a later decision — {e.reasoning}</div>)}
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
          {!months.length && <Card><Empty>No records for this filter.</Empty></Card>}
        </div>
      )}
      {memoryId && <HistoryDrawer id={memoryId} onClose={() => go("/timeline")} />}
    </>
  );
}

function HistoryDrawer({ id, onClose }: { id: string; onClose: () => void }) {
  const { data, error, loading } = useAsync(() => api.get(`/api/memory/${id}/history`), [id]);
  return (
    <Drawer open onClose={onClose} title="How this decision evolved" width={620}>
      {error && <ErrorBox error={error} />}
      {loading && !data ? <Loading /> : (
        <ol className="space-y-3">
          {data?.map((m: any, i: number) => (
            <li key={m.id}>
              <div className="card p-4">
                <div className="flex items-center gap-2 mb-1"><Chip tone="brand">{i + 1}</Chip><StatusChip status={m.status} /><span className="text-[12px] text-faint">{fmtDate(m.valid_from)} · {m.document?.title}</span></div>
                <div className="text-[14px]">{m.statement}</div>
                {m.why && <div className="text-[12.5px] text-muted mt-1">Why: {m.why}</div>}
                {m.alternatives && <div className="text-[12.5px] text-muted">Alternatives: {m.alternatives}</div>}
                {m.who && m.who !== "unknown" && <div className="text-[12.5px] text-muted">Who: {m.who}</div>}
              </div>
              {i < data.length - 1 && <div className="flex justify-center py-1 text-faint"><ArrowRight size={16} className="rotate-90" /></div>}
            </li>
          ))}
        </ol>
      )}
    </Drawer>
  );
}
