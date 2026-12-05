import { useState } from "react";
import { ScrollText } from "lucide-react";
import { api } from "../../api";
import { Card, ErrorBox, fmtDate, Loading, Notice, PageHead, useAsync } from "../../ui";

export function AuditLog() {
  const [f, setF] = useState({ username: "", action: "" });
  const { data, error, loading } = useAsync(() => api.get(`/api/admin/audit?username=${f.username}&action=${encodeURIComponent(f.action)}`), [f]);
  return (
    <>
      <PageHead title="Audit Log" icon={<ScrollText size={20} />} sub="Append-only and hash-chained: any edit to a past entry breaks the chain."
        right={<button className="btn" onClick={() => api.download("/api/admin/audit/export", "echo-audit-log.csv")}>Export CSV</button>} />
      {error && <ErrorBox error={error} />}
      {loading && !data ? <Loading /> : data && (
        <>
          <Notice tone={data.chain.intact ? "green" : "red"} className="mb-4">{data.chain.message}</Notice>
          <div className="flex gap-2 mb-3">
            <select className="inp" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })}><option value="">Every user</option>{data.users.map((u: string) => <option key={u}>{u}</option>)}</select>
            <select className="inp" value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })}><option value="">Every action</option>{data.actions.map((a: string) => <option key={a}>{a}</option>)}</select>
          </div>
          <Card>
            <table className="w-full text-[13px]"><thead><tr><th className="th">#</th><th className="th">When</th><th className="th">Who</th><th className="th">Action</th><th className="th">Object</th><th className="th">Change</th></tr></thead>
              <tbody>{data.entries.map((e: any) => (
                <tr key={e.seq}><td className="td mono text-faint">{e.seq}</td><td className="td whitespace-nowrap">{fmtDate(e.at, true)}</td><td className="td">{e.username} <span className="text-faint">· {e.role}</span></td>
                  <td className="td">{e.action}</td><td className="td max-w-[300px] truncate">{e.object}</td><td className="td text-[12px] text-muted max-w-[260px] truncate">{e.prev_value && `${e.prev_value} → `}{e.new_value}</td></tr>
              ))}</tbody></table>
          </Card>
        </>
      )}
    </>
  );
}
