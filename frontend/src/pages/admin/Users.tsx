import { useState } from "react";
import { api } from "../../api";
import type { PageProps } from "../../App";
import { Card, Chip, ErrorBox, fmtDate, Loading, Notice, PageHead, useAsync } from "../../ui";

export function Users({ user }: PageProps) {
  const { data, error, loading, reload } = useAsync(() => api.get("/api/admin/users"), []);
  const [form, setForm] = useState({ username: "", full_name: "", email: "", role: "analyst", password: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const create = async () => {
    try { const u = await api.post("/api/admin/users", form); setMsg({ ok: true, text: `Created ${u.username} (${u.role_label}).` }); setForm({ username: "", full_name: "", email: "", role: "analyst", password: "" }); reload(); }
    catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  const patch = async (id: string, body: any, label: string) => {
    try { await api.patch(`/api/admin/users/${id}`, body); setMsg({ ok: true, text: label }); reload(); }
    catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  return (
    <div>
      <PageHead title="Users" sub="one sign-in per person · the role decides the workspace · administrators record no review decisions" />
      {msg && <Notice tone={msg.ok ? "green" : "red"}>{msg.text}</Notice>}
      <div className="grid grid-cols-1 xl:grid-cols-[1fr_360px] gap-3 items-start">
        <Card title="Accounts" sub={`${data.length}`}>
          <table className="w-full text-[13px]">
            <thead><tr><th className="th">Username</th><th className="th">Name</th><th className="th">Role</th><th className="th">Status</th><th className="th">Last sign-in</th><th className="th">Actions</th></tr></thead>
            <tbody>{data.map((u: any) => (
              <tr key={u.id}>
                <td className="td mono">{u.username}</td><td className="td">{u.full_name}<div className="text-[11.5px] text-faint">{u.email}</div></td>
                <td className="td">
                  <select className="inp" value={u.role} disabled={u.id === user.id} onChange={(e) => patch(u.id, { role: e.target.value }, `${u.username} is now ${e.target.value}.`)}>
                    <option value="analyst">Program Analyst</option><option value="learner">Founder / Learner</option><option value="admin">Administrator</option>
                  </select>
                </td>
                <td className="td">{u.active ? <Chip tone="green">Active</Chip> : <Chip tone="red">Disabled</Chip>}{u.locked_until && new Date(u.locked_until) > new Date() && <Chip tone="amber" className="ml-1">Locked</Chip>}</td>
                <td className="td mono text-[12px] whitespace-nowrap">{fmtDate(u.last_login, true)}</td>
                <td className="td whitespace-nowrap">
                  {u.id !== user.id && <button className="btn mr-1" onClick={() => patch(u.id, { active: !u.active }, `${u.username} ${u.active ? "disabled" : "enabled"}.`)}>{u.active ? "Disable" : "Enable"}</button>}
                  <button className="btn" onClick={() => { const p = prompt(`New password for ${u.username} (8+ characters)`); if (p) patch(u.id, { reset_password: p }, `Password reset for ${u.username}.`); }}>Reset password</button>
                </td>
              </tr>))}</tbody>
          </table>
        </Card>
        <Card title="New login">
          <div className="p-4 space-y-2">
            <input className="inp w-full" placeholder="Username (a-z, 0-9, . _ -)" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
            <input className="inp w-full" placeholder="Full name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
            <input className="inp w-full" placeholder="Email (optional)" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} />
            <select className="inp w-full" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}><option value="analyst">Program Analyst — ingest, review, learn</option><option value="learner">Founder / Learner — learn, radar, ask</option><option value="admin">Administrator — platform control</option></select>
            <input className="inp w-full" type="password" placeholder="Initial password (8+ characters)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
            <button className="btn btn-primary w-full" disabled={form.username.length < 3 || form.full_name.length < 2 || form.password.length < 8} onClick={create}>Create login</button>
            <div className="text-[11.5px] text-faint">After 5 failed attempts an account is locked for 5 minutes. Every change here is written to the audit log.</div>
          </div>
        </Card>
      </div>
    </div>
  );
}
