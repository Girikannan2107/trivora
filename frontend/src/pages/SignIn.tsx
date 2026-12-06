import { useEffect, useState } from "react";
import { AlertTriangle, Eye, EyeOff, Lock, RefreshCw, ShieldCheck, User as UserIcon } from "lucide-react";
import { api, ApiError, type User } from "../api";
import { Logo } from "../ui";
import { t, useLang } from "../i18n";
import { LanguagePicker } from "../LanguagePicker";

type Meta = { app: string; org: string; unit: string; version: string; demo_logins: { username: string; name: string; role: string; title: string }[];
  demo_password: string | null; ephemeral: boolean; lockout: string };

export function SignIn({ onSignedIn }: { onSignedIn: (u: User) => void }) {
  const [meta, setMeta] = useState<Meta | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [metaError, setMetaError] = useState("");
  useLang();
  const loadMeta = () => {
    setMetaError("");
    api.get<Meta>("/api/meta").then(setMeta).catch((e) =>
      setMetaError(e instanceof ApiError ? e.message : "Could not reach the Echo service."));
  };
  useEffect(loadMeta, []);

  const submit = async (u = username, p = password) => {
    setBusy(true); setError("");
    try {
      const r = await api.post<{ user: User }>("/api/auth/login", { username: u, password: p });
      onSignedIn(r.user);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Could not reach the Echo service.");
    } finally { setBusy(false); }
  };

  return (
    <div className="min-h-full grid lg:grid-cols-[1.05fr_1fr]">
      <section className="hidden lg:flex flex-col justify-between bg-top text-white p-12 relative overflow-hidden border-r-4 border-amber">
        <div className="flex items-center gap-3"><Logo size={44} />
          <div><div className="text-[20px] font-semibold">Echo</div><div className="text-slate-400 text-[13px]">{meta?.org ?? "Incubation Hub"}</div></div>
        </div>
        <div className="max-w-[460px]">
          <h1 className="text-[34px] leading-tight font-semibold">The hub never forgets what it already learned.</h1>
          <p className="text-slate-300 mt-4 text-[15px] leading-relaxed">
            Echo is the organisational memory of the college incubation centre. It remembers every decision and why it was made,
            finds forgotten solutions from other startups, keeps a cemetery of stopped ideas with their lessons,
            and answers questions with citations, showing only what your role may read.
          </p>
          <div className="grid grid-cols-2 gap-3 mt-8 text-[13px]">
            {["Ask Echo with sources", "Forgotten Knowledge Discovery", "Knowledge Cemetery", "Decision timeline"].map((t) => (
              <div key={t} className="rounded-[4px] bg-white/5 border border-white/10 px-3 py-2.5">{t}</div>
            ))}
          </div>
        </div>
        <div className="text-[12px] text-slate-500">{meta?.unit} · v{meta?.version}</div>
        <svg className="absolute -right-24 -bottom-24 opacity-10" width="420" height="420" viewBox="0 0 100 100" aria-hidden="true">
          {[20, 32, 44].map((r) => <circle key={r} cx="50" cy="50" r={r} fill="none" stroke="#9FB3CF" strokeWidth="1.2" />)}
        </svg>
      </section>

      <section className="flex items-center justify-center p-6 relative">
        <div className="absolute top-4 right-4"><LanguagePicker /></div>
        <div className="w-full max-w-[420px]">
          <div className="lg:hidden flex items-center gap-3 mb-8"><Logo size={40} /><div className="text-[20px] font-semibold">Echo · Incubation Hub</div></div>
          <h2 className="text-[24px] font-semibold">{t("signin")}</h2>
          <p className="text-muted text-[14px] mt-1">Use the username and password from the incubation centre.</p>
          <form className="mt-6 space-y-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
            <label className="block">
              <span className="lbl">{t("username")}</span>
              <div className="relative mt-1">
                <UserIcon size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-faint" />
                <input className="inp w-full h-11 pl-9" autoComplete="username" autoFocus value={username} onChange={(e) => setUsername(e.target.value)} required />
              </div>
            </label>
            <label className="block">
              <span className="lbl">{t("password")}</span>
              <div className="relative mt-1">
                <Lock size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-faint" />
                <input className="inp w-full h-11 pl-9 pr-10" type={show ? "text" : "password"} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required />
                <button type="button" className="absolute right-2 top-1/2 -translate-y-1/2 text-faint hover:text-ink p-1" onClick={() => setShow(!show)} aria-label={show ? "Hide password" : "Show password"}>
                  {show ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </label>
            {error && <div className="rounded-[4px] bg-critbg text-crit text-[13px] px-3 py-2" role="alert">{error}</div>}
            <button className="btn btn-primary btn-lg w-full" disabled={busy}>{busy ? t("loading") : t("signin")}</button>
            <div className="flex items-center gap-1.5 text-[12px] text-faint"><ShieldCheck size={14} />{meta?.lockout ?? "Accounts lock after repeated failed attempts."}</div>
          </form>

          {metaError && (
            <div className="mt-6 rounded-[4px] border border-warn/40 bg-warnbg px-3 py-2.5 text-[13px]" role="alert">
              <div className="flex items-start gap-2 text-warn"><AlertTriangle size={16} className="shrink-0 mt-0.5" />
                <span><b>Echo is not ready.</b> {metaError}</span></div>
              <button type="button" className="btn btn-sm mt-2" onClick={loadMeta}><RefreshCw size={14} /> Try again</button>
            </div>
          )}

          {!!meta?.demo_logins?.length && (
            <div className="mt-8">
              <div className="text-[12px] uppercase tracking-wider text-faint mb-2">Demo accounts · SAMPLE data · password <span className="mono normal-case text-muted">{meta.demo_password}</span></div>
              <div className="grid grid-cols-2 gap-2">
                {meta.demo_logins.map((d) => (
                  <button key={d.username} className="card px-3 py-2.5 text-left hover:border-brand transition-colors" disabled={busy}
                    onClick={() => { setUsername(d.username); setPassword(meta.demo_password || ""); submit(d.username, meta.demo_password || ""); }}>
                    <div className="text-[13px] font-medium">{d.name}</div>
                    <div className="text-[12px] text-muted truncate">{d.title || d.role}</div>
                    <div className="text-[11.5px] mono text-faint">{d.username}</div>
                  </button>
                ))}
              </div>
              {meta.ephemeral && <p className="text-[12px] text-warn mt-3">This deployment uses a temporary database; uploads reset when the server restarts.</p>}
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
