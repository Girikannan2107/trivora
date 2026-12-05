import React, { useCallback, useEffect, useRef, useState } from "react";
import { api, setUnauthorizedHandler, token, type User } from "./api";
import { cx, fmtTime } from "./ui";
import { SignIn } from "./pages/SignIn";
import { Home } from "./pages/Home";
import { Ingest } from "./pages/Ingest";
import { Dashboard } from "./pages/Dashboard";
import { Review } from "./pages/Review";
import { Learn } from "./pages/Learn";
import { RadarPage } from "./pages/Radar";
import { Ask } from "./pages/Ask";
import { Graph } from "./pages/Graph";
import { Profile } from "./pages/Profile";
import { Engines } from "./pages/admin/Engines";
import { FlowTrack } from "./pages/admin/FlowTrack";
import { Settings } from "./pages/admin/Settings";
import { SysLog } from "./pages/admin/SysLog";
import { AuditLog } from "./pages/admin/AuditLog";
import { Users } from "./pages/admin/Users";
import { DataPage } from "./pages/admin/Data";

export type Nav = (to: string) => void;
export type PageProps = { user: User; nav: Nav; path: string[]; refreshChrome: () => void };

type Tab = { id: string; label: string; badge?: boolean };
const ANALYST_TABS: Tab[] = [
  { id: "home", label: "Home" }, { id: "ingest", label: "Ingest" }, { id: "dashboard", label: "Dashboard" },
  { id: "review", label: "Review", badge: true }, { id: "learn", label: "Learn" }, { id: "radar", label: "Déjà Vu Radar" },
  { id: "ask", label: "Ask" }, { id: "graph", label: "Memory Graph" }, { id: "profile", label: "Profile" },
];
const LEARNER_TABS: Tab[] = [
  { id: "home", label: "Home" }, { id: "learn", label: "Learn" }, { id: "radar", label: "Déjà Vu Radar" },
  { id: "ask", label: "Ask" }, { id: "graph", label: "Memory Graph" }, { id: "profile", label: "Profile" },
];
const ADMIN_TABS: Tab[] = [
  { id: "engines", label: "Engines" }, { id: "flow", label: "Flow Track" }, { id: "settings", label: "Settings" },
  { id: "syslog", label: "SysLog" }, { id: "audit", label: "Audit Log" }, { id: "users", label: "Users" },
  { id: "data", label: "Data" }, { id: "profile", label: "Profile" },
];

function readHash(): string[] {
  return window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean).map(decodeURIComponent);
}

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [booting, setBooting] = useState(true);
  const [path, setPath] = useState<string[]>(readHash());

  const signOut = useCallback(() => {
    token.clear();
    setUser(null);
    window.location.hash = "";
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(signOut);
    const onHash = () => setPath(readHash());
    window.addEventListener("hashchange", onHash);
    if (token.get()) {
      api.get<User>("/api/auth/me").then(setUser).catch(() => token.clear()).finally(() => setBooting(false));
    } else setBooting(false);
    return () => window.removeEventListener("hashchange", onHash);
  }, [signOut]);

  const nav: Nav = (to) => {
    window.location.hash = "/" + to;
  };

  if (booting) return <div className="h-full grid place-items-center mono text-faint">TRIVORA</div>;
  if (!user) return <SignIn onSignedIn={(u) => { setUser(u); window.location.hash = u.role === "admin" ? "/engines" : "/home"; }} />;
  return <Shell user={user} path={path} nav={nav} signOut={signOut} />;
}

