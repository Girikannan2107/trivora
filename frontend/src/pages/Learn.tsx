import { useEffect, useState } from "react";
import { api } from "../api";
import type { Nav, PageProps } from "../App";
import { Card, Chip, cx, Empty, ErrorBox, fmtDate, LANG, Loading, StatusChip, Tabs, TYPE_COLOR, TYPE_LABEL, TypeChip, useAsync } from "../ui";

export function Learn({ user, nav, path }: PageProps) {
  const view = path[0] ?? "";
  const spaces = useAsync(() => api.get("/api/learn/spaces"), []);
  const [q, setQ] = useState("");
  const [results, setResults] = useState<any>(null);
  useEffect(() => {
    if (q.trim().length < 2) { setResults(null); return; }
    const t = setTimeout(() => api.get(`/api/search?q=${encodeURIComponent(q)}`).then(setResults).catch(() => {}), 250);
    return () => clearTimeout(t);
  }, [q]);

  return (
    <div className="grid grid-cols-1 lg:grid-cols-[250px_1fr] gap-3 items-start">
      <aside className="card lg:sticky lg:top-[100px]">
        <div className="p-3 border-b border-line relative">
          <input className="inp w-full" placeholder="Search articles & memories" value={q} onChange={(e) => setQ(e.target.value)} />
          {results && (
            <div className="absolute left-3 right-3 top-12 z-20 card shadow-lg max-h-80 overflow-auto">
              {[...results.spaces.map((s: string) => ({ k: "Space", t: s, to: `learn/space/${encodeURIComponent(s)}` })),
                ...results.articles.map((a: any) => ({ k: "Article", t: a.title, to: `learn/article/${a.id}` })),
                ...results.memories.map((m: any) => ({ k: TYPE_LABEL[m.memory_type], t: m.summary, to: `learn/article/${m.document_id}` }))].map((r, i) => (
                <button key={i} className="block w-full text-left px-3 py-2 border-b border-line hover:bg-[#f6f6f3]" onClick={() => { setQ(""); nav(r.to); }}>
                  <div className="text-[11px] text-faint">{r.k}</div><div className="text-[13px] line-clamp-2">{r.t}</div>
                </button>
              ))}
              {!results.spaces.length && !results.articles.length && !results.memories.length && <div className="px-3 py-3 text-[13px] text-faint">No match.</div>}
            </div>
          )}
        </div>
        <SideLink on={view === ""} onClick={() => nav("learn")}>All spaces</SideLink>
        <SideLink on={view === "courses" || view === "course"} onClick={() => nav("learn/courses")}>Courses</SideLink>
        <div className="px-4 pt-3 pb-1 text-[11px] mono tracking-wider text-faint">SPACES</div>
        {(spaces.data ?? []).map((s: any) => (
          <SideLink key={s.name} on={view === "space" && path[1] === s.name} onClick={() => nav(`learn/space/${encodeURIComponent(s.name)}`)}>
            <span className="truncate">{s.name}</span><span className="mono text-[11px] text-faint ml-auto">{s.articles}</span>
          </SideLink>
        ))}
        <div className="h-2" />
      </aside>
      <div className="min-w-0">
        {view === "" && <SpacesHome spaces={spaces} nav={nav} />}
        {view === "space" && <Space name={path[1]} nav={nav} />}
        {view === "article" && <Article id={path[1]} nav={nav} />}
        {view === "courses" && <Courses user={user} nav={nav} />}
        {view === "course" && <Course id={path[1]} nav={nav} />}
      </div>
    </div>
  );
}

function SideLink({ on, onClick, children }: { on: boolean; onClick: () => void; children: React.ReactNode }) {
  return (
    <button onClick={onClick} className={cx("w-full flex items-center gap-2 text-left px-4 py-2 text-[13.5px] border-l-[3px]", on ? "border-navy bg-[#eef3fa] font-medium" : "border-transparent hover:bg-[#f6f6f3]")}>{children}</button>
  );
}

