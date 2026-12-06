import { useEffect, useState } from "react";
import { BookOpen, FileText, Pencil, RefreshCw, Trash2, Upload } from "lucide-react";
import { api, progressLabel, untilProcessed, type UploadProgress } from "../api";
import { useNav } from "../App";
import { ItemCard, RadarPanel } from "../features";
import { LANGUAGES } from "../i18n";
import { Card, Chip, Drawer, Empty, ErrorBox, fmtDate, KindChip, Loading, Modal, Notice, PageHead, StageChip, StatusChip, useAsync, VisChip, cx } from "../ui";

const VIS_HELP: Record<string, string> = {
  private: "Only you and the programme manager",
  shared: "Your startup's team, its mentors and the programme manager",
  programme: "Everyone in the incubation hub",
};

export function Library() {
  const { query, go } = useNav();
  const [startup, setStartup] = useState("");
  const [q, setQ] = useState("");
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/documents?startup=${encodeURIComponent(startup)}&q=${encodeURIComponent(q)}`), [startup, q]);
  const startups = useAsync(() => api.get("/api/startups"), []);
  const [upload, setUpload] = useState(query.get("upload") === "1");
  const wantsUpload = query.get("upload") === "1";
  useEffect(() => { if (wantsUpload) setUpload(true); }, [wantsUpload]);  // the tab stays open, so follow later links too
  const docId = query.get("doc");

  return (
    <>
      <PageHead title="Knowledge Library" icon={<BookOpen size={20} />} sub="Every document is parsed, chunked, read for decisions, problems, fixes and lessons, and indexed — within its visibility."
        right={<button className="btn btn-primary" onClick={() => setUpload(true)}><Upload size={16} />Add document</button>} />
      <div className="flex flex-wrap gap-2 mb-4">
        <input className="inp w-[280px]" placeholder="Filter by title…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Filter by title" />
        <select className="inp" value={startup} onChange={(e) => setStartup(e.target.value)} aria-label="Startup">
          <option value="">All startups</option>
          {startups.data?.map((s: any) => <option key={s.id} value={s.name}>{s.name}</option>)}
          <option value="__hub__">Hub-wide</option>
        </select>
      </div>
      {error && <ErrorBox error={error} />}
      <Card>
        {loading && !data ? <Loading /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-[13.5px]">
              <thead><tr><th className="th">Document</th><th className="th">Startup</th><th className="th">Date</th><th className="th">Visibility</th><th className="th">Chunks · units</th><th className="th">Stage</th></tr></thead>
              <tbody>
                {data?.items.map((d: any) => (
                  <tr key={d.id} className="hover:bg-slate-50 cursor-pointer" onClick={() => go(`/library?doc=${d.id}`)}>
                    <td className="td"><div className="flex items-center gap-2"><FileText size={15} className="text-faint shrink-0" /><span className="font-medium">{d.title}</span></div>
                      <div className="text-[12px] text-faint ml-6">{d.filename} · {d.template} · {d.author}</div></td>
                    <td className="td">{d.startup ?? <span className="text-muted">Hub</span>}</td>
                    <td className="td whitespace-nowrap">{fmtDate(d.doc_date)}</td>
                    <td className="td"><VisChip v={d.visibility} /></td>
                    <td className="td mono text-[12.5px]">{d.chunks} · {d.units}</td>
                    <td className="td"><StageChip stage={d.stage} />{d.sample && <Chip className="ml-1">SAMPLE</Chip>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!data?.items.length && <Empty>No documents match.</Empty>}
          </div>
        )}
      </Card>
      {upload && data && <UploadModal choices={data} onClose={() => { setUpload(false); go("/library"); }} onDone={(id) => { setUpload(false); reload(); go(`/library?doc=${id}`); }} />}
      {docId && <DocDrawer id={docId} onClose={() => go("/library")} onChanged={reload} />}
    </>
  );
}

function ClaimsReport({ id }: { id: string }) {
  const { data } = useAsync(() => api.get(`/api/layer/documents/${id}/report`), [id]);
  if (!data) return null;
  const e3 = data.existing_feature_output?.e3_conflict_check || [];
  return (
    <section>
      <h3 className="font-semibold text-[14px] mb-1">Claims, actions and supersessions ({data.items.length})</h3>
      <div className="text-[12.5px] text-muted mb-2">{data.summary}{e3.length ? ` · conflict check: ${e3.map((c: any) => `${c.kind} (${c.state})`).join(", ")}` : ""}</div>
      <div className="space-y-2">
        {data.items.map((it: any, i: number) => (
          <ItemCard key={i} it={it}><Chip tone={it.kind === "missed_action" ? "red" : it.kind === "action" ? "amber" : "brand"}>{String(it.kind).replace(/_/g, " ")}</Chip></ItemCard>
        ))}
      </div>
      {!!data.data?.bus_factor?.length && (
        <div className="mt-2 text-[12.5px]">{data.data.bus_factor.map((b: any) => <div key={b.unit_id}>Bus factor · <b>{b.unit}</b>: {b.bus_factor} ({b.risk})</div>)}</div>
      )}
    </section>
  );
}

function UploadModal({ choices, onClose, onDone }: { choices: any; onClose: () => void; onDone: (id: string) => void }) {
  const { user } = useNav();
  const [mode, setMode] = useState<"file" | "text">("file");
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [startup, setStartup] = useState(user.role === "founder" ? user.startups[0] : "");
  const [vis, setVis] = useState("shared");
  const [date, setDate] = useState("");
  const [language, setLanguage] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [progress, setProgress] = useState<UploadProgress>(null);
  const submit = async () => {
    setBusy(true); setError("");
    try {
      let d;
      if (mode === "file") {
        if (!file) throw new Error("Choose a file.");
        const f = new FormData();
        f.append("file", file); f.append("title", title); f.append("startup", startup); f.append("visibility", vis); f.append("doc_date", date); f.append("language", language);
        d = await api.form("/api/documents", f);
      } else {
        d = await api.post("/api/documents/text", { title, text, startup: startup || null, visibility: vis, doc_date: date || null, language });
      }
      d = await untilProcessed(d, setProgress);
      onDone(d.id);
    } catch (e: any) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title="Add a document" width={600}>
      <div className="seg mb-4"><button className={cx(mode === "file" && "on")} onClick={() => setMode("file")}>Upload a file</button><button className={cx(mode === "text" && "on")} onClick={() => setMode("text")}>Paste text</button></div>
      <div className="space-y-3">
        {mode === "file" ? (
          <label className="block rounded-[4px] border-2 border-dashed border-line2 p-6 text-center cursor-pointer hover:border-brand">
            <Upload size={20} className="mx-auto text-faint mb-1" />
            <div className="text-[13.5px]">{file ? file.name : "Choose a PDF, DOCX, PPTX, Markdown, text, e-mail (.eml), CSV or transcript (.vtt)"}</div>
            <div className="text-[12px] text-faint">Up to 4 MB. Scanned images need OCR, which this deployment does not run.</div>
            <input type="file" className="hidden" accept=".pdf,.docx,.pptx,.md,.markdown,.txt,.eml,.csv,.vtt" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </label>
        ) : (
          <>
            <textarea className="txt w-full h-40" placeholder="Paste meeting notes, a decision record, an update…" value={text} onChange={(e) => setText(e.target.value)} />
            <RadarPanel text={text} compact />
          </>
        )}
        <label className="block"><span className="lbl">Title (optional)</span><input className="inp w-full mt-1" value={title} onChange={(e) => setTitle(e.target.value)}
          placeholder={mode === "file" ? "Taken from the file name if left blank" : "Taken from the first line if left blank"} /></label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block"><span className="lbl">Startup</span>
            <select className="inp w-full mt-1" value={startup} onChange={(e) => setStartup(e.target.value)} disabled={user.role === "founder"}>
              {choices.can_upload_hub && <option value="">Hub-wide</option>}
              {choices.upload_startups.map((s: string) => <option key={s} value={s}>{s}</option>)}
            </select></label>
          <label className="block"><span className="lbl">Document date</span><input type="date" className="inp w-full mt-1" value={date} onChange={(e) => setDate(e.target.value)} /></label>
        </div>
        <label className="block"><span className="lbl">Language of the document</span>
          <select className="inp w-full mt-1" value={language} onChange={(e) => setLanguage(e.target.value)}>
            <option value="">Detect automatically (22 Indian languages and English)</option>
            {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.english}{l.code !== "en" ? ` · ${l.name}` : ""}</option>)}
          </select>
          <span className="text-[11.5px] text-faint">Non-English text is translated to English for search when a translator key is set; the original is always kept.</span>
        </label>
        <div>
          <span className="lbl">Who can read it</span>
          <div className="grid grid-cols-3 gap-2 mt-1">
            {choices.visibility_choices.map((v: string) => (
              <button key={v} onClick={() => setVis(v)} className={cx("rounded-[4px] border p-2.5 text-left", vis === v ? "border-brand bg-lav" : "border-line2")}>
                <VisChip v={v} /><div className="text-[11.5px] text-muted mt-1">{VIS_HELP[v]}</div>
              </button>
            ))}
          </div>
        </div>
        {error && <Notice tone="red">{error}</Notice>}
        <div className="flex justify-end gap-2 pt-1"><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" onClick={submit} disabled={busy}>{busy ? (progress ? progressLabel(progress) : "Processing… (parse → extract → link → discover)") : "Add and process"}</button></div>
      </div>
    </Modal>
  );
}

function DocDrawer({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const { go } = useNav();
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/documents/${id}`), [id]);
  const [edit, setEdit] = useState<any>(null);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  useEffect(() => setMsg(""), [id]);
  const act = async (label: string, fn: () => Promise<unknown>) => {
    setBusy(label); setMsg("");
    try { await fn(); reload(); onChanged(); } catch (e: any) { setMsg(e.message); } finally { setBusy(""); }
  };
  return (
    <Drawer open onClose={onClose} title={data?.title ?? "Document"} width={760}>
      {error && <ErrorBox error={error} />}
      {loading && !data ? <Loading /> : data && (
        <div className="space-y-5">
          <div className="flex flex-wrap items-center gap-2">
            <StageChip stage={data.stage} /><VisChip v={data.visibility} /><Chip>{data.source_type}</Chip><Chip>template: {data.template}</Chip>
            {data.original_language && !["en", "auto"].includes(data.original_language) && <Chip tone="violet">original: {LANGUAGES.find((l) => l.code === data.original_language.split("-")[0])?.english ?? data.original_language}</Chip>}
            <span className="text-[12.5px] text-muted">{data.startup ?? "Hub"} · {fmtDate(data.doc_date)} · {data.author}</span>
          </div>
          <ProcessingTimeline id={id} stage={data.stage} />
          {data.error && <Notice tone="red">{data.error}</Notice>}
          {msg && <Notice tone="red">{msg}</Notice>}
          {data.can_edit && (
            <div className="flex flex-wrap gap-2">
              <select className="inp" value={data.visibility} onChange={(e) => act("vis", () => api.patch(`/api/documents/${id}`, { visibility: e.target.value }))} aria-label="Change visibility">
                <option value="private">Private</option><option value="shared">Shared</option><option value="programme">Programme</option>
              </select>
              <button className="btn" disabled={!!busy} onClick={() => act("re", async () => untilProcessed(await api.post(`/api/documents/${id}/reprocess`)))}><RefreshCw size={15} />{busy === "re" ? "Reprocessing…" : "Reprocess"}</button>
              <button className="btn text-crit" disabled={!!busy} onClick={() => { if (confirm("Delete this document and everything extracted from it?")) act("del", async () => { await api.del(`/api/documents/${id}`); onClose(); }); }}><Trash2 size={15} />Delete</button>
            </div>
          )}

          <section>
            <h3 className="font-semibold text-[14px] mb-2">What Echo learned ({data.units.length})</h3>
            <div className="space-y-2">
              {data.units.map((u: any) => (
                <div key={u.id} className="rounded-[4px] border border-line p-3">
                  <div className="flex items-center gap-2 mb-1"><KindChip kind={u.kind} /><StatusChip status={u.status} /><span className="text-[11.5px] text-faint">confidence {Math.round(u.confidence * 100)}% · {fmtDate(u.valid_from)}</span>
                    {u.kind === "decision" && <button className="link text-[12px] ml-auto" onClick={() => go(`/timeline?memory=${u.id}`)}>history →</button>}</div>
                  <div className="text-[13.5px]">{u.statement}</div>
                  {u.why && <div className="text-[12.5px] text-muted mt-1"><b className="font-medium">Why:</b> {u.why}</div>}
                  {u.who && u.who !== "unknown" && <div className="text-[12.5px] text-muted"><b className="font-medium">Who:</b> {u.who}</div>}
                  {u.alternatives && <div className="text-[12.5px] text-muted"><b className="font-medium">Alternatives:</b> {u.alternatives}</div>}
                </div>
              ))}
              {!data.units.length && <div className="text-[13px] text-muted">No decisions, problems or lessons stated in this document.</div>}
            </div>
          </section>

          <ClaimsReport id={id} />

          <section>
            <h3 className="font-semibold text-[14px] mb-2">Chunks ({data.chunks.length})</h3>
            <div className="space-y-2">
              {data.chunks.map((c: any) => (
                <div key={c.id} className="rounded-[4px] border border-line">
                  <div className="flex items-center gap-2 px-3 py-1.5 border-b border-line bg-slate-50 text-[12px] text-muted">
                    <span className="mono">#{c.ord}</span><span className="truncate flex-1">{c.section || "—"}{c.page ? ` · page ${c.page}` : ""}</span>
                    {c.edited && <Chip tone="amber">edited</Chip>}
                    {data.can_edit && <button className="link" onClick={() => setEdit(c)}><Pencil size={13} className="inline" /> edit</button>}
                  </div>
                  <div className="px-3 py-2 text-[13px] whitespace-pre-line">{c.text}</div>
                </div>
              ))}
            </div>
          </section>

          {data.run && (
            <section>
              <h3 className="font-semibold text-[14px] mb-2">Pipeline run</h3>
              <ol className="space-y-1.5">
                {data.run.steps.map((s: any) => (
                  <li key={s.index} className="flex items-start gap-2 text-[13px]">
                    <span className="mono text-faint w-5">{s.index}</span><span className="w-20 font-medium">{s.name}</span><StageChip stage={s.status} />
                    <span className="text-muted flex-1">{s.detail}{Object.keys(s.counts || {}).length ? ` · ${Object.entries(s.counts).map(([k, v]) => `${k} ${typeof v === "object" ? JSON.stringify(v) : v}`).join(", ")}` : ""}</span>
                    <span className="mono text-faint text-[11.5px]">{s.duration_ms} ms</span>
                  </li>
                ))}
              </ol>
            </section>
          )}
        </div>
      )}
      {edit && <ChunkEditor chunk={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload(); }} />}
    </Drawer>
  );
}

