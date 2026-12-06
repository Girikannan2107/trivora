import { useState } from "react";
import { Users as UsersIcon } from "lucide-react";
import { api } from "../../api";
import { Card, Chip, ErrorBox, fmtDate, Loading, Notice, PageHead, useAsync } from "../../ui";

export function UsersPage() {
  const { data, error, loading, reload } = useAsync(() => api.get("/api/admin/users"), []);
  const startups = useAsync(() => api.get("/api/startups"), []);
  const [form, setForm] = useState({ username: "", full_name: "", role: "founder", password: "", startups: [] as string[], title: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const patch = async (id: string, body: any, label: string) => {
    try { await api.patch(`/api/admin/users/${id}`, body); setMsg({ ok: true, text: label }); reload(); } catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  const create = async () => {
    try { const u = await api.post("/api/admin/users", form); setMsg({ ok: true, text: `Created ${u.username} (${u.role_label}).` }); setForm({ username: "", full_name: "", role: "founder", password: "", startups: [], title: "" }); reload(); }
    catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  return (
    <>
      <PageHead title="Users & Access" icon={<UsersIcon size={20} />} sub="Founders see their own startup and the programme; mentors see their assigned startups; the programme manager sees everything." />
      {msg && <Notice tone={msg.ok ? "green" : "red"} className="mb-4">{msg.text}</Notice>}
      <div className="grid xl:grid-cols-[1fr_340px] gap-4">
        <Card>
          <table className="w-full text-[13px]"><thead><tr><th className="th">User</th><th className="th">Role</th><th className="th">Startups</th><th className="th">Last sign-in</th><th className="th">Status</th></tr></thead>
            <tbody>{data.users.map((u: any) => (
              <tr key={u.id}><td className="td"><div className="font-medium">{u.full_name}</div><div className="mono text-[12px] text-faint">{u.username}{u.demo && <Chip className="ml-2">Demo</Chip>}</div></td>
                <td className="td"><select className="inp h-8" value={u.role} disabled={u.demo} title={u.demo ? "Demo accounts keep their role" : undefined} onChange={(e) => patch(u.id, { role: e.target.value, startups: e.target.value === "founder" ? u.startups.slice(0, 1) : u.startups }, `Role changed for ${u.username}.`)}>
                  {Object.entries(data.roles).map(([k, l]: any) => <option key={k} value={k}>{l}</option>)}</select></td>
                <td className="td">{u.startups.map((s: string) => <Chip key={s} className="mr-1">{s}</Chip>)}</td>
                <td className="td whitespace-nowrap">{fmtDate(u.last_login, true)}</td>
                <td className="td"><button className="btn btn-sm" disabled={u.demo && u.active} title={u.demo ? "Demo accounts listed on the sign-in page stay active" : undefined} onClick={() => patch(u.id, { active: !u.active }, `${u.username} ${u.active ? "disabled" : "enabled"}.`)}>{u.demo && u.active ? "Active · demo" : u.active ? "Active · disable" : "Disabled · enable"}</button></td></tr>
            ))}</tbody></table>
        </Card>
        <Card title="Add a user"><div className="p-4 space-y-2">
          <input className="inp w-full" placeholder="username (lowercase)" value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} />
          <input className="inp w-full" placeholder="Full name" value={form.full_name} onChange={(e) => setForm({ ...form, full_name: e.target.value })} />
          <input className="inp w-full" placeholder="Title (e.g. Founder · AgroSense)" value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          <select className="inp w-full" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value })}>{Object.entries(data.roles).map(([k, l]: any) => <option key={k} value={k}>{l}</option>)}</select>
          {(form.role === "founder" || form.role === "mentor") && (
            <div className="flex flex-wrap gap-2">{startups.data?.map((s: any) => (
              <label key={s.id} className="text-[13px] flex items-center gap-1"><input type={form.role === "founder" ? "radio" : "checkbox"} name="st" checked={form.startups.includes(s.name)}
                onChange={(e) => setForm({ ...form, startups: form.role === "founder" ? [s.name] : e.target.checked ? [...form.startups, s.name] : form.startups.filter((x) => x !== s.name) })} />{s.name}</label>
            ))}</div>
          )}
          <input className="inp w-full" type="password" placeholder="Initial password (8+)" value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <button className="btn btn-primary w-full" onClick={create}>Create user</button>
        </div></Card>
      </div>
      <RoleMap />
      <Card title="Recent sign-ins" className="mt-4">
        <table className="w-full text-[13px]"><tbody>{data.signins.map((s: any) => <tr key={s.id}><td className="td">{fmtDate(s.at, true)}</td><td className="td mono">{s.username}</td><td className="td">{s.success ? <Chip tone="green">ok</Chip> : <Chip tone="red">{s.detail}</Chip>}</td></tr>)}</tbody></table>
      </Card>
    </>
  );
}

const ROLE_ORDER = ["founder", "mentor", "manager", "admin"];

/* The role map the API enforces (GET /api/access/map; the tests check the sidebar and every page's API against it). */
function RoleMap() {
  const { data } = useAsync(() => api.get("/api/access/map"), []);
  if (!data) return null;
  const head = <tr><th className="th">Page or action</th>{ROLE_ORDER.map((r) => <th key={r} className="th">{data.roles[r]}</th>)}</tr>;
  return (
    <Card title="Role map" sub="Who opens each page and may do each action. The sidebar and the API both follow this map." className="mt-4">
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]"><thead>{head}</thead>
          <tbody>
            {data.pages.map((p: any) => (
              <tr key={p.key}><td className="td"><div className="font-medium">{p.label}</div><div className="mono text-[12px] text-faint">{p.path}</div></td>
                {ROLE_ORDER.map((r) => <td key={r} className="td">{p.roles.includes(r) ? <Chip tone="green">opens</Chip> : <span className="text-faint">—</span>}</td>)}</tr>
            ))}
            {data.actions.map((a: any) => (
              <tr key={a.key}><td className="td font-medium">{a.label}</td>
                {ROLE_ORDER.map((r) => <td key={r} className="td text-[12.5px]">{a.roles[r] ?? <span className="text-faint">—</span>}</td>)}</tr>
            ))}
            <tr><td className="td font-medium">Sees inside the pages</td>{ROLE_ORDER.map((r) => <td key={r} className="td text-[12.5px] text-muted">{data.visibility[r]}</td>)}</tr>
          </tbody></table>
      </div>
    </Card>
  );
}