function Crumbs({ items, nav }: { items: [string, string?][]; nav: Nav }) {
  return (
    <div className="text-[12.5px] text-muted mb-1">
      {items.map(([label, to], i) => (
        <span key={i}>{i > 0 && <span className="mx-1.5">/</span>}{to ? <button className="hover:underline" onClick={() => nav(to)}>{label}</button> : <span className="text-ink">{label}</span>}</span>
      ))}
    </div>
  );
}

function SpacesHome({ spaces, nav }: { spaces: any; nav: Nav }) {
  const courses = useAsync(() => api.get("/api/learn/courses"), []);
  if (spaces.error) return <ErrorBox error={spaces.error} />;
  if (spaces.loading && !spaces.data) return <Loading />;
  return (
    <div>
      <h1 className="text-[22px] font-bold">Learn</h1>
      <div className="mono text-[11.5px] text-faint mb-3">{spaces.data.length} spaces · one per startup, plus hub-wide policy spaces · every article keeps its original language</div>
      <div className="grid grid-cols-1 md:grid-cols-2 2xl:grid-cols-3 gap-3 mb-4">
        {spaces.data.map((s: any) => (
          <button key={s.name} onClick={() => nav(`learn/space/${encodeURIComponent(s.name)}`)} className="card text-left hover:border-navy/50 transition-colors">
            <div className="px-4 pt-3 pb-2 border-b border-line flex items-start gap-3">
              <div className="w-10 h-10 rounded-[3px] grid place-items-center text-white font-bold" style={{ background: s.name.startsWith("Hub") ? "#6d28d9" : "#1f3a5f" }}>{s.name.slice(0, 2).toUpperCase()}</div>
              <div className="min-w-0 flex-1"><div className="font-semibold text-[15px] truncate">{s.name}</div><div className="text-[12px] text-muted truncate">{s.pods.join(" · ")}</div></div>
              {s.open_cases > 0 && <Chip tone="blue">{s.open_cases} in review</Chip>}
            </div>
            <div className="px-4 py-3 grid grid-cols-3 gap-2 text-[12.5px]">
              <div><div className="text-faint">Articles</div><b className="text-[18px]">{s.articles}</b></div>
              <div><div className="text-faint">Memories</div><b className="text-[18px]">{s.memories}</b></div>
              <div><div className="text-faint">Updated</div><span className="mono">{fmtDate(s.updated)}</span></div>
            </div>
            <div className="px-4 pb-3 flex flex-wrap gap-1.5">
              {Object.entries(s.by_type).filter(([, n]) => (n as number) > 0).map(([t, n]) => <span key={t} className="text-[11.5px] px-1.5 py-0.5 rounded-[3px] text-white" style={{ background: TYPE_COLOR[t] }}>{TYPE_LABEL[t]} {n as number}</span>)}
              {s.revisit > 0 && <Chip tone="green">{s.revisit} worth revisiting</Chip>}
              {s.superseded > 0 && <Chip tone="amber">{s.superseded} superseded</Chip>}
              {s.languages.filter((l: string) => l !== "en").map((l: string) => <Chip key={l}>{LANG[l] ?? l}</Chip>)}
            </div>
          </button>
        ))}
      </div>
      <Card title="Courses" sub="lessons built from what earlier cohorts learned" right={<button className="link text-[13px]" onClick={() => nav("learn/courses")}>All courses</button>}>
        {(courses.data ?? []).map((c: any) => <CourseRow key={c.id} c={c} nav={nav} />)}
        {courses.data && !courses.data.length && <Empty>No courses yet.</Empty>}
      </Card>
    </div>
  );
}

function CourseRow({ c, nav }: { c: any; nav: Nav }) {
  return (
    <div className="flex items-center gap-4 px-4 py-3 border-b border-line last:border-0">
      <div className="w-10 h-10 rounded-full grid place-items-center border-2 border-navy text-navy mono text-[12px] font-semibold">{c.percent}%</div>
      <div className="flex-1 min-w-0">
        <div className="font-medium truncate">{c.title}</div>
        <div className="text-[12.5px] text-muted truncate">{c.description}</div>
        <div className="mono text-[11px] text-faint mt-0.5">{c.lesson_count} lessons · {c.space ?? "hub-wide"} · by {c.created_by}</div>
      </div>
      <button className="btn" onClick={() => nav(`learn/course/${c.id}`)}>{c.percent === 100 ? "Review" : c.completed ? "Continue" : "Start"}</button>
    </div>
  );
}

