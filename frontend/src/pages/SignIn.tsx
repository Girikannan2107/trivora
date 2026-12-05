import { useEffect, useState } from "react";
import { api, token, type User } from "../api";
import { Logo } from "../App";
import { cx } from "../ui";

export function SignIn({ onSignedIn }: { onSignedIn: (u: User) => void }) {
  const [ws, setWs] = useState<"workspace" | "admin">("workspace");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [remember, setRemember] = useState(true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [meta, setMeta] = useState<any>(null);
  const [forgot, setForgot] = useState(false);

  useEffect(() => { api.get("/api/meta").then(setMeta).catch(() => setMeta({ offline: true })); }, []);

  const demo = meta?.demo_logins?.filter((d: any) => d.workspace === ws) ?? [];

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await api.post<{ token: string; user: User }>("/api/auth/login", { username, password, workspace: ws });
      token.set(r.token, remember);
      onSignedIn(r.user);
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-full grid lg:grid-cols-[44%_56%] bg-white">
      <div className="flex flex-col px-10 py-9">
        <div className="flex items-center gap-3"><Logo dark /><div className="leading-tight"><div className="font-semibold text-[15px]">{meta?.org ?? "Incubation Hub"}</div><div className="text-[12.5px] text-muted">{meta?.unit ?? "Cohort Knowledge & Institutional Memory"}</div></div></div>
        <div className="flex-1 flex items-center">
          <form onSubmit={submit} className="w-full max-w-[340px] mx-auto lg:ml-[18%]">
            <div className="text-[34px] font-bold tracking-[0.18em]">TRIVORA</div>
            <div className="text-[13px] tracking-[0.08em] text-muted mb-7">Knowledge · Memory · Déjà vu</div>
            <div className="grid grid-cols-2 mb-5">
              {(["workspace", "admin"] as const).map((w) => (
                <button type="button" key={w} onClick={() => { setWs(w); setError(""); }}
                  className={cx("h-9 border text-[13.5px] font-semibold", ws === w ? "bg-navy border-navy text-white" : "bg-white border-line2 text-ink")}>
                  {w === "workspace" ? "Workspace Login" : "Admin Login"}
                </button>
              ))}
            </div>
            <label className="lbl text-[13px]">Username or email</label>
            <input className="inp w-full h-10 mb-3 mt-1" value={username} onChange={(e) => setUsername(e.target.value)} autoFocus autoComplete="username" />
            <label className="lbl text-[13px]">Password</label>
            <div className="flex mt-1 mb-3">
              <input className="inp flex-1 h-10 rounded-r-none" type={show ? "text" : "password"} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" />
              <button type="button" className="h-10 px-3 border border-l-0 border-line2 text-[12.5px] text-muted rounded-r-[3px]" onClick={() => setShow(!show)}>{show ? "Hide" : "Show"}</button>
            </div>
            <div className="flex items-center justify-between mb-4 text-[13px]">
              <label className="flex items-center gap-2"><input type="checkbox" checked={remember} onChange={(e) => setRemember(e.target.checked)} className="accent-navy w-4 h-4" />Remember me</label>
              <button type="button" className="text-ink hover:underline" onClick={() => setForgot(!forgot)}>Forgot password?</button>
            </div>
            {forgot && <div className="text-[12.5px] text-muted mb-3 border border-line rounded-[3px] px-3 py-2">Ask an administrator to reset it from Administration → Users. Resets are written to the audit log.</div>}
            {error && <div className="text-[13px] text-crit mb-3">{error}</div>}
            {meta?.offline && <div className="text-[13px] text-crit mb-3">The TRIVORA API is not answering.</div>}
            <button className="btn btn-primary w-full h-10 text-[14px] font-semibold" disabled={busy || !username || !password}>
              {busy ? "Signing in…" : ws === "admin" ? "Sign in to Administration" : "Sign in to Workspace"}
            </button>
            {demo.length > 0 && (
              <div className="mt-5 border border-[#c3d3e8] bg-[#f2f6fb] rounded-[3px] px-4 py-3">
                <div className="mono text-[11.5px] font-semibold tracking-wider mb-1">DEMO {ws === "admin" ? "ADMIN" : "WORKSPACE"} LOGIN</div>
                {demo.map((d: any) => (
                  <div key={d.username} className="flex items-center justify-between mono text-[12.5px] py-0.5">
                    <span>{d.username} <span className="text-muted font-sans">· {d.role}</span></span>
                    <button type="button" className="text-navy font-sans text-[12.5px]" onClick={() => { setUsername(d.username); setPassword(meta.demo_password); }}>Fill in</button>
                  </div>
                ))}
                <div className="mono text-[12.5px]">Password <b>{meta.demo_password}</b></div>
              </div>
            )}
            <div className="mt-4 pt-3 border-t border-line text-[11.5px] text-faint">{meta?.lockout ?? ""} Every sign-in is written to the audit log.</div>
          </form>
        </div>
        <div className="mono text-[11px] text-faint">TRIVORA 2026 &nbsp;|&nbsp; v{meta?.version ?? "2"}</div>
      </div>
      <div className="hidden lg:flex relative items-center justify-center text-white overflow-hidden"
        style={{ background: "linear-gradient(135deg,#10213a 0%,#1b3a62 55%,#123326 100%)" }}>
        <div className="absolute inset-0 opacity-[0.12]" style={{ backgroundImage: "linear-gradient(#fff 1px,transparent 1px),linear-gradient(90deg,#fff 1px,transparent 1px)", backgroundSize: "34px 34px" }} />
        <div className="relative text-center">
          <div className="text-[64px] font-bold tracking-[0.25em]">TRIVORA</div>
          <div className="text-[13px] tracking-[0.14em] text-[#b5c6dc] mb-12">Knowledge · Memory · Déjà vu</div>
          <div className="space-y-4 text-[19px] text-[#dbe5f1]">
            <div>Learn what earlier cohorts learned</div>
            <div>Catch a rejected idea before it repeats</div>
            <div>Know when the blocker is gone</div>
          </div>
          <div className="mt-14 inline-flex items-center gap-2 mono text-[12.5px] border border-white/25 bg-white/5 rounded-full px-5 py-1.5">
            <span className={cx("w-2 h-2 rounded-full", meta && !meta.offline ? "bg-[#22c55e]" : "bg-accent")} />
            {meta && !meta.offline ? "System operational" : "Connecting…"}
          </div>
        </div>
      </div>
    </div>
  );
}
