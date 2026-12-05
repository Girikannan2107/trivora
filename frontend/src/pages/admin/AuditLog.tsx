import { useState } from "react";
import { api } from "../../api";
import type { PageProps } from "../../App";
import { Card, Chip, cx, ErrorBox, fmtDate, Loading, Notice, PageHead, Rows, useAsync } from "../../ui";

export function AuditLog(_: PageProps) {
  const [f, setF] = useState({ username: "", action: "", days: 0 });
  const { data, error, loading, reload } = useAsync(() => api.get(`/api/admin/audit?username=${f.username}&action=${encodeURIComponent(f.action)}&days=${f.days}`), [f]);
  const [sel, setSel] = useState<any>(null);
  if (error) return <ErrorBox error={error} />;
  if (loading && !data) return <Loading />;
  const e = sel ?? data.entries[0];
  return (
    <div>
      <PageHead title="Audit Log" sub="human actions · append-only · each entry carries the hash of the one before"
        right={<><button className="btn" onClick={reload}>Verify chain</button><button className="btn" onClick={() => api.download("/api/admin/audit/export", "trivora-audit-log.csv")}>Export CSV for auditor</button></>} />
      <Notice tone={data.chain.intact ? "green" : "red"}>{data.chain.intact ? "✓ " : "✕ "}<b>{data.chain.message.split(".")[0]}.</b>{data.chain.message.split(".").slice(1).join(".")} · checked when this page opened</Notice>
      <div className="card px-3 py-2.5 mb-3 flex flex-wrap gap-2 items-center">
        <select className="inp w-44" value={f.username} onChange={(x) => setF({ ...f, username: x.target.value })}><option value="">All users</option>{data.users.map((u: string) => <option key={u}>{u}</option>)}</select>
        <select className="inp w-56" value={f.action} onChange={(x) => setF({ ...f, action: x.target.value })}><option value="">All actions</option>{data.actions.map((a: string) => <option key={a}>{a}</option>)}</select>
        <select className="inp w-36" value={f.days} onChange={(x) => setF({ ...f, days: Number(x.target.value) })}><option value={0}>All time</option><option value={1}>Last 24 h</option><option value={7}>Last 7 days</option><option value={30}>Last 30 days</option></select>
        <span className="ml-auto mono text-[12px] text-faint">{data.entries.length} entries</span>
      </div>
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_380px] gap-3 items-start">
        <Card bodyClass="max-h-[calc(100vh-300px)] overflow-auto">
          <table className="w-full text-[13px]">
            <thead className="sticky top-0 bg-white"><tr><th className="th">#</th><th className="th">Timestamp</th><th className="th">User</th><th className="th">Role</th><th className="th">Action</th><th className="th">Object</th><th className="th">Previous</th><th className="th">New value</th><th className="th">Result</th></tr></thead>
            <tbody>{data.entries.map((r: any) => (
              <tr key={r.seq} onClick={() => setSel(r)} className={cx("cursor-pointer", e?.seq === r.seq ? "bg-[#eef3fa]" : "hover:bg-[#fafaf8]")}>
                <td className="td mono text-faint">{r.seq}</td><td className="td mono text-[12px] whitespace-nowrap">{fmtDate(r.at, true)}</td><td className="td">{r.username}</td><td className="td">{r.role}</td>
                <td className="td font-semibold">{r.action}</td><td className="td mono text-[12px] max-w-[160px] truncate">{r.object || "—"}</td>
                <td className="td text-muted max-w-[120px] truncate">{r.prev_value ? <s>{r.prev_value}</s> : "—"}</td><td className="td max-w-[260px] truncate">{r.new_value || "—"}</td>
                <td className="td"><Chip tone={r.result === "Success" ? "green" : "red"}>✓ {r.result}</Chip></td>
              </tr>))}</tbody>
          </table>
        </Card>
        {e && (
          <Card title="Entry" right={<span className="mono text-[12px] text-faint"># {e.seq}</span>}>
            <div className="p-4 space-y-3">
              <Rows rows={[["When", fmtDate(e.at, true)], ["Who", `${e.username} · ${e.role}`], ["Action", e.action], ["Object", e.object || "—"]]} />
              <div className="grid grid-cols-2 gap-2 text-[12.5px]">
                <div className="border border-line rounded-[3px] p-2 min-h-[70px]"><div className="text-faint">Previous</div><div className="break-words">{e.prev_value || "—"}</div></div>
                <div className="border-2 border-ink rounded-[3px] p-2 min-h-[70px]"><div className="text-faint">New</div><div className="break-words">{e.new_value || "—"}</div></div>
              </div>
              <Rows rows={[["Entry hash", `${e.hash.slice(0, 6)}…${e.hash.slice(-4)}`], ["Prev. hash", `${e.prev_hash.slice(0, 6)}…${e.prev_hash.slice(-4)}`]]} />
              <div className="text-[11.5px] text-faint">Entries cannot be edited or deleted from TRIVORA. A correction is a new entry that references this one.</div>
            </div>
          </Card>
        )}
      </div>
    </div>
  );
}