function Space({ name, nav }: { name: string; nav: Nav }) {
  const { data, error, loading } = useAsync(() => api.get(`/api/learn/spaces/${encodeURIComponent(name)}`), [name]);
  const [tab, setTab] = useState("articles");
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const byId: Record<string, any> = Object.fromEntries(data.memories.map((m: any) => [m.id, m]));
  return (
    <div>
      <Crumbs nav={nav} items={[["Learn", "learn"], [name]]} />
      <div className="flex items-end justify-between mb-3">
        <div><h1 className="text-[22px] font-bold">{name}</h1><div className="mono text-[11.5px] text-faint">{data.pods.join(" · ")} · {data.articles.length} articles · {data.memories.length} memories</div></div>
        <button className="btn" onClick={() => nav("radar")}>Check a new idea against this space</button>
      </div>
      <Card>
        <Tabs value={tab} onChange={setTab} options={[{ value: "articles", label: `Articles (${data.articles.length})` }, { value: "lessons", label: "Lessons learned" }, { value: "timeline", label: "Timeline" }, { value: "courses", label: `Courses (${data.courses.length})` }]} />
        {tab === "articles" && (
          <div className="divide-y divide-line">
            {data.articles.map((a: any) => (
              <button key={a.id} className="w-full text-left px-4 py-3 hover:bg-[#fafaf8] flex items-start gap-3" onClick={() => nav(`learn/article/${a.id}`)}>
                <span className="mono text-[10.5px] uppercase w-14 text-center py-1 border border-line2 rounded-[3px] text-muted">{a.source_type}</span>
                <div className="flex-1 min-w-0"><div className="font-medium text-[14.5px] text-navy">{a.title}</div><div className="text-[12.5px] text-muted">{a.author} · {a.team_name} · {fmtDate(a.doc_date)} · {LANG[a.original_language] ?? a.original_language}</div></div>
                {a.stage === "Review" && <Chip tone="blue">In review</Chip>}
              </button>
            ))}
          </div>
        )}
        {tab === "lessons" && (
          <div className="grid md:grid-cols-2 gap-3 p-3">
            {Object.entries(data.lessons).map(([t, ms]) => (
              <div key={t} className="border border-line rounded-[3px]">
                <div className="px-3 py-2 border-b border-line flex items-center gap-2"><span className="w-2.5 h-2.5" style={{ background: TYPE_COLOR[t] }} /><b className="text-[14px]">{TYPE_LABEL[t]}</b><span className="mono text-[11.5px] text-faint ml-auto">{(ms as any[]).length}</span></div>
                {(ms as any[]).map((m) => (
                  <div key={m.id} className="px-3 py-2 border-b border-line/60 last:border-0">
                    <div className="text-[13.5px] font-medium">{m.summary}</div>
                    <div className="text-[12.5px] text-muted">{m.rationale_or_constraint}</div>
                    <div className="flex gap-1.5 mt-1"><StatusChip status={m.status} />{!m.verified && <Chip tone="amber">Unverified</Chip>}<span className="mono text-[11px] text-faint ml-auto">{fmtDate(m.memory_date)}</span></div>
                  </div>
                ))}
                {!(ms as any[]).length && <div className="px-3 py-3 text-[12.5px] text-faint">None recorded.</div>}
              </div>
            ))}
          </div>
        )}
        {tab === "timeline" && (
          <div className="px-6 py-4">
            {data.memories.map((m: any) => {
              const edges = data.edges.filter((e: any) => e.source_memory_id === m.id || e.target_memory_id === m.id);
              return (
                <div key={m.id} className="relative pl-6 pb-5 border-l-2 border-line last:pb-0">
                  <span className="absolute -left-[7px] top-1 w-3 h-3 rounded-full border-2 border-white" style={{ background: TYPE_COLOR[m.memory_type] }} />
                  <div className="mono text-[11.5px] text-faint">{fmtDate(m.memory_date)}</div>
                  <div className="flex items-center gap-2 mt-0.5"><TypeChip type={m.memory_type} /><StatusChip status={m.status} /></div>
                  <div className="font-medium text-[14px] mt-1">{m.summary}</div>
                  <div className="text-[13px] text-muted">{m.rationale_or_constraint}</div>
                  {edges.map((e: any) => {
                    const other = byId[e.source_memory_id === m.id ? e.target_memory_id : e.source_memory_id];
                    return <div key={e.id} className="text-[12.5px] mt-1 text-[#3c3c38]"><span className="mono text-navy">{e.source_memory_id === m.id ? `${e.relation_type} →` : `← ${e.relation_type}`}</span> {other ? other.summary : "a memory in another space"}</div>;
                  })}
                </div>
              );
            })}
          </div>
        )}
        {tab === "courses" && (data.courses.length ? data.courses.map((c: any) => <CourseRow key={c.id} c={c} nav={nav} />) : <Empty>No course for this space yet.</Empty>)}
      </Card>
    </div>
  );
}

