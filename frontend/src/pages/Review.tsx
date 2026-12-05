import { Fragment, useEffect, useMemo, useState } from "react";
import { api } from "../api";
import type { PageProps } from "../App";
import { Card, Chip, cx, Empty, ErrorBox, fmtDate, LANG, Loading, PageHead, ScoreBar, Seg, StateChip, StatusChip, TypeChip, useAsync } from "../ui";

const TRIGGERS: Record<string, string> = { invalidate: "Constraint lifted", supersede: "Decision superseded", solves: "Problem solved", thin_evidence: "Thin evidence" };

export function Review({ user, nav, path, refreshChrome }: PageProps) {
  const [state, setState] = useState("open");
  const [view, setView] = useState<"cases" | "trail">("cases");
  const [q, setQ] = useState("");
  const trigger = path[0] === "filter" ? path[1] : "";
  const selectedId = path[0] && path[0] !== "filter" ? path[0] : "";
  const list = useAsync(() => api.get(`/api/review?state=${state}&q=${encodeURIComponent(q)}&trigger=${trigger}`), [state, q, trigger]);
  const cases = list.data?.cases ?? [];

  useEffect(() => {
    if (view === "cases" && !selectedId && cases.length) nav(`review/${cases[0].id}`);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cases, selectedId, view]);

  // Like sentra's bench: after a decision, move to the next case in the queue.
  const nextOf = (id: string) => {
    const i = cases.findIndex((x: any) => x.id === id);
    const rest = cases.filter((x: any) => x.id !== id);
    return rest.length ? rest[Math.min(Math.max(i, 0), rest.length - 1)].id : "";
  };
  const c = list.data?.counts ?? {};
  return (
    <div>
      <PageHead title="Review" sub={`${(c.open ?? 0) + (c.need_info ?? 0)} open · decisions are recorded under ${user.full_name}${trigger ? ` · filter: ${TRIGGERS[trigger]}` : ""}`}
        right={<>
          <select className="inp w-44" value={state} onChange={(e) => setState(e.target.value)}>
            <option value="open">Open ({(c.open ?? 0) + (c.need_info ?? 0)})</option>
            <option value="need_info">Needs info ({c.need_info ?? 0})</option>
            <option value="confirmed">Confirmed ({c.confirmed ?? 0})</option>
            <option value="rejected">Rejected ({c.rejected ?? 0})</option>
            <option value="closed">Closed · moot ({c.closed ?? 0})</option>
            <option value="all">All</option>
          </select>
          <Seg value={view} onChange={setView} options={[{ value: "cases", label: "Cases" }, { value: "trail", label: "Decision trail" }]} />
          <input className="inp w-60" placeholder="Search ref, space, memory" value={q} onChange={(e) => setQ(e.target.value)} />
          <button className="btn" onClick={() => { setQ(""); setState("open"); nav("review"); }}>Clear</button>
          <button className="btn" onClick={() => api.download("/api/review/trail/export", "trivora-decision-trail.csv")}>Export decision trail</button>
        </>} />
      {list.error && <ErrorBox error={list.error} />}
      {view === "trail" ? <Trail /> : (
        <div className="grid grid-cols-1 lg:grid-cols-[330px_1fr] gap-3 items-start">
          <Card className="lg:sticky lg:top-[100px]" bodyClass="max-h-[calc(100vh-190px)] overflow-auto">
            <div className="grid grid-cols-[1fr_76px_110px] text-[12.5px] text-muted border-b border-line px-3 py-2.5 sticky top-0 bg-white"><span>Ref</span><span>Score</span><span>Trigger</span></div>
            {list.loading && !list.data ? <Loading /> : cases.map((x: any) => (
              <button key={x.id} onClick={() => nav(`review/${x.id}`)}
                className={cx("w-full grid grid-cols-[1fr_76px_110px] items-center text-left px-3 py-2.5 border-b border-line", selectedId === x.id ? "bg-[#eaf0f8]" : "hover:bg-[#fafaf8]")}>
                <span className="mono text-[13px] leading-tight"><b className="font-semibold">{x.ref}</b><br /><span className="text-[12px]">{fmtDate(x.created_at)}</span></span>
                <ScoreBar value={x.score} />
                <span className="text-[12.5px] leading-tight">{x.trigger_label}{x.state === "need_info" && <><br /><span className="text-amber">needs info</span></>}</span>
              </button>
            ))}
            {list.data && !cases.length && <Empty>No cases here. The engine raises one whenever a new memory may change an older one.</Empty>}
          </Card>
          {selectedId ? <CaseView id={selectedId} user={user} nav={nav} nextId={nextOf(selectedId)} onDecided={() => { list.reload(); refreshChrome(); }} /> : <Card><Empty>Choose a case.</Empty></Card>}
        </div>
      )}
    </div>
  );
}

