import { useState } from "react";
import { Cog, Cpu, Database, Languages, Layers, LineChart, Scale, Search } from "lucide-react";
import { api } from "../../api";
import { Card, Chip, EngineChip, ErrorBox, Loading, Notice, PageHead, Rows, useAsync } from "../../ui";

export function Engines() {
  const { data, error, loading, reload } = useAsync(() => api.get("/api/admin/engines"), []);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState("");
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading label="Checking engines…" />;
  const act = async (k: string, fn: () => Promise<any>, ok: (r: any) => string) => {
    setBusy(k); setMsg("");
    try { setMsg(ok(await fn())); reload(); } catch (e: any) { setMsg(e.message); } finally { setBusy(""); }
  };
  const cards = [
    { key: "llm", icon: <Cpu size={18} />, title: "Language model", d: data.llm, body: `Extraction, link judging, discovery judging and answers. Falls back to the built-in heuristics when off.` },
    { key: "embeddings", icon: <Layers size={18} />, title: "Embeddings", d: data.embeddings, body: `Current encoder: ${data.embeddings.current}. ${data.embeddings.stale ? `${data.embeddings.stale} chunks use another encoder — re-embed.` : "All chunks match."}` },
    { key: "retrieval", icon: <Search size={18} />, title: "Hybrid retrieval", d: data.retrieval, body: "BM25 keyword + vector + phrase graph with Personalized PageRank, fused with reciprocal rank fusion, built per access scope." },
    { key: "database", icon: <Database size={18} />, title: "Database", d: data.database, body: data.database.ephemeral ? "Temporary store: data resets when the server restarts. Set DATABASE_URL to Postgres (Supabase or Neon)."
        : `Persistent store. Round trip to the database: ${data.database.round_trip_ms} ms${data.database.server_region ? ` from Vercel region ${data.database.server_region}` : ""}. `
          + (data.database.round_trip_ms > 30 ? "Pages make several queries each, so this distance slows every page: put the database and the Vercel function region in the same place (see DEPLOYMENT.md, Speed)." : "Good: the database is close.") },
    { key: "translator", icon: <Languages size={18} />, title: "Indic translator", d: data.translator, body: "Tamil, Hindi and other Indian-language documents are translated to English for search; originals are kept." },
    { key: "mlflow", icon: <LineChart size={18} />, title: "Run tracking", d: data.mlflow, body: "Every ingestion, answer, discovery and evaluation is a run. Mirrored to an MLflow tracking server when configured." },
  ];
  return (
    <>
      <PageHead title="Engines" icon={<Cog size={20} />} sub={`Echo v${data.version}${data.platform.vercel ? " · running on Vercel" : ""}`}
        right={<>
          <button className="btn" disabled={!!busy} onClick={() => act("emb", () => api.post("/api/admin/data/reembed"), (r) => `Re-embedded ${r.chunks} chunks.`)}>{busy === "emb" ? "Re-embedding…" : "Re-embed all chunks"}</button>
          <button className="btn" disabled={!!busy} onClick={() => { if (confirm("Delete ALL data and reload the SAMPLE dataset?")) act("seed", () => api.post("/api/admin/data/reseed"), (r) => `Reloaded ${r.documents} sample documents.`); }}>{busy === "seed" ? "Reloading…" : "Reload sample data"}</button>
        </>} />
      {msg && <Notice className="mb-4">{msg}</Notice>}
      <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-4 mb-4">
        {cards.map((c) => (
          <div key={c.key} className="card p-5">
            <div className="flex items-center gap-3 mb-2"><div className="w-9 h-9 rounded-[4px] bg-lav text-brand flex items-center justify-center">{c.icon}</div>
              <div className="font-semibold flex-1">{c.title}</div><EngineChip state={c.d.state} /></div>
            <div className="text-[13px] text-muted">{c.body}</div>
            <div className="text-[12px] mono text-faint mt-2 break-words">{c.d.detail}</div>
          </div>
        ))}
      </div>
      {data.rules && (
        <Card title={<span className="flex items-center gap-2"><Scale size={16} className="text-brand" />Rules engine R1–R6</span>}
          sub={data.rules.last ? `Last applied to ${data.rules.last.run.replace(/^Ingest · /, "")}` : "Not applied yet"} className="mb-4">
          <table className="w-full text-[13px]"><thead><tr><th className="th w-16">Rule</th><th className="th w-48">Name</th><th className="th">What it enforces</th></tr></thead>
            <tbody>{data.rules.rules.map((r: any) => <tr key={r.id}><td className="td mono">{r.id}</td><td className="td font-medium">{r.name}</td><td className="td text-muted">{r.rule}</td></tr>)}</tbody></table>
          {data.rules.last && <div className="px-4 py-3 text-[12px] mono text-faint border-t border-line">{data.rules.last.detail}</div>}
        </Card>
      )}
      <Card title="Language model usage" sub={`model ${data.llm_usage.model} · spend cap $${data.llm_usage.cap_usd}`}>
        <div className="p-5">
          <Rows rows={[["Spent", `$${data.llm_usage.spent_usd}`], ["Enabled", data.llm_usage.enabled ? <Chip tone="green">yes</Chip> : <Chip>no — heuristics</Chip>]]} />
          <table className="w-full text-[13px] mt-3"><thead><tr><th className="th">Purpose</th><th className="th">Calls</th><th className="th">Tokens in / out</th><th className="th">Mean latency</th><th className="th">Cost</th></tr></thead>
            <tbody>{data.llm_usage.by_purpose.map((p: any) => <tr key={p.purpose}><td className="td">{p.purpose}</td><td className="td">{p.calls}</td><td className="td mono">{p.input_tokens ?? 0} / {p.output_tokens ?? 0}</td><td className="td">{p.latency_ms} ms</td><td className="td">${p.cost_usd}</td></tr>)}</tbody></table>
          {!data.llm_usage.by_purpose.length && <div className="text-[13px] text-muted mt-2">No model calls yet.</div>}
        </div>
      </Card>
    </>
  );
}
