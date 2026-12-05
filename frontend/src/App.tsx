import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import {
  Activity, Archive, BarChart3, Bell, BookOpen, ChevronsLeft, ChevronsRight, ClipboardCheck, Cog, FileSearch,
  GitBranch, History, Inbox, PenLine, UserMinus, Clapperboard, LayoutDashboard, LogOut, MessageSquareText, Radar, ScrollText, ShieldCheck, Users,
} from "lucide-react";
import { api, setUnauthorizedHandler, type User } from "./api";
import { ago, cx, Logo } from "./ui";
import { SignIn } from "./pages/SignIn";
import { Dashboard } from "./pages/Dashboard";
import { Ask } from "./pages/Ask";
import { DraftRadar } from "./pages/DraftRadar";
import { BusFactor } from "./pages/BusFactor";
import { Replay } from "./pages/Replay";
import { Library } from "./pages/Library";
import { Discover } from "./pages/Discover";
import { Cemetery } from "./pages/Cemetery";
import { Timeline } from "./pages/Timeline";
import { Review } from "./pages/Review";
import { Profile } from "./pages/Profile";
import { Engines } from "./pages/admin/Engines";
import { FlowTrack } from "./pages/admin/FlowTrack";
import { Evaluation } from "./pages/admin/Evaluation";
import { UsersPage } from "./pages/admin/Users";
import { SettingsPage } from "./pages/admin/Settings";
import { AuditLog } from "./pages/admin/AuditLog";

type Nav = { go: (path: string) => void; path: string; query: URLSearchParams; user: User; refreshCounts: () => void };
const NavCtx = createContext<Nav | null>(null);
export const useNav = () => useContext(NavCtx)!;

