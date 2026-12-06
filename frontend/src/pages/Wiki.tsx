import { useState } from "react";
import { BookMarked, History, Pencil, RotateCcw } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { Card, Chip, cx, Drawer, Empty, ErrorBox, fmtDate, KindChip, Loading, Modal, Notice, PageHead, useAsync, VisChip } from "../ui";

const KIND_TITLE: Record<string, string> = {
  decision: "Decisions", action: "Actions", rule: "Rules", root_cause: "Root causes", resolution: "Resolutions",
  risk: "Risks", dependency: "Dependencies", lesson: "Lessons",
};

/* An automatic wiki: one page per person, team, system and policy that Echo found in documents you
   can read. Pages are built from the knowledge layer each time; managers can add a note to a page. */
export function Wiki() {
  const { query, go, user } = useNav();
  const [q, setQ] = useState("");
  const index = useAsync(() => api.get(`/api/wiki?q=${encodeURIComponent(q)}`), [q]);
  const id = query.get("page");
  return (
    <>
      <PageHead title="Wiki" icon={<BookMarked size={20} />} sub="Pages for every person, team, system and policy named in documents you can read, with their decisions, rules and risks." />
      <div className="grid lg:grid-cols-[300px_1fr] gap-4 items-start">
        <Card className="lg:sticky lg:top-0">
          <div className="p-3 border-b border-line"><input className="inp w-full" placeholder="Find a page…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find a page" /></div>
          {index.error && <ErrorBox error={index.error} />}
          {index.loading && !index.data ? <Loading /> : (
            <div className="max-h-[70vh] overflow-y-auto py-1">
              {index.data?.groups.map((g: any) => (
                <div key={g.type}>
                  <div className="px-4 pt-3 pb-1 text-[11px] uppercase tracking-wider text-faint">{g.label} · {g.pages.length}</div>
                  {g.pages.map((p: any) => (
                    <button key={p.id} onClick={() => go(`/wiki?page=${p.id}`)}
                      className={cx("w-full flex items-center gap-2 px-4 py-1.5 text-left text-[13px] hover:bg-gray-50 border-l-2", id === p.id ? "border-amber bg-lav/60 font-medium" : "border-transparent")}>
                      <span className="flex-1 truncate">{p.name}</span>
                      {p.status === "departed" && <Chip tone="amber">departed</Chip>}
                      <span className="text-[11.5px] text-faint">{p.documents}</span>
                    </button>
                  ))}
                </div>
              ))}
              {index.data && !index.data.total && <Empty>No pages match.</Empty>}
            </div>
          )}
        </Card>
        {id ? <WikiPage id={id} canEdit={user.role === "manager" || user.role === "admin"} /> : (
          <Card><Empty icon={<BookMarked size={18} />}>Choose a page on the left. {index.data ? `${index.data.total} pages are open to you.` : ""}</Empty></Card>
        )}
      </div>
    </>
  );
}