function MemoryPanel({ m, label }: { m: any; label: string }) {
  return (
    <div className="border border-line rounded-[3px] p-3 min-w-0">
      <div className="mono text-[11px] tracking-wider text-muted mb-1.5">{label}</div>
      <div className="flex flex-wrap gap-1.5 mb-2"><TypeChip type={m.memory_type} /><StatusChip status={m.status} />{!m.verified && <Chip tone="amber">Unverified</Chip>}</div>
      <div className="font-semibold text-[14px] mb-1">{m.summary}</div>
      <div className="text-[13.5px] text-[#3c3c38]">{m.rationale_or_constraint}</div>
      <div className="grid grid-cols-2 gap-2 mt-3 text-[12.5px]">
        <div><div className="text-faint">Space</div><div className="font-medium">{m.project_name}</div></div>
        <div><div className="text-faint">Pod</div><div className="font-medium">{m.team_name}</div></div>
        <div><div className="text-faint">Dated</div><div className="font-medium">{fmtDate(m.memory_date)}</div></div>
        <div><div className="text-faint">Source</div><div className="mono truncate" title={m.document?.title}>{m.document?.title}</div></div>
      </div>
    </div>
  );
}

function CaseView({ id, user, nav, nextId, onDecided }: { id: string; user: any; nav: (to: string) => void; nextId: string; onDecided: () => void }) {
  const { data, error, loading, setData } = useAsync(() => api.get(`/api/review/${id}`), [id]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ tone: "ok" | "err"; text: string } | null>(null);
  const [showOriginal, setShowOriginal] = useState(false);
  const doc = useAsync(() => (data?.source?.document_id ? api.get(`/api/documents/${data.source.document_id}`) : Promise.resolve(null)), [data?.source?.document_id]);
  useEffect(() => { setNote(""); setMsg(null); }, [id]);
  const canDecide = user.role === "analyst";
  const decided = data && ["confirmed", "rejected", "closed"].includes(data.state);

  const act = async (decision: string) => {
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.post(`/api/review/${id}/decide`, { decision, note });
      setData(r.case);
      setMsg({ tone: "ok", text: decision === "confirm" ? "Confirmed — the memory graph is updated and the decision is in the audit log." : decision === "reject" ? "Rejected — nothing in the graph changed." : "Marked as needing information." });
      onDecided();
      if (nextId) setTimeout(() => nav(`review/${nextId}`), 700);
    } catch (e: any) {
      setMsg({ tone: "err", text: e.message });
    } finally {
      setBusy(false);
    }
  };
  const undo = async () => {
    setBusy(true);
    try {
      const r = await api.post("/api/review/undo");
      setMsg({ tone: "ok", text: `Undid your last decision on ${r.case.ref}.` });
      if (r.case.id === id) setData(r.case);
      onDecided();
    } catch (e: any) {
      setMsg({ tone: "err", text: e.message });
    } finally {
      setBusy(false);
    }
  };

  // Keyboard decisions, as on sentra's bench: 1 confirm · 2 reject · 3 need more information.
  useEffect(() => {
    if (!canDecide || decided) return;
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (busy || e.ctrlKey || e.metaKey || e.altKey || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName)) return;
      if (e.key === "1") act("confirm");
      else if (e.key === "2") act("reject");
      else if (e.key === "3") { if (note.trim()) act("need_info"); else setMsg({ tone: "err", text: "Write what is needed in the note first, then press 3." }); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canDecide, decided, busy, note, id]);

  const explanation = useMemo(() => {
    if (!data) return "";
    if (data.kind === "memory") return `Recorded from “${data.source?.document?.title}” with confidence ${data.source?.confidence_score?.toFixed(2)}. Verify it says what the source says before founders rely on it.`;
    return data.reasoning;
  }, [data]);

  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Card><Loading /></Card>;
  const headline = data.kind === "memory" ? "VERIFY MEMORY" : "EVOLUTION PROPOSAL";
  const tone = data.trigger === "invalidate" ? "green" : data.trigger === "supersede" ? "amber" : data.trigger === "solves" ? "navy" : "grey";
  return (
    <section className="card flex flex-col min-w-0">
      <div className="px-4 pt-3 pb-3 border-b border-line flex flex-wrap items-start gap-3">
        <div className="flex-1 min-w-0">
          <h2 className="mono text-[19px] font-semibold">{data.ref}</h2>
          <div className="text-[13px] text-muted">{data.space}{data.target_space && data.target_space !== data.space ? ` → ${data.target_space}` : ""} · {data.trigger_label} · raised {fmtDate(data.created_at, true)}{data.run ? <span className="mono"> · run {data.run.id.slice(0, 8)}</span> : null}</div>
        </div>
        <Chip tone="dark" mono>ENGINE · {data.engine_said}</Chip>
        <Chip tone="dark" mono>{data.engine}</Chip>
        <StateChip state={data.state} />
      </div>
      <div className="p-4 space-y-3 overflow-auto">
        <div className={cx("border rounded-[3px] p-4", tone === "green" ? "border-[#b9e2c8] bg-[#f4fbf6] border-l-4 border-l-good" : tone === "amber" ? "border-[#f3d79b] bg-[#fffaf0] border-l-4 border-l-amber" : "border-[#c3d3e8] bg-[#f5f8fc] border-l-4 border-l-navy")}>
          <div className="flex items-center gap-2 mb-2"><span className="mono text-[11.5px] font-semibold tracking-wider">{headline}</span><Chip tone={tone === "grey" ? "amber" : tone}>{data.trigger_label}</Chip><span className="ml-auto text-[12.5px] text-muted">routed to a program analyst</span></div>
          <div className="text-[15.5px] font-semibold mb-2">{explanation}</div>
          <div className="grid grid-cols-[42px_170px_1fr] gap-y-1 text-[13px]">
            {data.factors.map((f: any, i: number) => (<Fragment key={i}><span className="mono text-muted">{f.weight}</span><b>{f.label}</b><span className="text-[#3c3c38]">{f.value}</span></Fragment>))}
          </div>
        </div>

        <div className="border border-line rounded-[3px] p-3">
          <div className="flex items-center mb-2"><span className="mono text-[11.5px] font-semibold tracking-wider">ENGINE ASSESSMENT — NOT A DECISION</span><span className="ml-auto text-[12.5px] text-muted">score {data.score} · {data.engine}</span></div>
          <div className={cx("grid gap-3", data.target ? "md:grid-cols-2" : "")}>
            {data.target && <MemoryPanel m={data.target} label="EARLIER MEMORY" />}
            {data.source && <MemoryPanel m={data.source} label={data.target ? "NEWER MEMORY" : "MEMORY"} />}
          </div>
          {data.target_edges?.length > 0 && <div className="text-[12.5px] text-muted mt-2">The earlier memory already has {data.target_edges.length} confirmed link(s).</div>}
        </div>

        {doc.data && (
          <div>
            <div className="flex items-center gap-3 mb-2">
              <b className="text-[15px]">Source text</b>
              <span className="mono text-[11.5px] px-2 py-1 bg-[#f0f0ec]">{showOriginal ? "ORIGINAL" : "ENGLISH"} · {(LANG[doc.data.original_language] ?? doc.data.original_language).toUpperCase()}</span>
              {doc.data.original_language !== "en" && <button className="btn ml-auto" onClick={() => setShowOriginal(!showOriginal)}>{showOriginal ? "Show English" : "Show the original"}</button>}
              <button className={cx("btn", doc.data.original_language === "en" && "ml-auto")} onClick={() => nav(`learn/article/${doc.data.id}`)}>Open article</button>
            </div>
            <div className="border border-line rounded-[3px] px-4 py-3 text-[14px] whitespace-pre-wrap max-h-48 overflow-auto bg-[#fcfcfa]">{showOriginal ? doc.data.raw_text : doc.data.translated_text}</div>
          </div>
        )}

        {data.history.length > 0 && (
          <div>
            <b className="text-[15px]">Decision history</b>
            <table className="w-full text-[13px] mt-1"><tbody>{data.history.map((h: any) => (
              <tr key={h.id} className={cx(!h.standing && "text-faint")}><td className="td mono whitespace-nowrap">{fmtDate(h.decided_at, true)}</td><td className="td">{h.decided_by}</td><td className="td font-medium">{h.decision.replace("_", " ")}</td><td className="td">{h.note}</td><td className="td">{h.standing ? "standing" : "superseded"}</td></tr>
            ))}</tbody></table>
          </div>
        )}
      </div>

      <div className="border-t border-line px-4 py-3 bg-white sticky bottom-0">
        <div className="flex items-center gap-2 mb-2">
          <span className="mono text-[11.5px] font-semibold tracking-wider">HUMAN DECISION</span>
          <span className="text-[12.5px] text-muted">{canDecide ? `recorded under ${user.full_name} (${user.role_label}) · written to the audit log` : "only program analysts record decisions"}</span>
          {canDecide && <button className="ml-auto text-[13px] hover:underline" disabled={busy} onClick={undo}>Undo the last decision</button>}
        </div>
        {msg && <div className={cx("text-[13px] mb-2", msg.tone === "ok" ? "text-good" : "text-crit")}>{msg.text}</div>}
        {canDecide && !decided && (
          <div className="flex flex-wrap items-center gap-2">
            <button className="btn btn-lg btn-danger" disabled={busy} onClick={() => act("confirm")}><kbd className="mono text-[11px] opacity-80 mr-1">1</kbd>▲ Confirm</button>
            <button className="btn btn-lg" disabled={busy} onClick={() => act("reject")}><kbd className="mono text-[11px] text-faint mr-1">2</kbd>Reject</button>
            <button className="btn btn-lg" disabled={busy || !note.trim()} onClick={() => act("need_info")} title={!note.trim() ? "Write what is needed first" : ""}><kbd className="mono text-[11px] text-faint mr-1">3</kbd>? Need more information</button>
            <input className="inp h-11 flex-1 min-w-[200px]" placeholder="Note (required for 'need more information')" value={note} onChange={(e) => setNote(e.target.value)} />
            <span className="text-[12px] text-muted max-w-[220px] text-right">Read both memories and the source first. Keys 1 · 2 · 3 decide; the bench then moves to the next case.</span>
          </div>
        )}
        {decided && <div className="text-[13px] text-muted">This case is {data.state}. Use “Undo the last decision” to reopen your own most recent decision.</div>}
      </div>
    </section>
  );
}

