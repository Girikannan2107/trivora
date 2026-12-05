import { useState } from "react";
import { HelpCircle, Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { Card, Chip, Empty, ErrorBox, fmtDate, Loading, Modal, Notice, PageHead, useAsync, VisChip } from "../ui";

/* Curated questions and answers. Ask Echo shows a matching entry next to its answer. */
export function Faq() {
  const { user } = useNav();
  const staff = user.role === "manager" || user.role === "admin";
  const [q, setQ] = useState("");
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/faqs?q=${encodeURIComponent(q)}`), [q]);
  const [edit, setEdit] = useState<any>(null);
  const [open, setOpen] = useState<string | null>(null);
  return (
    <>
      <PageHead title="FAQ" icon={<HelpCircle size={20} />} sub="Answers the programme team has written down once. Ask Echo shows a matching entry beside its own answer."
        right={staff && <button className="btn btn-primary" onClick={() => setEdit({})}><Plus size={16} />New entry</button>} />
      <input className="inp w-full max-w-[420px] mb-4" placeholder="Search questions and answers…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search the FAQ" />
      {error && <ErrorBox error={error} />}
      <Card>
        {loading && !data ? <Loading /> : !data?.length ? <Empty icon={<HelpCircle size={18} />}>{q ? "Nothing matches." : staff ? "No entries yet. Add the questions founders ask most often." : "No entries yet."}</Empty> : (
          <ul className="divide-y divide-line">{data.map((f: any) => (
            <li key={f.id} className="px-5 py-3">
              <button className="w-full text-left flex items-start gap-3" onClick={() => setOpen(open === f.id ? null : f.id)} aria-expanded={open === f.id}>
                <span className="flex-1 font-medium text-[14px]">{f.question}</span>
                <VisChip v={f.visibility} />{f.startup && <Chip>{f.startup}</Chip>}
              </button>
              {open === f.id && (
                <div className="mt-2">
                  <div className="text-[13.5px] whitespace-pre-line">{f.answer}</div>
                  <div className="flex flex-wrap items-center gap-2 mt-2 text-[11.5px] text-faint">
                    {f.tags.map((t: string) => <Chip key={t}>{t}</Chip>)}<span>shown {f.hits}× in Ask · updated {fmtDate(f.updated_at)}</span>
                    {staff && <span className="ml-auto flex gap-1">
                      <button className="btn btn-sm" onClick={() => setEdit(f)}><Pencil size={13} />Edit</button>
                      <button className="btn btn-sm text-crit" onClick={() => { if (confirm("Delete this entry?")) api.del(`/api/faqs/${f.id}`).then(reload); }}><Trash2 size={13} />Delete</button></span>}
                  </div>
                </div>
              )}
            </li>))}</ul>
        )}
      </Card>
      {edit && <FaqEditor faq={edit} onClose={() => setEdit(null)} onSaved={() => { setEdit(null); reload(); }} />}
    </>
  );
}

export function FaqEditor({ faq, onClose, onSaved }: { faq: any; onClose: () => void; onSaved: () => void }) {
  const [question, setQuestion] = useState(faq.question ?? "");
  const [answer, setAnswer] = useState(faq.answer ?? "");
  const [vis, setVis] = useState(faq.visibility ?? "programme");
  const [tags, setTags] = useState((faq.tags ?? []).join(", "));
  const [err, setErr] = useState("");
  const save = () => {
    const body = { question, answer, visibility: vis, startup: faq.startup ?? null, sources: faq.sources ?? [], tags: tags.split(",").map((t: string) => t.trim()).filter(Boolean) };
    (faq.id ? api.put(`/api/faqs/${faq.id}`, body) : api.post("/api/faqs", body)).then(onSaved).catch((e) => setErr(e.message));
  };
  return (
    <Modal open onClose={onClose} title={faq.id ? "Edit FAQ entry" : "New FAQ entry"} width={640}>
      <div className="space-y-3">
        <label className="block"><span className="lbl">Question</span><input className="inp w-full mt-1" value={question} onChange={(e) => setQuestion(e.target.value)} maxLength={500} /></label>
        <label className="block"><span className="lbl">Answer</span><textarea className="txt w-full h-36 mt-1" value={answer} onChange={(e) => setAnswer(e.target.value)} /></label>
        <div className="grid grid-cols-2 gap-3">
          <label className="block"><span className="lbl">Who can read it</span>
            <select className="inp w-full mt-1" value={vis} onChange={(e) => setVis(e.target.value)}><option value="programme">Everyone in the hub</option><option value="shared">The startup's team and mentors</option><option value="private">Only managers</option></select></label>
          <label className="block"><span className="lbl">Tags (comma-separated)</span><input className="inp w-full mt-1" value={tags} onChange={(e) => setTags(e.target.value)} /></label>
        </div>
        {!!faq.sources?.length && <p className="text-[12px] text-muted">Built from {faq.sources.length} cited document(s). It will never be more visible than the most restricted of them.</p>}
        {err && <Notice tone="red">{err}</Notice>}
        <div className="flex justify-end gap-2"><button className="btn" onClick={onClose}>Cancel</button><button className="btn btn-primary" disabled={question.trim().length < 5 || answer.trim().length < 2} onClick={save}>Save</button></div>
      </div>
    </Modal>
  );
}
