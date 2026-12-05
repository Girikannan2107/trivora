import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import type { PageProps } from "../App";
import { Card, Chip, cx, Empty, ErrorBox, fmtDate, LANG, Loading, PageHead, StepChip, Tabs, TypeChip, useAsync } from "../ui";

const STAGES = [
  ["Upload", "1. Upload"], ["Parse / OCR", "2. Parse / OCR"], ["Translate", "3. Translate"],
  ["Extract", "4. Extract"], ["Index (HippoRAG)", "5. Index"], ["Review", "6. Review"],
] as const;

type Queued = { file?: File; name: string; status: "queued" | "processing" | "done" | "failed"; message?: string; docId?: string };

export function Ingest({ nav, refreshChrome }: PageProps) {
  const docs = useAsync(() => api.get("/api/documents"), []);
  const engines = useAsync(() => api.get("/api/meta"), []);
  const spaces = useAsync(() => api.get("/api/learn/spaces"), []);
  const [mode, setMode] = useState("upload");
  const [queue, setQueue] = useState<Queued[]>([]);
  const [form, setForm] = useState({ project_name: "", team_name: "", author: "", doc_date: new Date().toISOString().slice(0, 10), title: "", content: "", source_type: "text" });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const [drag, setDrag] = useState(false);

  useEffect(() => {
    if (!selected && docs.data?.documents?.length) setSelected(docs.data.documents[0].id);
  }, [docs.data, selected]);

  const pods = Array.from(new Set((spaces.data ?? []).flatMap((s: any) => s.pods))) as string[];
  const ready = form.project_name.trim().length >= 2 && form.team_name.trim().length >= 2;

  const addFiles = (files: FileList | null) => {
    if (!files) return;
    setQueue((q) => [...q, ...Array.from(files).map((f) => ({ file: f, name: f.name, status: "queued" as const }))]);
  };

  const process = async () => {
    setBusy(true);
    setError("");
    const items = [...queue];
    for (let i = 0; i < items.length; i++) {
      if (items[i].status !== "queued") continue;
      items[i] = { ...items[i], status: "processing" };
      setQueue([...items]);
      try {
        const fd = new FormData();
        fd.append("file", items[i].file!);
        fd.append("project_name", form.project_name);
        fd.append("team_name", form.team_name);
        fd.append("author", form.author || "Program Team");
        if (form.doc_date) fd.append("doc_date", new Date(form.doc_date + "T10:00:00Z").toISOString());
        const r = await api.form("/api/ingest", fd);
        items[i] = { ...items[i], status: "done", docId: r.document.id, message: `${r.memories.length} memories · ${r.proposals.length} to review` };
        setSelected(r.document.id);
      } catch (e: any) {
        items[i] = { ...items[i], status: "failed", message: e.message };
      }
      setQueue([...items]);
    }
    setBusy(false);
    docs.reload();
    refreshChrome();
  };

  const submitText = async () => {
    setBusy(true);
    setError("");
    try {
      const r = await api.post("/api/ingest/text", {
        title: form.title, content: form.content, source_type: form.source_type, project_name: form.project_name,
        team_name: form.team_name, author: form.author || "Program Team",
        doc_date: form.doc_date ? new Date(form.doc_date + "T10:00:00Z").toISOString() : undefined,
      });
      setSelected(r.document.id);
      setForm({ ...form, title: "", content: "" });
      docs.reload();
      refreshChrome();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  const sc = docs.data?.stage_counts ?? {};
  const n = (k: string) => sc[k] ?? 0;
  const strip: Record<string, string> = {
    "Upload": `${n("Upload:completed")} received`,
    "Parse / OCR": `${n("Parse / OCR:completed") + n("Parse / OCR:skipped")} parsed · ${n("Parse / OCR:unavailable") + n("Parse / OCR:failed")} failed`,
    "Translate": `${n("Translate:completed") + n("Translate:stubbed")} translated · ${n("Translate:skipped")} English`,
    "Extract": `${(docs.data?.documents ?? []).reduce((a: number, d: any) => a + d.memories, 0)} memories`,
    "Index (HippoRAG)": `${n("Index (HippoRAG):completed")} indexed`,
    "Review": `${(docs.data?.documents ?? []).filter((d: any) => d.stage === "Review").length} awaiting a person`,
  };
  const meta = engines.data;

  return (
    <div>
      <PageHead title="Ingest" sub="Pitch notes, mentor reviews, postmortems and transcripts in · memories out"
        right={meta && <span className="text-[13px] text-muted">Extractor: {meta.llm.label} · Store: {meta.database.split(" ·")[0]}</span>} />
      <div className="card grid grid-cols-2 md:grid-cols-6 mb-3">
        {STAGES.map(([k, label], i) => (
          <div key={k} className={cx("px-4 py-3", i > 0 && "border-l border-line")}>
            <div className="text-[12px] text-muted">{label}</div>
            <div className="mono text-[14px] font-semibold mt-1">{strip[k]}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-[340px_1fr] gap-3">
        <Card>
          <Tabs value={mode} onChange={setMode} options={[{ value: "upload", label: "Upload files" }, { value: "paste", label: "Paste text" }]} />
          <div className="p-3 space-y-3">
            {mode === "upload" ? (
              <div className={cx("border-2 border-dashed rounded-[3px] px-4 py-6 text-center", drag ? "border-navy bg-[#f2f6fb]" : "border-line2")}
                onDragOver={(e) => { e.preventDefault(); setDrag(true); }} onDragLeave={() => setDrag(false)}
                onDrop={(e) => { e.preventDefault(); setDrag(false); addFiles(e.dataTransfer.files); }}>
                <div className="text-[14px]">Drop files here</div>
                <div className="text-[12px] text-faint mt-1">PDF · PPTX · TXT · MD · CSV · PNG · JPG<br />up to 4 MB each</div>
                <button className="btn mt-3" onClick={() => fileRef.current?.click()}>Choose files…</button>
                <input ref={fileRef} type="file" multiple hidden accept=".pdf,.pptx,.txt,.md,.csv,.png,.jpg,.jpeg" onChange={(e) => { addFiles(e.target.files); e.target.value = ""; }} />
              </div>
            ) : (
              <>
                <div><div className="lbl mb-1">Title</div><input className="inp w-full" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} placeholder="Cohort-05 LendLite mentor review" /></div>
                <div><div className="lbl mb-1">Kind</div>
                  <select className="inp w-full" value={form.source_type} onChange={(e) => setForm({ ...form, source_type: e.target.value })}>
                    <option value="text">Note / document</option><option value="transcript">Meeting transcript</option><option value="pdf">Pitch deck text</option>
                  </select></div>
                <div><div className="lbl mb-1">Text (any Indian language or code-switched)</div>
                  <textarea className="inp w-full h-36 py-2 leading-snug" value={form.content} onChange={(e) => setForm({ ...form, content: e.target.value })}
                    placeholder="Decision: … because …  Rejected … due to …" /></div>
              </>
            )}
            <div className="grid grid-cols-2 gap-2">
              <div className="col-span-2"><div className="lbl mb-1">Space (startup / venture)</div>
                <input className="inp w-full" list="spaces" value={form.project_name} onChange={(e) => setForm({ ...form, project_name: e.target.value })} placeholder="e.g. FinSetu-UPI" />
                <datalist id="spaces">{(spaces.data ?? []).map((s: any) => <option key={s.name} value={s.name} />)}</datalist></div>
              <div className="col-span-2"><div className="lbl mb-1">Mentor pod / track</div>
                <input className="inp w-full" list="pods" value={form.team_name} onChange={(e) => setForm({ ...form, team_name: e.target.value })} placeholder="e.g. FinTech & Regulatory Pod" />
                <datalist id="pods">{pods.map((p) => <option key={p} value={p} />)}</datalist></div>
              <div><div className="lbl mb-1">Author</div><input className="inp w-full" value={form.author} onChange={(e) => setForm({ ...form, author: e.target.value })} /></div>
              <div><div className="lbl mb-1">Dated</div><input type="date" className="inp w-full" value={form.doc_date} onChange={(e) => setForm({ ...form, doc_date: e.target.value })} /></div>
            </div>
            {mode === "upload" && queue.length > 0 && (
              <div className="border border-line rounded-[3px] divide-y divide-line max-h-48 overflow-auto">
                {queue.map((q, i) => (
                  <div key={i} className="px-2.5 py-1.5 text-[12.5px] flex items-start gap-2">
                    <span className="mono flex-1 truncate" title={q.name}>{q.name}</span>
                    <Chip tone={q.status === "done" ? "green" : q.status === "failed" ? "red" : q.status === "processing" ? "blue" : "grey"}>{q.status}</Chip>
                    {q.message && <div className="basis-full text-[11.5px] text-muted">{q.message}</div>}
                  </div>
                ))}
              </div>
            )}
            {error && <div className="text-[12.5px] text-crit">{error}</div>}
            {mode === "upload" ? (
              <button className="btn btn-primary w-full" disabled={busy || !ready || !queue.some((q) => q.status === "queued")} onClick={process}>{busy ? "Processing…" : "Start processing"}</button>
            ) : (
              <button className="btn btn-primary w-full" disabled={busy || !ready || form.title.length < 3 || form.content.length < 20} onClick={submitText}>{busy ? "Processing…" : "Analyse text"}</button>
            )}
            {mode === "upload" && <button className="btn w-full" onClick={() => setQueue([])} disabled={busy}>Clear list</button>}
            {!ready && <div className="text-[11.5px] text-faint">Name the space and the mentor pod first — every memory carries its provenance (rule R2).</div>}
            <div className="text-[11.5px] text-faint">Originals are kept as the record. Translation is only for reading and extraction. Nothing the engine proposes changes memory until a person confirms it in Review.</div>
          </div>
        </Card>

        <div className="space-y-3 min-w-0">
          <Card title="Documents" sub={`${docs.data?.documents?.length ?? 0} items`}
            right={<div className="flex gap-2"><Chip tone="blue">{(docs.data?.documents ?? []).filter((d: any) => d.stage === "Review").length} in review</Chip><Chip tone="red">✕ {(docs.data?.documents ?? []).filter((d: any) => d.stage === "Failed").length} failed</Chip></div>}>
            {docs.error && <ErrorBox error={docs.error} />}
            {docs.loading && !docs.data ? <Loading /> : (
              <div className="overflow-auto max-h-[330px]">
                <table className="w-full text-[13px]">
                  <thead className="sticky top-0 bg-white"><tr><th className="th">File / source</th><th className="th">Space</th><th className="th">Type</th><th className="th">Language</th><th className="th">Parse</th><th className="th">Stage</th><th className="th">Result</th></tr></thead>
                  <tbody>
                    {docs.data.documents.map((d: any) => (
                      <tr key={d.id} onClick={() => setSelected(d.id)} className={cx("cursor-pointer", selected === d.id ? "bg-[#eef3fa]" : "hover:bg-[#fafaf8]")}>
                        <td className="td mono max-w-[300px] truncate" title={d.title}>{d.filename || d.title}</td>
                        <td className="td whitespace-nowrap">{d.project_name}</td>
                        <td className="td uppercase mono text-[12px]">{d.source_type}</td>
                        <td className="td whitespace-nowrap">{LANG[d.original_language] ?? d.original_language}</td>
                        <td className="td mono text-[12px]">{d.ocr ?? "—"}</td>
                        <td className="td">{d.stage === "Review" ? "Review" : d.stage}</td>
                        <td className="td whitespace-nowrap">{d.run_status === "FAILED" ? <StepChip status="failed" /> : <><StepChip status="completed" /> <span className="text-muted text-[12px]">{d.memories} memories</span></>}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {!docs.data.documents.length && <Empty>No documents yet.</Empty>}
              </div>
            )}
          </Card>
          {selected && <DocPane id={selected} nav={nav} />}
        </div>
      </div>
    </div>
  );
}

function DocPane({ id, nav }: { id: string; nav: (to: string) => void }) {
  const { data, error, loading } = useAsync(() => api.get(`/api/documents/${id}`), [id]);
  const [tab, setTab] = useState("text");
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Card><Loading /></Card>;
  const translated = data.original_language !== "en";
  return (
    <Card>
      <div className="flex items-center justify-between pr-4">
        <Tabs value={tab} onChange={setTab} options={[
          { value: "text", label: "Extracted text" }, { value: "source", label: "Source" },
          { value: "memories", label: `Memories (${data.memories.length})` }, { value: "log", label: "Processing log" },
        ]} />
        <button className="mono text-[13px] font-semibold link truncate max-w-[45%]" onClick={() => nav(`learn/article/${id}`)}>{data.title}</button>
      </div>
      {tab === "text" && (
        <div>
          <div className="mono text-[12px] text-muted px-4 py-2 border-b border-line bg-[#fafaf8]">
            {(LANG[data.original_language] ?? data.original_language).toUpperCase()} · {translated ? "translated for reading — the original stays the record" : "as written"}
          </div>
          <div className="px-4 py-3 text-[14px] whitespace-pre-wrap max-h-[300px] overflow-auto">{data.translated_text}</div>
        </div>
      )}
      {tab === "source" && <div className="px-4 py-3 text-[14px] whitespace-pre-wrap max-h-[340px] overflow-auto">{data.raw_text}</div>}
      {tab === "memories" && (
        <div className="divide-y divide-line">
          {data.memories.map((m: any) => (
            <div key={m.id} className="px-4 py-2.5">
              <div className="flex items-center gap-2 mb-1"><TypeChip type={m.memory_type} />{!m.verified && <Chip tone="amber">Unverified</Chip>}<span className="mono text-[11.5px] text-faint ml-auto">confidence {m.confidence_score.toFixed(2)}</span></div>
              <div className="font-medium text-[13.5px]">{m.summary}</div>
              <div className="text-[13px] text-muted">{m.rationale_or_constraint}</div>
              {m.phrases?.length > 0 && <div className="mt-1 flex flex-wrap gap-1">{m.phrases.map((p: string) => <span key={p} className="mono text-[11px] bg-[#f3f3f0] px-1.5 rounded">{p}</span>)}</div>}
            </div>
          ))}
          {!data.memories.length && <Empty>No memory passed the ruleset for this document.</Empty>}
        </div>
      )}
      {tab === "log" && (
        <div className="px-2 py-2">
          {data.run ? (
            <table className="w-full text-[13px]">
              <thead><tr><th className="th w-8">#</th><th className="th">Step</th><th className="th">Status</th><th className="th">ms</th><th className="th">Detail</th></tr></thead>
              <tbody>{data.run.steps.map((s: any) => (
                <tr key={s.index}><td className="td mono">{s.index}</td><td className="td whitespace-nowrap font-medium">{s.name}</td><td className="td"><StepChip status={s.status} /></td><td className="td mono">{s.duration_ms}</td><td className="td text-muted">{s.detail}</td></tr>
              ))}</tbody>
            </table>
          ) : <Empty>No run recorded.</Empty>}
          {data.run && <div className="mono text-[11.5px] text-faint px-3 py-2">run {data.run.id.slice(0, 8)} · {fmtDate(data.run.started_at, true)} · {data.run.duration_ms} ms · MLflow: {data.run.mlflow_status || "local"}</div>}
        </div>
      )}
    </Card>
  );
}