function ChunkEditor({ chunk, onClose, onSaved }: { chunk: any; onClose: () => void; onSaved: () => void }) {
  const [text, setText] = useState(chunk.text);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const revs = useAsync(() => api.get(`/api/chunks/${chunk.id}`), [chunk.id]);
  return (
    <Modal open onClose={onClose} title={`Edit chunk #${chunk.ord}`} width={680}>
      <textarea className="txt w-full h-52 mono text-[12.5px]" value={text} onChange={(e) => setText(e.target.value)} />
      <input className="inp w-full mt-2" placeholder="Why the change (kept in the revision history)" value={note} onChange={(e) => setNote(e.target.value)} />
      {error && <Notice tone="red" className="mt-2">{error}</Notice>}
      <div className="flex justify-end gap-2 mt-3"><button className="btn" onClick={onClose}>Cancel</button>
        <button className="btn btn-primary" onClick={() => api.put(`/api/chunks/${chunk.id}`, { text, note }).then(onSaved).catch((e) => setError(e.message))}>Save and re-index</button></div>
      {!!revs.data?.revisions?.length && (
        <div className="mt-4">
          <div className="lbl mb-1">Revision history</div>
          {revs.data.revisions.map((r: any) => (
            <div key={r.id} className="text-[12.5px] border-t border-line py-2"><b>{r.by}</b> · {fmtDate(r.at, true)}{r.note && ` · ${r.note}`}</div>
          ))}
        </div>
      )}
    </Modal>
  );
}