function Article({ id, nav }: { id: string; nav: Nav }) {
  const { data, error, loading } = useAsync(() => api.get(`/api/documents/${id}`), [id]);
  const [original, setOriginal] = useState(false);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const foreign = data.original_language !== "en";
  return (
    <div>
      <Crumbs nav={nav} items={[["Learn", "learn"], [data.project_name, `learn/space/${encodeURIComponent(data.project_name)}`], ["Article"]]} />
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_360px] gap-3 items-start">
        <article className="card">
          <div className="px-6 pt-5 pb-4 border-b border-line">
            <h1 className="text-[22px] font-bold leading-snug">{data.title}</h1>
            <div className="text-[13px] text-muted mt-1">{data.author} · {data.team_name} · {fmtDate(data.doc_date)} · <span className="uppercase mono text-[12px]">{data.source_type}</span></div>
            <div className="flex items-center gap-2 mt-3">
              <Chip tone={foreign ? "violet" : "grey"}>{LANG[data.original_language] ?? data.original_language}</Chip>
              {foreign && <div className="seg"><button className={cx(!original && "on")} onClick={() => setOriginal(false)}>English</button><button className={cx(original && "on")} onClick={() => setOriginal(true)}>Original</button></div>}
              <span className="text-[12px] text-faint ml-auto">uploaded by {data.uploaded_by} · {fmtDate(data.created_at, true)}</span>
            </div>
          </div>
          <div className="px-6 py-5 text-[15px] leading-relaxed whitespace-pre-wrap">{original ? data.raw_text : data.translated_text}</div>
          {foreign && !original && <div className="px-6 pb-4 text-[12px] text-faint">Translated for reading. The original is the record.</div>}
        </article>
        <div className="space-y-3">
          <Card title="Memories in this article" sub={`${data.memories.length}`}>
            {data.memories.map((m: any) => (
              <div key={m.id} className="px-4 py-2.5 border-b border-line/70 last:border-0">
                <div className="flex gap-1.5 mb-1"><TypeChip type={m.memory_type} /><StatusChip status={m.status} />{!m.verified && <Chip tone="amber">Unverified</Chip>}</div>
                <div className="text-[13.5px] font-medium">{m.summary}</div>
                <div className="text-[12.5px] text-muted">{m.rationale_or_constraint}</div>
              </div>
            ))}
            {!data.memories.length && <Empty>No memories passed the ruleset.</Empty>}
          </Card>
          <Card title="How it evolved">
            {data.edges.map((e: any) => {
              const out = data.memories.some((m: any) => m.id === e.source_memory_id);
              const other = out ? e.target : e.source;
              return (
                <div key={e.id} className="px-4 py-2.5 border-b border-line/70 last:border-0 text-[13px]">
                  <div className="mono text-[11.5px] text-navy">{out ? `${e.relation_type} →` : `← ${e.relation_type}`} · confirmed by {e.confirmed_by || "—"}</div>
                  <div className="font-medium">{other?.summary}</div>
                  <div className="text-[12px] text-muted">{other?.project_name} · {fmtDate(other?.memory_date)}</div>
                </div>
              );
            })}
            {!data.edges.length && <Empty>No confirmed links yet.</Empty>}
          </Card>
          <Card title="Related articles" sub="HippoRAG">
            {data.related.map((r: any) => (
              <button key={r.id} className="block w-full text-left px-4 py-2.5 border-b border-line/70 last:border-0 hover:bg-[#fafaf8]" onClick={() => nav(`learn/article/${r.id}`)}>
                <div className="text-[13px] text-navy">{r.title}</div><div className="text-[11.5px] text-faint">{r.project_name} · {fmtDate(r.doc_date)}</div>
              </button>
            ))}
            {!data.related.length && <Empty>Nothing related yet.</Empty>}
          </Card>
        </div>
      </div>
    </div>
  );
}