type Item = { path: string; label: string; icon: React.ReactNode; roles?: string[]; badge?: number };

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checked, setChecked] = useState(false);
  const [path, setPath] = useState(window.location.pathname + window.location.search);
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem("echo.sidebar") === "1");
  const [counts, setCounts] = useState<{ review?: number; unread?: number; discoveries?: number }>({});

  useEffect(() => {
    api.get<User>("/api/auth/me").then(setUser).catch(() => setUser(null)).finally(() => setChecked(true));
    setUnauthorizedHandler(() => setUser(null));
    const pop = () => setPath(window.location.pathname + window.location.search);
    window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, []);

  const go = useCallback((p: string) => {
    window.history.pushState({}, "", p);
    setPath(p);
    window.scrollTo(0, 0);
  }, []);

  const refreshCounts = useCallback(() => {
    if (!user) return;
    api.get("/api/dashboard").then((d) => setCounts({ review: d.review?.total, unread: d.counts.unread, discoveries: d.counts.discoveries })).catch(() => {});
  }, [user]);
  useEffect(() => { refreshCounts(); }, [refreshCounts, path]);

  if (!checked) return <div className="h-full flex items-center justify-center text-faint">Loading Echo…</div>;
  if (!user) return <SignIn onSignedIn={(u) => { setUser(u); go(u.role === "admin" ? "/admin/engines" : "/dashboard"); }} />;

  const [pathname, search] = path.split("?");
  const query = new URLSearchParams(search || "");
  const isStaff = user.role === "manager" || user.role === "admin";
  const main: Item[] = [
    { path: "/dashboard", label: "Dashboard", icon: <LayoutDashboard size={18} /> },
    { path: "/ask", label: "Ask Echo", icon: <MessageSquareText size={18} /> },
    { path: "/library", label: "Knowledge Library", icon: <BookOpen size={18} /> },
    { path: "/discover", label: "Forgotten Knowledge", icon: <Radar size={18} />, badge: counts.discoveries },
    { path: "/cemetery", label: "Knowledge Cemetery", icon: <Archive size={18} /> },
    { path: "/timeline", label: "Decision Timeline", icon: <History size={18} /> },
    { path: "/replay", label: "Project Replay", icon: <Clapperboard size={18} /> },
    { path: "/radar", label: "Draft Radar", icon: <PenLine size={18} /> },
    { path: "/busfactor", label: "Bus Factor", icon: <UserMinus size={18} /> },
    { path: "/review", label: "Review Inbox", icon: <Inbox size={18} />, roles: ["manager", "admin"], badge: counts.review },
  ];
  const admin: Item[] = [
    { path: "/admin/engines", label: "Engines", icon: <Cog size={18} /> },
    { path: "/admin/runs", label: "Flow Track", icon: <GitBranch size={18} /> },
    { path: "/admin/evaluation", label: "Evaluation", icon: <ClipboardCheck size={18} /> },
    { path: "/admin/users", label: "Users & Access", icon: <Users size={18} /> },
    { path: "/admin/settings", label: "Settings", icon: <Activity size={18} /> },
    { path: "/admin/audit", label: "Audit Log", icon: <ScrollText size={18} /> },
  ];

  let page: React.ReactNode;
  switch (pathname) {
    case "/ask": page = <Ask />; break;
    case "/library": page = <Library />; break;
    case "/discover": page = <Discover />; break;
    case "/cemetery": page = <Cemetery />; break;
    case "/timeline": page = <Timeline />; break;
    case "/replay": page = <Replay />; break;
    case "/radar": page = <DraftRadar />; break;
    case "/busfactor": page = <BusFactor />; break;
    case "/review": page = isStaff ? <Review /> : <Denied />; break;
    case "/profile": page = <Profile />; break;
    case "/admin/engines": page = user.role === "admin" ? <Engines /> : <Denied />; break;
    case "/admin/runs": page = user.role === "admin" ? <FlowTrack /> : <Denied />; break;
    case "/admin/evaluation": page = user.role === "admin" ? <Evaluation /> : <Denied />; break;
    case "/admin/users": page = user.role === "admin" ? <UsersPage /> : <Denied />; break;
    case "/admin/settings": page = user.role === "admin" ? <SettingsPage /> : <Denied />; break;
    case "/admin/audit": page = user.role === "admin" ? <AuditLog /> : <Denied />; break;
    default: page = <Dashboard />;
  }

  const toggle = () => { localStorage.setItem("echo.sidebar", collapsed ? "0" : "1"); setCollapsed(!collapsed); };
  const navItem = (it: Item) => {
    if (it.roles && !it.roles.includes(user.role)) return null;
    const on = pathname === it.path || (it.path === "/dashboard" && pathname === "/");
    return (
      <button key={it.path} onClick={() => go(it.path)} title={collapsed ? it.label : undefined}
        className={cx("w-full flex items-center gap-3 rounded-lg text-[13.5px] transition-colors",
          collapsed ? "justify-center h-10" : "px-3 h-10",
          on ? "bg-brand text-white" : "text-slate-300 hover:bg-side2 hover:text-white")}>
        <span className="shrink-0">{it.icon}</span>
        {!collapsed && <span className="flex-1 text-left truncate">{it.label}</span>}
        {!collapsed && !!it.badge && <span className={cx("text-[11px] font-semibold rounded-full px-1.5 min-w-[20px] h-5 leading-5 text-center", on ? "bg-white text-brand" : "bg-brand text-white")}>{it.badge}</span>}
      </button>
    );
  };

  const signOut = async () => { await api.post("/api/auth/logout").catch(() => {}); setUser(null); go("/"); };

  return (
    <NavCtx.Provider value={{ go, path: pathname, query, user, refreshCounts }}>
      <div className="h-full flex">
        <aside className={cx("bg-side text-white flex flex-col shrink-0 transition-[width] duration-200", collapsed ? "w-[68px]" : "w-[248px]")}>
          <div className={cx("flex items-center gap-2.5 h-16 border-b border-white/10", collapsed ? "justify-center" : "px-4")}>
            <Logo size={34} />
            {!collapsed && (
              <div className="leading-tight min-w-0">
                <div className="font-semibold text-[15px]">Echo</div>
                <div className="text-[11.5px] text-slate-400 truncate">Incubation Hub</div>
              </div>
            )}
          </div>
          <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-1" aria-label="Main">
            {main.map(navItem)}
            {user.role === "admin" && (
              <>
                {!collapsed && <div className="px-3 pt-5 pb-1.5 text-[11px] uppercase tracking-wider text-slate-500">Administration</div>}
                {collapsed && <div className="my-3 border-t border-white/10" />}
                {admin.map(navItem)}
              </>
            )}
          </nav>
          <div className="border-t border-white/10 p-3 space-y-1">
            <button onClick={() => go("/profile")} className={cx("w-full flex items-center gap-2.5 rounded-lg hover:bg-side2 p-2", collapsed && "justify-center")} title={user.full_name}>
              <span className="w-8 h-8 rounded-full bg-lav text-brand text-[12.5px] font-semibold flex items-center justify-center shrink-0">
                {user.full_name.split(" ").map((s) => s[0]).slice(0, 2).join("")}
              </span>
              {!collapsed && (
                <span className="text-left min-w-0">
                  <span className="block text-[13px] font-medium truncate">{user.full_name}</span>
                  <span className="block text-[11.5px] text-slate-400 truncate">{user.title || user.role_label}</span>
                </span>
              )}
            </button>
            <div className={cx("flex", collapsed ? "flex-col gap-1" : "gap-1")}>
              <button onClick={toggle} className="flex-1 h-8 rounded-lg text-slate-400 hover:bg-side2 hover:text-white flex items-center justify-center" aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}>
                {collapsed ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
              </button>
              <button onClick={signOut} className="flex-1 h-8 rounded-lg text-slate-400 hover:bg-side2 hover:text-white flex items-center justify-center gap-1.5 text-[12.5px]" aria-label="Sign out">
                <LogOut size={15} />{!collapsed && "Sign out"}
              </button>
            </div>
          </div>
        </aside>
        <div className="flex-1 min-w-0 flex flex-col">
          <TopBar user={user} unread={counts.unread ?? 0} />
          <main className="flex-1 overflow-y-auto">
            <div className="max-w-[1320px] mx-auto px-6 py-6">{page}</div>
          </main>
        </div>
      </div>
    </NavCtx.Provider>
  );
}