/* Each step of the ingestion run behind this document: parse, translate, chunk, extract, embed, link … */
function ProcessingTimeline({ id, stage }: { id: string; stage: string }) {
  const { data, reload } = useAsync(() => api.get(`/api/documents/${id}/timeline`), [id, stage]);
  useEffect(() => {
    if (stage !== "Processing" && stage !== "Queued") return;
    const t = window.setInterval(reload, 2000);  // live while it runs
    return () => window.clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stage]);
  if (!data?.steps?.length) return null;
  const tone: Record<string, string> = { completed: "bg-good", skipped: "bg-gray-300", fallback: "bg-amber", failed: "bg-crit", running: "bg-brand animate-pulse" };
  return (
    <section aria-label="Processing timeline">
      <div className="flex items-center justify-between mb-1.5"><h3 className="font-semibold text-[13px]">Processing timeline</h3>
        <span className="text-[11.5px] text-faint">{data.run ? `${data.run.duration_ms} ms in all` : ""}</span></div>
      <ol className="flex flex-wrap gap-1.5">
        {data.steps.map((st: any) => (
          <li key={st.index} className="flex items-center gap-1.5 rounded-[4px] border border-line bg-white px-2 py-1 text-[11.5px]" title={st.detail}>
            <span className={cx("w-2 h-2 rounded-full", tone[st.status] ?? "bg-gray-300")} />
            <span className="font-medium">{st.name}</span><span className="mono text-faint">{st.duration_ms} ms</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
