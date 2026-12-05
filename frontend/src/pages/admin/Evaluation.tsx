import { useState } from "react";
import { ClipboardCheck } from "lucide-react";
import { api } from "../../api";
import { Card, Chip, Empty, ErrorBox, fmtDate, Notice, PageHead, Stat, useAsync } from "../../ui";

const pct = (v: number) => `${Math.round(v * 100)}%`;

export function Evaluation() {
  const history = useAsync(() => api.get("/api/admin/evaluations"), []);
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const run = async () => { setBusy(true); setError(""); try { setRes(await api.post("/api/admin/evaluate")); history.reload(); } catch (e: any) { setError(e.message); } finally { setBusy(false); } };
  return (
    <>
      <PageHead title="Evaluation" icon={<ClipboardCheck size={20} />} sub="Answers, citations, hybrid vs vector-only retrieval, discovery, memory links and a full leak test — on the SAMPLE set."
        right={<button className="btn btn-primary" onClick={run} disabled={busy}>{busy ? "Running (about a minute)…" : "Run evaluation"}</button>} />
      {error && <ErrorBox error={error} />}
      {res && (
        <>
          {res.leaks.passed ? <Notice tone="green" className="mb-4">Leak test passed: {res.leaks.checks} checks across {res.leaks.users} users, no hidden document reached anyone.</Notice>
            : <Notice tone="red" className="mb-4"><b>Leaks found:</b> {res.leaks.leaks.join("; ")}</Notice>}
          <div className="grid md:grid-cols-4 gap-3 mb-4">
            <Stat label="Evidence decision (held-out)" value={pct(res.answers.held_out.evidence_decision_accuracy)} sub={`tune ${pct(res.answers.tune.evidence_decision_accuracy)}`} />
            <Stat label="Key fact in answer (held-out)" value={pct(res.answers.held_out.key_fact_rate)} sub={`vector-only ${pct(res.baseline.held_out.key_fact_rate)}`} tone="good" />
            <Stat label="Recall@5 hybrid" value={pct(res.retrieval.hybrid)} sub={`vector-only ${pct(res.retrieval.vector_only)}`} />
            <Stat label="Discovery cases right" value={`${res.discovery.passed}/${res.discovery.cases}`} sub={`look-alikes rejected ${pct(res.discovery.look_alikes_rejected)}`} tone="warn" />
          </div>
          <Card title="Per question" className="mb-4">
            <table className="w-full text-[13px]"><thead><tr><th className="th">Id</th><th className="th">As</th><th className="th">Question</th><th className="th">Evidence</th><th className="th">Source</th><th className="th">Key fact</th></tr></thead>
              <tbody>{res.answers.rows.map((q: any) => (
                <tr key={q.id}><td className="td mono">{q.id}<div className="text-[11px] text-faint">{q.split}</div></td><td className="td">{q.as}</td><td className="td">{q.question}</td>
                  <td className="td">{q.evidence_ok ? <Chip tone="green">ok</Chip> : <Chip tone="red">miss</Chip>}</td>
                  <td className="td">{q.retrieved_ok == null ? "—" : q.retrieved_ok ? <Chip tone="green">found</Chip> : <Chip tone="red">miss</Chip>}</td>
                  <td className="td">{q.must_include_ok == null ? "—" : q.must_include_ok ? <Chip tone="green">yes</Chip> : <Chip tone="red">no</Chip>}</td></tr>
              ))}</tbody></table>
          </Card>
          <Card title="Organisational memory"><div className="p-5 text-[13.5px] space-y-1">
            <div>Supersede: {res.memory.supersede.found}/{res.memory.supersede.expected} found, precision {pct(res.memory.supersede.precision)}</div>
            <div>Contradiction: {res.memory.contradiction.found}/{res.memory.contradiction.expected} found, precision {pct(res.memory.contradiction.precision)}</div>
            <div>Cemetery reason category right: {res.memory.cemetery.correct_reason}/{res.memory.cemetery.expected}</div>
          </div></Card>
        </>
      )}
      <Card title="Earlier evaluation runs" className="mt-4">
        {history.data?.length ? (
          <table className="w-full text-[13px]">
            <thead><tr><th className="th">Started</th><th className="th">By</th><th className="th">Leaks</th><th className="th">Recall@5 hybrid</th><th className="th">Recall@5 vector only</th><th className="th">Status</th></tr></thead>
            <tbody>{history.data.map((r: any) => (
              <tr key={r.id}><td className="td whitespace-nowrap">{fmtDate(r.started_at, true)}</td><td className="td">{r.user}</td>
                <td className="td mono">{r.metrics.leaks ?? "—"}</td><td className="td mono">{r.metrics["recall@5.hybrid"] ?? "—"}</td><td className="td mono">{r.metrics["recall@5.vector_only"] ?? "—"}</td><td className="td">{r.status}</td></tr>
            ))}</tbody>
          </table>
        ) : <Empty icon={<ClipboardCheck size={18} />}>No evaluation runs yet. Press Run evaluation to score the SAMPLE set.</Empty>}
      </Card>
    </>
  );
}
