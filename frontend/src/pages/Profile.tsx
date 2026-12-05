import { useState } from "react";
import { api } from "../api";
import type { PageProps } from "../App";
import { Card, Chip, ErrorBox, fmtDate, Loading, PageHead, Rows, useAsync } from "../ui";

export function Profile({ user }: PageProps) {
  const { data, error, loading } = useAsync(() => api.get("/api/profile"), []);
  const [pw, setPw] = useState({ current_password: "", new_password: "", confirm: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const change = async () => {
    if (pw.new_password !== pw.confirm) { setMsg({ ok: false, text: "The new passwords do not match." }); return; }
    try {
      const r = await api.post("/api/auth/password", { current_password: pw.current_password, new_password: pw.new_password });
      setMsg({ ok: true, text: r.ok });
      setPw({ current_password: "", new_password: "", confirm: "" });
    } catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  return (
    <div>
      <PageHead title="Profile" sub={`${user.username} · ${user.role_label}`} />
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        <Card title="Your details">
          <div className="p-4"><Rows rows={[["Name", data.user.full_name], ["Username", data.user.username], ["Email", data.user.email || "—"], ["Role", data.user.role_label],
            ["Workspace", data.user.workspace === "admin" ? "Administration" : "Knowledge workspace"], ["Member since", fmtDate(data.user.created_at)], ["Last sign-in", fmtDate(data.user.last_login, true)]]} /></div>
        </Card>
        <Card title="Change password">
          <div className="p-4 space-y-2">
            <input className="inp w-full" type="password" placeholder="Current password" value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
            <input className="inp w-full" type="password" placeholder="New password (8+ characters)" value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
            <input className="inp w-full" type="password" placeholder="Repeat new password" value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} />
            {msg && <div className={msg.ok ? "text-good text-[13px]" : "text-crit text-[13px]"}>{msg.text}</div>}
            <button className="btn btn-primary w-full" disabled={!pw.current_password || pw.new_password.length < 8} onClick={change}>Change password</button>
          </div>
        </Card>
        <Card title="Sign-in history">
          <table className="w-full text-[13px]"><tbody>{data.signins.map((s: any) => (
            <tr key={s.id}><td className="td mono whitespace-nowrap">{fmtDate(s.at, true)}</td><td className="td">{s.success ? <Chip tone="green">✓ Signed in</Chip> : <Chip tone="red">✕ {s.detail}</Chip>}</td></tr>
          ))}</tbody></table>
        </Card>
      </div>
      <Card title="Your activity" sub="from the audit log" className="mt-3">
        <table className="w-full text-[13px]">
          <thead><tr><th className="th">When</th><th className="th">Action</th><th className="th">Object</th><th className="th">Change</th></tr></thead>
          <tbody>{data.activity.map((a: any) => (
            <tr key={a.seq}><td className="td mono whitespace-nowrap">{fmtDate(a.at, true)}</td><td className="td font-medium">{a.action}</td><td className="td mono">{a.object || "—"}</td><td className="td text-muted">{a.prev_value && <s className="mr-1">{a.prev_value}</s>}{a.new_value}</td></tr>
          ))}</tbody>
        </table>
      </Card>
    </div>
  );
}
