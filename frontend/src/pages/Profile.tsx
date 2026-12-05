import { useState } from "react";
import { UserCircle } from "lucide-react";
import { api } from "../api";
import { useNav } from "../App";
import { Card, Chip, ErrorBox, fmtDate, Loading, Notice, PageHead, Rows, useAsync } from "../ui";

export function Profile() {
  const { user } = useNav();
  const { data, error, loading } = useAsync(() => api.get("/api/profile"), []);
  const [pw, setPw] = useState({ current_password: "", new_password: "", confirm: "" });
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  if (error) return <ErrorBox error={error} />;
  if (loading || !data) return <Loading />;
  const change = async () => {
    if (pw.new_password !== pw.confirm) { setMsg({ ok: false, text: "The new passwords do not match." }); return; }
    try {
      const r = await api.post("/api/auth/password", { current_password: pw.current_password, new_password: pw.new_password });
      setMsg({ ok: true, text: r.ok }); setPw({ current_password: "", new_password: "", confirm: "" });
    } catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  return (
    <>
      <PageHead title="Your profile" icon={<UserCircle size={20} />} />
      <div className="grid lg:grid-cols-2 gap-4">
        <Card title="Account"><div className="p-5"><Rows rows={[["Name", user.full_name], ["Username", user.username], ["Role", user.role_label],
          ["Startups", user.startups.length ? user.startups.map((s) => <Chip key={s} className="mr-1">{s}</Chip>) : "—"], ["Last sign-in", fmtDate(user.last_login, true)]]} /></div></Card>
        <Card title="Change password"><div className="p-5 space-y-2">
          {(["current_password", "new_password", "confirm"] as const).map((k) => (
            <input key={k} type="password" className="inp w-full" placeholder={{ current_password: "Current password", new_password: "New password (8+ characters)", confirm: "Repeat new password" }[k]}
              value={pw[k]} onChange={(e) => setPw({ ...pw, [k]: e.target.value })} />
          ))}
          {msg && <Notice tone={msg.ok ? "green" : "red"}>{msg.text}</Notice>}
          <button className="btn btn-primary" onClick={change} disabled={!pw.current_password || pw.new_password.length < 8}>Change password</button>
        </div></Card>
        <Card title="Recent sign-ins" className="lg:col-span-2">
          <table className="w-full text-[13px]"><tbody>
            {data.signins.map((s: any) => <tr key={s.id}><td className="td">{fmtDate(s.at, true)}</td><td className="td">{s.success ? <Chip tone="green">signed in</Chip> : <Chip tone="red">{s.detail}</Chip>}</td></tr>)}
          </tbody></table>
        </Card>
      </div>
    </>
  );
}