function WikiPage({ id, canEdit }: { id: string; canEdit: boolean }) {
  const { go } = useNav();
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/wiki/${id}`), [id]);
  const [edit, setEdit] = useState(false);
  const [history, setHistory] = useState(false);
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Card><Loading /></Card>;
  if (!data) return null;
  return (
    <article className="space-y-4 min-w-0">
      <Card>
        <div className="p-5">
          <div className="flex flex-wrap items-start gap-3">
            <div className="flex-1 min-w-0">
              <div className="text-[12px] uppercase tracking-wider text-faint">{data.type}</div>
              <h2 className="text-[22px] font-semibold">{data.name}</h2>
              {!!data.aliases.length && <div className="text-[12.5px] text-muted">also: {data.aliases.join(", ")}</div>}
            </div>
            {canEdit && <><button className="btn btn-sm" onClick={() => setEdit(true)}><Pencil size={14} />{data.note ? "Edit note" : "Add note"}</button>
              <button className="btn btn-sm" onClick={() => setHistory(true)}><History size={14} />History</button></>}
          </div>
          <p className="text-[14px] mt-3">{data.summary}</p>
          {data.status === "departed" && data.status_span && <Notice tone="amber" className="mt-3">“{data.status_span}”</Notice>}
          <div className="flex flex-wrap gap-1.5 mt-3">{Object.entries(data.roles).map(([r, n]) => <Chip key={r}>{r} · {String(n)}</Chip>)}</div>
          <div className="text-[11.5px] text-faint mt-3">{data.generated}</div>
        </div>
      </Card>
      {data.note && (
        <Card title="Editor's note" sub={`v${data.note.version} · ${data.note.owner} · ${fmtDate(data.note.created_at, true)}`} right={<VisChip v={data.note.visibility} />}>
          <div className="p-5 text-[14px] whitespace-pre-line">{data.note.body}</div>
        </Card>
      )}
      {data.sections.map((s: any) => (
        <Card key={s.kind} title={KIND_TITLE[s.kind] ?? s.kind} sub={`${s.items.length} from the documents below`}>
          <ul className="divide-y divide-line">
            {s.items.map((it: any) => (
              <li key={it.id} className="px-5 py-3">
                <div className="flex flex-wrap items-center gap-2 mb-1"><KindChip kind={s.kind === "root_cause" ? "issue" : s.kind === "resolution" ? "solution" : s.kind} />
                  {!it.current && <Chip tone="amber">superseded</Chip>}{it.status !== "unknown" && <Chip>{it.status}</Chip>}
                  <span className="text-[11.5px] text-faint">{fmtDate(it.date)}{it.owner ? ` · owner ${it.owner}` : ""}</span></div>
                <div className="text-[13.5px]">{it.text}</div>
                <button className="link text-[12px]" onClick={() => go(`/library?doc=${it.document_id}`)}>{it.filename}</button>
              </li>
            ))}
          </ul>
        </Card>
      ))}
      <div className="grid md:grid-cols-2 gap-4">
        <Card title="Documents" sub={`${data.documents.length} you can read`}>
          <ul className="divide-y divide-line">{data.documents.map((d: any) => (
            <li key={d.id} className="px-5 py-2.5 flex items-center gap-2 text-[13px]">
              <button className="flex-1 text-left truncate hover:text-brand" onClick={() => go(`/library?doc=${d.id}`)}>{d.title}</button>
              <span className="text-[11.5px] text-faint">{fmtDate(d.date)}</span><VisChip v={d.visibility} />
            </li>))}</ul>
        </Card>
        <Card title="Related pages" sub="Named in the same documents">
          {data.related.length ? <div className="p-4 flex flex-wrap gap-2">{data.related.map((r: any) => (
            <button key={r.id} className="btn btn-sm" onClick={() => go(`/wiki?page=${r.id}`)}>{r.name}<span className="text-faint">· {r.shared_documents}</span></button>
          ))}</div> : <Empty>None.</Empty>}
        </Card>
      </div>
      {edit && <NoteEditor id={id} note={data.note} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); reload(); }} />}
      {history && <NoteHistory id={id} onClose={() => setHistory(false)} onRestored={() => { setHistory(false); reload(); }} />}
    </article>
  );
}

function NoteEditor({ id, note, onClose, onSaved }: { id: string; note: any; onClose: () => void; onSaved: () => void }) {
  const [body, setBody] = useState(note?.body ?? "");
  const [vis, setVis] = useState(note?.visibility ?? "programme");
  const [change, setChange] = useState("");
  const [err, setErr] = useState("");
  const save = () => api.put(`/api/wiki/${id}/note`, { body, visibility: vis, startup: note?.startup ?? null, note: change }).then(onSaved).catch((e) => setErr(e.message));
  return (
    <Modal open onClose={onClose} title="Editor's note" width={640}>
      <div className="space-y-3">
        <textarea className="txt w-full h-48" value={body} onChange={(e) => setBody(e.target.value)} placeholder="Context a reader of this page should know…" />
        <div className="grid grid-cols-2 gap-3">
          <label className="block"><span className="lbl">Who can read the note</span>
            <select className="inp w-full mt-1" value={vis} onChange={(e) => setVis(e.target.value)}><option value="programme">Everyone in the hub</option><option value="shared">The startup's team and mentors</option><option value="private">Only managers</option></select></label>
          <label className="block"><span className="lbl">What changed</span><input className="inp w-full mt-1" value={change} onChange={(e) => setChange(e.target.value)} maxLength={300} /></label>
        </div>
        <p className="text-[12px] text-muted">Each save is a new revision; earlier ones can be restored from History.</p>
        {err && <Notice tone="red">{err}</Notice>}
        <div className="flex justify-end gap-2"><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={!body.trim()} onClick={save}>Save revision</button></div>
      </div>
    </Modal>
  );
}

function NoteHistory({ id, onClose, onRestored }: { id: string; onClose: () => void; onRestored: () => void }) {
  const { data, error } = useAsync(() => api.get(`/api/wiki/${id}/revisions`), [id]);
  return (
    <Drawer open onClose={onClose} title="Note history" width={600}>
      {error && <ErrorBox error={error} />}
      {!data ? <Loading /> : !data.length ? <Empty>No revisions yet.</Empty> : (
        <ol className="space-y-3">{data.map((r: any, i: number) => (
          <li key={r.id} className="card p-3">
            <div className="flex items-center gap-2 text-[12px] text-muted mb-1"><b className="text-ink">v{r.version}</b>{r.owner} · {fmtDate(r.created_at, true)}<VisChip v={r.visibility} />{r.note && <span>· {r.note}</span>}
              {i > 0 && <button className="btn btn-sm ml-auto" onClick={() => api.post(`/api/wiki/${id}/rollback`, { version: r.version }).then(onRestored)}><RotateCcw size={13} />Restore</button>}</div>
            <div className="text-[13px] whitespace-pre-line">{r.body}</div>
          </li>))}</ol>
      )}
    </Drawer>
  );
}