function Shell({ user, path, nav, signOut }: { user: User; path: string[]; nav: Nav; signOut: () => void }) {
  const isAdmin = user.role === "admin";
  const tabs = isAdmin ? ADMIN_TABS : user.role === "analyst" ? ANALYST_TABS : LEARNER_TABS;
  const page = tabs.some((t) => t.id === path[0]) ? path[0] : tabs[0].id;
  const [chrome, setChrome] = useState<{ notes: { count: number; items: { text: string; to: string }[] }; meta: any; engines: any; lastRun?: string }>({
    notes: { count: 0, items: [] }, meta: null, engines: null,
  });
  const [tick, setTick] = useState(0);
  const refreshChrome = () => setTick((t) => t + 1);

  useEffect(() => {
    api.get("/api/notifications").then((n) => setChrome((c) => ({ ...c, notes: n }))).catch(() => {});
    api.get("/api/meta").then((m) => setChrome((c) => ({ ...c, meta: m }))).catch(() => {});
  }, [tick, page]);

  const props: PageProps = { user, nav, path: path.slice(1), refreshChrome };
  const body = (() => {
    switch (page) {
      case "home": return <Home {...props} />;
      case "ingest": return <Ingest {...props} />;
      case "dashboard": return <Dashboard {...props} />;
      case "review": return <Review {...props} />;
      case "learn": return <Learn {...props} />;
      case "radar": return <RadarPage {...props} />;
      case "ask": return <Ask {...props} />;
      case "graph": return <Graph {...props} />;
      case "profile": return <Profile {...props} />;
      case "engines": return <Engines {...props} />;
      case "flow": return <FlowTrack {...props} />;
      case "settings": return <Settings {...props} />;
      case "syslog": return <SysLog {...props} />;
      case "audit": return <AuditLog {...props} />;
      case "users": return <Users {...props} />;
      case "data": return <DataPage {...props} />;
      default: return null;
    }
  })();

  return (
    <div className="min-h-full flex flex-col">
      <TopBar user={user} isAdmin={isAdmin} notes={chrome.notes} meta={chrome.meta} nav={nav} signOut={signOut} />
      <nav className={cx("bg-bar2 sticky top-[52px] z-20 border-b border-black")}>
        <div className="flex items-stretch px-3 overflow-x-auto">
          {tabs.map((t) => (
            <button key={t.id} onClick={() => nav(t.id)}
              className={cx("relative px-5 h-[38px] text-[15px] whitespace-nowrap flex items-center gap-2",
                page === t.id ? "text-white bg-[#1b1b1b]" : "text-[#b9b9b3] hover:text-white")}>
              {t.label}
              {t.badge && chrome.notes.count > 0 && (
                <span className="mono text-[11px] px-1.5 py-[1px] rounded-[3px] bg-[#25446b] text-white">{chrome.notes.count}</span>
              )}
              {page === t.id && <span className={cx("absolute left-0 right-0 bottom-0 h-[3px]", isAdmin ? "bg-accent" : "bg-white")} />}
            </button>
          ))}
          <div className="ml-auto self-center mono text-[11.5px] text-[#8d8d87] pl-6 whitespace-nowrap">
            {chrome.meta ? `${chrome.meta.database.split(" ·")[0]} · v${chrome.meta.version}` : ""}
          </div>
        </div>
      </nav>
      {chrome.meta?.ephemeral && (
        <div className="bg-[#fff6e0] border-b border-[#f3d79b] text-[12.5px] text-[#8a4b00] px-4 py-1.5">
          Demo storage: this deployment keeps data in a temporary SQLite file that resets when the server restarts. Set <span className="mono">DATABASE_URL</span> to a Postgres database to keep it.
        </div>
      )}
      <main className="flex-1 px-4 py-4 max-w-[1600px] w-full mx-auto">{body}</main>
    </div>
  );
}