function Courses({ user, nav }: { user: any; nav: Nav }) {
  const { data, error, loading, reload } = useAsync(() => api.get("/api/learn/courses"), []);
  const [building, setBuilding] = useState(false);
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  return (
    <div>
      <Crumbs nav={nav} items={[["Learn", "learn"], ["Courses"]]} />
      <div className="flex items-end justify-between mb-3">
        <h1 className="text-[22px] font-bold">Courses</h1>
        {user.role === "analyst" && <button className="btn btn-primary" onClick={() => setBuilding(!building)}>{building ? "Close" : "New course"}</button>}
      </div>
      {building && <CourseBuilder onDone={() => { setBuilding(false); reload(); }} />}
      <Card>{data.map((c: any) => <CourseRow key={c.id} c={c} nav={nav} />)}{!data.length && <Empty>No courses yet.</Empty>}</Card>
    </div>
  );
}

function CourseBuilder({ onDone }: { onDone: () => void }) {
  const graph = useAsync(() => api.get("/api/graph"), []);
  const [title, setTitle] = useState("");
  const [desc, setDesc] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [err, setErr] = useState("");
  const save = async () => {
    try {
      await api.post("/api/learn/courses", { title, description: desc, memory_ids: picked });
      onDone();
    } catch (e: any) { setErr(e.message); }
  };
  return (
    <Card title="New course" sub="one lesson per memory, in date order, each with a knowledge check" className="mb-3">
      <div className="p-4 space-y-3">
        <input className="inp w-full" placeholder="Course title" value={title} onChange={(e) => setTitle(e.target.value)} />
        <input className="inp w-full" placeholder="What will founders learn?" value={desc} onChange={(e) => setDesc(e.target.value)} />
        <div className="max-h-64 overflow-auto border border-line rounded-[3px] divide-y divide-line">
          {(graph.data?.nodes ?? []).map((m: any) => (
            <label key={m.id} className="flex items-start gap-2 px-3 py-2 text-[13px] cursor-pointer hover:bg-[#fafaf8]">
              <input type="checkbox" className="mt-1 accent-navy" checked={picked.includes(m.id)} onChange={(e) => setPicked(e.target.checked ? [...picked, m.id] : picked.filter((p) => p !== m.id))} />
              <span><TypeChip type={m.memory_type} /> <b>{m.project_name}</b> · {m.summary}</span>
            </label>
          ))}
        </div>
        {err && <div className="text-crit text-[13px]">{err}</div>}
        <button className="btn btn-primary" disabled={title.length < 3 || !picked.length} onClick={save}>Create course with {picked.length} lesson(s)</button>
      </div>
    </Card>
  );
}