function Trail() {
  const [reviewer, setReviewer] = useState("");
  const [decision, setDecision] = useState("");
  const { data, error, loading } = useAsync(() => api.get(`/api/review/trail?reviewer=${reviewer}&decision=${decision}`), [reviewer, decision]);
  if (error) return <ErrorBox error={error} />;
  const reviewers = Array.from(new Set((data ?? []).map((d: any) => d.decided_by))) as string[];
  return (
    <Card title="Decision trail" sub="every decision recorded, standing or superseded" right={<div className="flex gap-2">
      <select className="inp" value={reviewer} onChange={(e) => setReviewer(e.target.value)}><option value="">All reviewers</option>{reviewers.map((r) => <option key={r}>{r}</option>)}</select>
      <select className="inp" value={decision} onChange={(e) => setDecision(e.target.value)}><option value="">All decisions</option><option value="confirm">Confirm</option><option value="reject">Reject</option><option value="need_info">Need info</option></select>
    </div>}>
      {loading && !data ? <Loading /> : (
        <table className="w-full text-[13px]">
          <thead><tr><th className="th">When</th><th className="th">Ref</th><th className="th">Trigger</th><th className="th">Space</th><th className="th">Memory</th><th className="th">Reviewer</th><th className="th">Engine said</th><th className="th">Decision</th><th className="th">Overturned</th><th className="th">Stands</th></tr></thead>
          <tbody>{data.map((d: any) => (
            <tr key={d.id}><td className="td mono whitespace-nowrap">{fmtDate(d.decided_at, true)}</td><td className="td mono">{d.ref}</td><td className="td">{d.trigger_label}</td><td className="td">{d.space}</td>
              <td className="td max-w-[320px]">{d.title}</td><td className="td">{d.decided_by}</td><td className="td mono text-[12px]">{d.engine_said}</td>
              <td className="td"><StateChip state={d.decision === "confirm" ? "confirmed" : d.decision === "reject" ? "rejected" : "need_info"} /></td>
              <td className="td">{d.overturned ? "yes" : "no"}</td><td className="td">{d.standing ? "yes" : "superseded"}</td></tr>
          ))}</tbody>
        </table>
      )}
      {data && !data.length && <Empty>No decisions recorded yet.</Empty>}
    </Card>
  );
}