function TopBar({ user, isAdmin, notes, meta, nav, signOut }: { user: User; isAdmin: boolean; notes: { count: number; items: { text: string; to: string }[] }; meta: any; nav: Nav; signOut: () => void }) {
  const [open, setOpen] = useState<"" | "bell" | "user">("");
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(""); };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);
  const llm = meta?.llm as { label: string; ok: boolean } | undefined;
  const initials = user.full_name.split(" ").map((p) => p[0]).slice(0, 2).join("").toUpperCase();
  return (
    <header ref={ref} className={cx("bg-bar text-white h-[52px] sticky top-0 z-30 flex items-center px-4 gap-4", isAdmin && "border-t-[3px] border-accent")}>
      <div className="flex items-center gap-3 min-w-[230px]">
        <Logo />
        <div className="leading-tight">
          <div className="text-[13px] font-medium">{meta?.org ?? "Incubation Hub"}</div>
          <div className="text-[11px] text-[#bdbdb7]">{meta?.unit ?? "Cohort Knowledge & Institutional Memory"}</div>
        </div>
      </div>
      <div className="flex-1 flex items-center justify-center gap-4">
        <span className="tracking-[0.42em] font-semibold text-[17px]">TRIVORA</span>
        <span className={cx("mono text-[10.5px] tracking-[0.18em] px-2 py-[2px] border", isAdmin ? "border-accent text-accent" : "border-[#8d8d87] text-[#d3d3cd]")}>
          {isAdmin ? "ADMINISTRATION" : user.role === "learner" ? "LEARNER WORKSPACE" : "KNOWLEDGE WORKSPACE"}
        </span>
      </div>
      <div className="flex items-center gap-3">
        <span className="mono text-[12px] text-[#a9a9a3] hidden lg:inline">TRIVORA 2026</span>
        {llm && (
          <span className="mono text-[12px] px-2.5 h-7 inline-flex items-center gap-1.5 rounded-full border border-[#4a4a46]">
            <span className={cx("w-2 h-2 rounded-full", llm.ok ? "bg-[#22c55e]" : "bg-accent")} />{llm.label}
          </span>
        )}
        <div className="relative">
          <button className="relative w-9 h-9 grid place-items-center hover:bg-white/10 rounded" onClick={() => setOpen(open === "bell" ? "" : "bell")} aria-label="Notifications">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"><path d="M18 8a6 6 0 1 0-12 0c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.7 21a2 2 0 0 1-3.4 0" /></svg>
            {notes.count > 0 && <span className="absolute -top-0.5 -right-0.5 mono text-[10px] bg-crit rounded-full px-1.5 leading-[16px]">{notes.count}</span>}
          </button>
          {open === "bell" && (
            <div className="absolute right-0 mt-2 w-[380px] card text-ink shadow-xl">
              <div className="card-h"><b className="text-[14px]">Notifications</b><span className="text-[12px] text-faint">{notes.count} open</span></div>
              {notes.items.length ? notes.items.map((n, i) => (
                <button key={i} className="block w-full text-left px-4 py-2.5 border-b border-line text-[13px] hover:bg-[#f6f6f3]" onClick={() => { setOpen(""); nav(n.to); }}>{n.text}</button>
              )) : <div className="px-4 py-4 text-[13px] text-faint">Nothing needs you right now.</div>}
            </div>
          )}
        </div>
        <div className="relative">
          <button className="flex items-center gap-2.5 pl-1 pr-2 h-10 hover:bg-white/10 rounded" onClick={() => setOpen(open === "user" ? "" : "user")}>
            <span className="w-8 h-8 rounded-full bg-[#4b5b70] grid place-items-center text-[12px] font-semibold">{initials}</span>
            <span className="text-left leading-tight hidden md:block">
              <span className="block text-[13px]">{user.full_name}</span>
              <span className="block text-[11px] text-[#bdbdb7]">{user.role_label}</span>
            </span>
            <span className="text-[10px] text-[#bdbdb7]">▼</span>
          </button>
          {open === "user" && (
            <div className="absolute right-0 mt-2 w-[230px] card text-ink shadow-xl py-1">
              <div className="px-4 py-2 text-[12px] text-faint mono">{user.username} · since {fmtTime(user.last_login)}</div>
              <button className="block w-full text-left px-4 py-2 text-[13.5px] hover:bg-[#f6f6f3]" onClick={() => { setOpen(""); nav("profile"); }}>Profile</button>
              {isAdmin && <button className="block w-full text-left px-4 py-2 text-[13.5px] hover:bg-[#f6f6f3]" onClick={() => { setOpen(""); nav("settings"); }}>Settings</button>}
              <button className="block w-full text-left px-4 py-2 text-[13.5px] text-crit hover:bg-[#f6f6f3]" onClick={() => { api.post("/api/auth/logout").catch(() => {}).finally(signOut); }}>Sign out</button>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}

export function Logo({ dark = false }: { dark?: boolean }) {
  return (
    <svg width="26" height="30" viewBox="0 0 26 30" aria-hidden>
      <circle cx="13" cy="11" r="10" fill={dark ? "#1c1c1c" : "#ffffff"} />
      <circle cx="13" cy="11" r="4" fill={dark ? "#ffffff" : "#1e1e1e"} />
      <rect x="10" y="20" width="6" height="9" fill="#f59e0b" />
    </svg>
  );
}

export function Placeholder({ children }: { children: React.ReactNode }) {
  return <div className="text-faint">{children}</div>;
}