function Course({ id, nav }: { id: string; nav: Nav }) {
  const { data, error, loading, setData } = useAsync(() => api.get(`/api/learn/courses/${id}`), [id]);
  const [idx, setIdx] = useState(0);
  const [answer, setAnswer] = useState("");
  const [result, setResult] = useState<{ correct: boolean | null; explanation: string } | null>(null);
  useEffect(() => { setAnswer(""); setResult(null); }, [idx]);
  useEffect(() => {
    if (data) { const first = data.lessons.findIndex((l: any) => !l.completed); setIdx(first === -1 ? 0 : first); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data?.id]);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const lesson = data.lessons[idx];
  const submit = async (withAnswer: boolean) => {
    const r = await api.post(`/api/learn/courses/${id}/progress`, { lesson_id: lesson.id, answer: withAnswer ? answer : null });
    setData(r.course);
    setResult({ correct: r.correct, explanation: r.explanation });
  };
  return (
    <div>
      <Crumbs nav={nav} items={[["Learn", "learn"], ["Courses", "learn/courses"], [data.title]]} />
      <div className="grid grid-cols-1 lg:grid-cols-[280px_1fr] gap-3 items-start">
        <Card title={data.title}>
          <div className="px-4 py-3 border-b border-line"><div className="h-1.5 bg-[#eee]"><div className="h-full bg-navy" style={{ width: `${data.percent}%` }} /></div><div className="mono text-[11.5px] text-muted mt-1">{data.completed}/{data.lessons.length} complete · {data.percent}%</div></div>
          {data.lessons.map((l: any, i: number) => (
            <button key={l.id} onClick={() => setIdx(i)} className={cx("w-full flex items-start gap-2 text-left px-4 py-2.5 border-b border-line/70 text-[13px]", i === idx ? "bg-[#eef3fa]" : "hover:bg-[#fafaf8]")}>
              <span className={cx("mt-0.5 w-4 h-4 rounded-full border grid place-items-center text-[10px] shrink-0", l.completed ? "bg-good border-good text-white" : "border-line2")}>{l.completed ? "✓" : ""}</span>
              <span><span className="mono text-faint">{i + 1}.</span> {l.title}</span>
            </button>
          ))}
        </Card>
        <Card title={`Lesson ${idx + 1} · ${lesson.title}`}>
          <div className="p-5 space-y-4">
            {lesson.memories.map((m: any) => (
              <div key={m.id}>
                <div className="flex gap-1.5 mb-1"><TypeChip type={m.memory_type} /><StatusChip status={m.status} /><span className="text-[12px] text-muted ml-1 self-center">{m.project_name} · {fmtDate(m.memory_date)}</span></div>
                <div className="text-[17px] font-semibold">{m.summary}</div>
                <p className="text-[14.5px] text-[#3c3c38] mt-1">{m.rationale_or_constraint}</p>
                <button className="link text-[12.5px]" onClick={() => nav(`learn/article/${m.document_id}`)}>Read the source: {m.doc_title}</button>
                {m.edges.length > 0 && (
                  <div className="mt-3 border-l-4 border-good bg-[#f4fbf6] px-4 py-2.5">
                    <div className="mono text-[11px] tracking-wider text-good mb-1">WHAT CHANGED SINCE</div>
                    {m.edges.map((e: any) => <div key={e.id} className="text-[13.5px]"><span className="mono text-[12px]">{e.relation_type}</span> · {e.other?.summary} <span className="text-muted">({e.other?.project_name}, {fmtDate(e.other?.memory_date)})</span></div>)}
                  </div>
                )}
              </div>
            ))}
            {lesson.quiz && (
              <div className="border border-line rounded-[3px] p-4">
                <div className="mono text-[11px] tracking-wider text-muted mb-2">KNOWLEDGE CHECK</div>
                <div className="font-medium mb-3">{lesson.quiz.stem}</div>
                <div className="space-y-2">
                  {lesson.quiz.options.map((o: any) => (
                    <label key={o.id} className={cx("flex items-start gap-2 px-3 py-2 border rounded-[3px] cursor-pointer text-[13.5px]", answer === o.id ? "border-navy bg-[#f2f6fb]" : "border-line")}>
                      <input type="radio" className="mt-1 accent-navy" checked={answer === o.id} onChange={() => setAnswer(o.id)} disabled={!!result} />{o.text}
                    </label>
                  ))}
                </div>
                {result && result.correct !== null && (
                  <div className={cx("mt-3 text-[13.5px]", result.correct ? "text-good" : "text-crit")}>{result.correct ? "✓ Right." : "✕ Not quite."} The recorded reason: {result.explanation}</div>
                )}
              </div>
            )}
            <div className="flex gap-2">
              {!result && lesson.quiz && <button className="btn btn-primary" disabled={!answer} onClick={() => submit(true)}>Check answer & complete</button>}
              {!result && <button className="btn" onClick={() => submit(false)}>{lesson.completed ? "Completed ✓" : "Mark complete"}</button>}
              {idx < data.lessons.length - 1 && <button className="btn ml-auto" onClick={() => setIdx(idx + 1)}>Next lesson →</button>}
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}
