import { useState } from "react";
import { Activity } from "lucide-react";
import { api } from "../../api";
import { Card, ErrorBox, Loading, Notice, PageHead, useAsync } from "../../ui";

export function SettingsPage() {
  const { data, error, loading, reload } = useAsync(() => api.get("/api/admin/settings"), []);
  const [vals, setVals] = useState<Record<string, any>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const v = { ...data.values, ...vals };
  const save = async () => {
    try { await api.put("/api/admin/settings", { values: vals }); setVals({}); setMsg({ ok: true, text: "Saved. The change is in the audit log." }); reload(); }
    catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  return (
    <>
      <PageHead title="Settings" icon={<Activity size={20} />} sub="Every threshold the engines use." right={<button className="btn btn-primary" disabled={!Object.keys(vals).length} onClick={save}>Save changes</button>} />
      {msg && <Notice tone={msg.ok ? "green" : "red"} className="mb-4">{msg.text}</Notice>}
      <Card title="Engine thresholds" sub="Changes apply to the next ingestion, answer or discovery run.">
        <div className="grid grid-cols-[1fr_7rem_6rem] gap-4 px-5 py-2.5 border-b border-line text-left font-medium text-[12px] uppercase tracking-wide text-faint"><span>Setting</span><span className="text-right">Value</span><span>Default</span></div>
        {Object.keys(data.defaults).map((k) => (
          <div key={k} className="grid grid-cols-[1fr_7rem_6rem] items-center gap-4 px-5 py-3 border-b border-line last:border-0">
            <div className="min-w-0"><div className="mono text-[13px]">{k}</div><div className="text-[12.5px] text-muted">{data.help[k]}</div></div>
            {typeof data.defaults[k] === "boolean"
              ? <div className="flex justify-end"><input type="checkbox" className="w-5 h-5 accent-brand" checked={!!v[k]} onChange={(e) => setVals({ ...vals, [k]: e.target.checked })} /></div>
              : <input className="inp w-full text-right" type="number" step={Number.isInteger(data.defaults[k]) ? 1 : 0.01} value={v[k]} onChange={(e) => setVals({ ...vals, [k]: Number(e.target.value) })} />}
            <span className="text-[12px] text-faint">{String(data.defaults[k])}</span>
          </div>
        ))}
      </Card>
    </>
  );
}
