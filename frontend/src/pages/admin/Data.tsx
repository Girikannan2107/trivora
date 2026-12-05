import { useState } from "react";
import { api } from "../../api";
import type { PageProps } from "../../App";
import { Card, ErrorBox, Loading, Notice, PageHead, Rows, useAsync } from "../../ui";

export function DataPage({ refreshChrome }: PageProps) {
  const { data, error, loading, reload } = useAsync(() => api.get("/api/admin/data"), []);
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const act = async (key: string, fn: () => Promise<string>) => {
    setBusy(key);
    try { setMsg({ ok: true, text: await fn() }); reload(); refreshChrome(); } catch (e: any) { setMsg({ ok: false, text: e.message }); } finally { setBusy(""); }
  };
  return (
    <div>
      <PageHead title="Data" sub={`${data.database} · v${data.version}`} />
      {data.ephemeral && <Notice tone="amber">This deployment stores data in a temporary SQLite file that resets when the server restarts. Set <span className="mono">DATABASE_URL</span> (Supabase / Neon / Vercel Postgres) in the environment to keep it.</Notice>}
      {msg && <Notice tone={msg.ok ? "green" : "red"}>{msg.text}</Notice>}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        <Card title="SQL database">
          <div className="p-4"><Rows rows={[["Backend", data.database], ...Object.entries(data.counts).map(([k, v]) => [k.replace("_", " "), String(v)] as [string, string])]} /></div>
        </Card>
        <Card title="Vector index">
          <div className="p-4 space-y-3">
            <Rows rows={[["Encoder", data.embedding_signature], ["Stale vectors", String(data.stale_vectors)]]} />
            <p className="text-[12.5px] text-muted">Vectors from a different encoder are never compared. After changing the embedding model, re-index so every memory is in the same vector space.</p>
            <button className="btn btn-primary w-full" disabled={!!busy} onClick={() => act("reindex", async () => { const r = await api.post("/api/admin/data/reindex"); return `Re-indexed: ${r.reembedded} re-embedded, ${r.failed} failed (run ${r.run_id.slice(0, 8)}).`; })}>{busy === "reindex" ? "Re-indexing…" : "Re-index vectors & rebuild graph"}</button>
          </div>
        </Card>
        <Card title="Export & reset">
          <div className="p-4 space-y-3">
            <button className="btn w-full" onClick={() => api.download("/api/admin/data/export", "trivora-export.json")}>Export everything (JSON)</button>
            <p className="text-[12.5px] text-muted">Documents, memories, edges, review decisions, runs and the audit log — accounts and sign-ins excluded.</p>
            <button className="btn w-full text-crit" disabled={!!busy} onClick={() => { if (confirm("Wipe all data and reload the demo cohort? This cannot be undone.")) act("reseed", async () => { const r = await api.post("/api/admin/data/reseed"); return `Demo data reloaded: ${r.documents} documents, ${r.memories} memories. Sign in again if your session ends.`; }); }}>{busy === "reseed" ? "Reloading…" : "Wipe & reload demo data"}</button>
          </div>
        </Card>
      </div>
    </div>
  );
}
