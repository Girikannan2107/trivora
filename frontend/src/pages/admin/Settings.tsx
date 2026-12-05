import { useEffect, useState } from "react";
import { api } from "../../api";
import type { PageProps } from "../../App";
import { Card, Chip, ErrorBox, Loading, Notice, PageHead, useAsync } from "../../ui";

const GROUPS: [string, string[]][] = [
  ["Ruleset (R1–R4)", ["min_confidence", "min_summary_chars", "min_rationale_chars", "duplicate_jaccard", "verify_below_confidence"]],
  ["Mental model", ["evolution_similarity", "evolution_keyword_overlap"]],
  ["HippoRAG retrieval", ["ppr_damping", "passage_node_weight", "linking_top_k", "synonym_threshold", "deja_vu_threshold"]],
  ["Engines", ["llm_enabled", "translator_enabled", "mlflow_mirror_enabled"]],
];

export function Settings(_: PageProps) {
  const { data, error, loading, reload } = useAsync(() => api.get("/api/admin/settings"), []);
  const [vals, setVals] = useState<Record<string, any>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => { if (data) setVals(data.values); }, [data]);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const changed = Object.keys(vals).filter((k) => vals[k] !== data.values[k]);
  const save = async () => {
    try {
      await api.put("/api/admin/settings", { values: Object.fromEntries(changed.map((k) => [k, vals[k]])) });
      setMsg({ ok: true, text: `${changed.length} setting(s) saved — each change is in the audit log.` });
      reload();
    } catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  return (
    <div>
      <PageHead title="Settings" sub="thresholds every engine uses · changes apply to the next run"
        right={<><button className="btn" disabled={!changed.length} onClick={() => setVals(data.values)}>Discard</button><button className="btn" onClick={() => setVals(data.defaults)}>Restore defaults</button><button className="btn btn-primary" disabled={!changed.length} onClick={save}>Save {changed.length ? `(${changed.length})` : ""}</button></>} />
      {msg && <Notice tone={msg.ok ? "green" : "red"}>{msg.text}</Notice>}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-3 mb-3">
        {GROUPS.map(([g, keys]) => (
          <Card key={g} title={g}>
            <div className="divide-y divide-line">
              {keys.map((k) => {
                const d = data.defaults[k];
                return (
                  <div key={k} className="px-4 py-2.5 flex items-center gap-4">
                    <div className="flex-1 min-w-0"><div className="mono text-[13px]">{k}</div><div className="text-[12px] text-muted">{data.help[k]}</div></div>
                    {vals[k] !== data.values[k] && <Chip tone="amber">changed</Chip>}
                    {typeof d === "boolean" ? (
                      <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" className="accent-navy w-4 h-4" checked={!!vals[k]} onChange={(e) => setVals({ ...vals, [k]: e.target.checked })} />{vals[k] ? "On" : "Off"}</label>
                    ) : (
                      <input className="inp w-24 mono text-right" type="number" step={Number.isInteger(d) ? 1 : 0.01} value={vals[k] ?? ""} onChange={(e) => setVals({ ...vals, [k]: e.target.value === "" ? "" : Number(e.target.value) })} />
                    )}
                    <span className="mono text-[11px] text-faint w-16">default {String(d)}</span>
                  </div>
                );
              })}
            </div>
          </Card>
        ))}
      </div>
      <Card title="Governance ruleset" sub={data.ruleset.hub_domain}>
        <div className="divide-y divide-line">
          {data.ruleset.rules.map((r: any) => (
            <div key={r.id} className="px-4 py-2.5 grid grid-cols-[230px_1fr] gap-3 text-[13px]"><div><div className="mono text-[12px] text-navy">{r.id}</div><b>{r.name}</b></div><div className="text-[#3c3c38]">{r.description}</div></div>
          ))}
        </div>
      </Card>
    </div>
  );
}