function TopBar({ user, unread }: { user: User; unread: number }) {
  const { go, refreshCounts } = useNav();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<any[]>([]); // eslint-disable-line @typescript-eslint/no-explicit-any
  const [q, setQ] = useState("");
  const load = () => api.get("/api/notifications").then((d) => setItems(d.items));
  return (
    <header className="h-16 bg-white border-b border-line flex items-center gap-4 px-6 shrink-0">
      <form className="flex-1 max-w-[560px]" onSubmit={(e) => { e.preventDefault(); if (q.trim()) go(`/ask?q=${encodeURIComponent(q.trim())}`); setQ(""); }}>
        <label className="relative block">
          <FileSearch size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-faint" />
          <input className="inp w-full pl-9 bg-page" placeholder="Ask Echo about any decision, problem or lesson…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Ask Echo" />
        </label>
      </form>
      <div className="flex-1" />
      <span className="hidden md:inline-flex items-center gap-1.5 text-[12.5px] text-muted"><ShieldCheck size={15} className="text-good" />You see only what your role allows</span>
      <div className="relative">
        <button className="btn btn-ghost relative" onClick={() => { setOpen(!open); if (!open) load(); }} aria-label="Notifications">
          <Bell size={18} />
          {unread > 0 && <span className="absolute -top-0.5 -right-0.5 bg-crit text-white text-[10.5px] font-semibold rounded-full min-w-[18px] h-[18px] leading-[18px] text-center px-1">{unread}</span>}
        </button>
        {open && (
          <div className="absolute right-0 top-11 z-30 w-[380px] card overflow-hidden">
            <div className="card-h"><span className="card-t">Notifications</span>
              <button className="link text-[12.5px]" onClick={() => api.post("/api/notifications/read").then(() => { load(); refreshCounts(); })}>Mark all read</button>
            </div>
            <div className="max-h-[420px] overflow-y-auto">
              {items.map((n) => (
                <button key={n.id} className={cx("w-full text-left px-4 py-3 border-b border-line hover:bg-slate-50", !n.read && "bg-lav/50")}
                  onClick={() => { setOpen(false); go(n.link || "/discover"); }}>
                  <div className="text-[13px] font-medium">{n.title}</div>
                  <div className="text-[12.5px] text-muted line-clamp-2">{n.body}</div>
                  <div className="text-[11.5px] text-faint mt-0.5">{ago(n.created_at)}</div>
                </button>
              ))}
              {!items.length && <div className="px-4 py-8 text-center text-muted text-[13px]">No notifications yet.</div>}
            </div>
          </div>
        )}
      </div>
      <div className="hidden lg:flex items-center gap-2 text-[12.5px]">
        <BarChart3 size={15} className="text-faint" /><span className="text-muted">{user.role_label}</span>
      </div>
    </header>
  );
}

function Denied() {
  return <div className="card p-10 text-center text-muted">Your role does not open this page.</div>;
}
