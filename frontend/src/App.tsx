import React, { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  Activity, Archive, BarChart3, Bell, BookOpen, BookMarked, ChevronsLeft, ChevronsRight, ClipboardCheck, Cog, FileSearch,
  FlaskConical, HelpCircle, History, Inbox, ListChecks, PanelLeftClose, PanelLeftOpen, PenLine,
  LayoutDashboard, LogOut, MessageSquareText, Network, Radar, ScrollText, ShieldCheck, Users,
} from "lucide-react";
import { api, setUnauthorizedHandler, type Role, type User } from "./api";
import { clearAll, onSignedOutElsewhere, savedUser, saveUser } from "./store";
import { t, useLang, type Key } from "./i18n";
import { LanguagePicker } from "./LanguagePicker";
import { ago, cx, Logo, PageActive } from "./ui";
import { SignIn } from "./pages/SignIn";
import { Dashboard } from "./pages/Dashboard";
import { Ask } from "./pages/Ask";
import { DraftRadar } from "./pages/DraftRadar";
import { Library } from "./pages/Library";
import { Discover } from "./pages/Discover";
import { Cemetery } from "./pages/Cemetery";
import { Timeline } from "./pages/Timeline";
import { MemoryMap } from "./pages/MemoryMap";
import { Review } from "./pages/Review";
import { Profile } from "./pages/Profile";
import { Wiki } from "./pages/Wiki";
import { Faq } from "./pages/Faq";
import { Tasks } from "./pages/Tasks";
import { Engines } from "./pages/admin/Engines";
import { Experiments } from "./pages/admin/Experiments";
import { Evaluation } from "./pages/admin/Evaluation";
import { UsersPage } from "./pages/admin/Users";
import { SettingsPage } from "./pages/admin/Settings";
import { AuditLog } from "./pages/admin/AuditLog";

type Nav = { go: (path: string) => void; path: string; query: URLSearchParams; user: User; refreshCounts: () => void };
const NavCtx = createContext<Nav | null>(null);
export const useNav = () => useContext(NavCtx)!;

type Section = "workspace" | "explore" | "manage" | "admin" | "none";
type Route = { path: string; key: Key | "profile"; icon: React.ReactNode; section: Section; roles?: Role[]; page: () => React.ReactNode; badge?: "review" | "discoveries"; wide?: boolean };

const STAFF: Role[] = ["manager", "admin"];
const ADMIN: Role[] = ["admin"];

/* Every tab, the roles that open it and the section it sits in. One table drives the sidebar,
   the access check and the keep-alive tab set. */
export const ROUTES: Route[] = [
  { path: "/dashboard", key: "dashboard", icon: <LayoutDashboard size={18} />, section: "workspace", page: () => <Dashboard /> },
  { path: "/ask", key: "ask", icon: <MessageSquareText size={18} />, section: "workspace", page: () => <Ask />, wide: true },
  { path: "/library", key: "library", icon: <BookOpen size={18} />, section: "workspace", page: () => <Library /> },
  { path: "/wiki", key: "wiki", icon: <BookMarked size={18} />, section: "workspace", page: () => <Wiki /> },
  { path: "/faq", key: "faq", icon: <HelpCircle size={18} />, section: "workspace", page: () => <Faq /> },
  { path: "/discover", key: "discover", icon: <Radar size={18} />, section: "explore", page: () => <Discover />, badge: "discoveries" },
  { path: "/cemetery", key: "cemetery", icon: <Archive size={18} />, section: "explore", page: () => <Cemetery /> },
  { path: "/timeline", key: "timeline", icon: <History size={18} />, section: "explore", page: () => <Timeline /> },
  { path: "/map", key: "memorymap", icon: <Network size={18} />, section: "explore", page: () => <MemoryMap />, wide: true },
  { path: "/radar", key: "radar", icon: <PenLine size={18} />, section: "explore", page: () => <DraftRadar /> },
  { path: "/review", key: "review", icon: <Inbox size={18} />, section: "manage", roles: STAFF, page: () => <Review />, badge: "review" },
  { path: "/tasks", key: "tasks", icon: <ListChecks size={18} />, section: "manage", roles: STAFF, page: () => <Tasks /> },
  { path: "/admin/engines", key: "engines", icon: <Cog size={18} />, section: "admin", roles: ADMIN, page: () => <Engines /> },
  { path: "/admin/experiments", key: "experiments", icon: <FlaskConical size={18} />, section: "admin", roles: ADMIN, page: () => <Experiments /> },
  { path: "/admin/evaluation", key: "evaluation", icon: <ClipboardCheck size={18} />, section: "admin", roles: ADMIN, page: () => <Evaluation /> },
  { path: "/admin/users", key: "users", icon: <Users size={18} />, section: "admin", roles: ADMIN, page: () => <UsersPage /> },
  { path: "/admin/settings", key: "settings", icon: <Activity size={18} />, section: "admin", roles: ADMIN, page: () => <SettingsPage /> },
  { path: "/admin/audit", key: "audit", icon: <ScrollText size={18} />, section: "admin", roles: ADMIN, page: () => <AuditLog /> },
  { path: "/profile", key: "profile", icon: null, section: "none", page: () => <Profile /> },
];
// Removed pages send old bookmarks to their nearest page: Project Replay → Decision Timeline, Bus Factor → Dashboard.
const ALIASES: Record<string, string> = { "/": "/dashboard", "/admin/runs": "/admin/experiments", "/replay": "/timeline", "/busfactor": "/dashboard" };
const SECTIONS: [Section, Key][] = [["workspace", "sec_workspace"], ["explore", "sec_explore"], ["manage", "sec_manage"], ["admin", "sec_admin"]];

export const allowed = (r: Route, role: Role) => !r.roles || r.roles.includes(role);
const landing = (u: User) => (u.role === "admin" ? "/admin/engines" : "/dashboard");
const label = (r: Route) => (r.key === "profile" ? "Profile" : t(r.key));

function split(full: string): [string, string] {
  const [p, q = ""] = full.split("?");
  return [ALIASES[p] ?? p, q];
}

type SideMode = "open" | "mini" | "hidden";
function initialSide(): SideMode {
  const v = localStorage.getItem("echo.sidebar");
  if (v === "open" || v === "mini" || v === "hidden") return v;
  if (v === "1") return "mini";  // older setting
  return window.innerWidth < 768 ? "hidden" : "open";
}

export function App() {
  useLang();
  // the last signed-in user shows the shell at once; /api/auth/me confirms it in the background
  const [user, setUserState] = useState<User | null>(() => savedUser<User>());
  const [checked, setChecked] = useState(() => !!savedUser<User>());
  const [path, setPath] = useState(window.location.pathname + window.location.search);
  const [side, setSide] = useState<SideMode>(initialSide);
  const [counts, setCounts] = useState<{ review?: number; unread?: number; discoveries?: number }>({});
  const [tabs, setTabs] = useState<Record<string, string>>({});  // pathname -> its last full URL

  const setUser = useCallback((u: User | null) => {
    setUserState(u);
    saveUser(u ? { ...u, email: "" } : null);
    if (!u) setTabs({});
  }, []);

  useEffect(() => {
    api.get<User>("/api/auth/me").then(setUser).catch((e) => { if (e?.status === 401) { clearAll(false); setUser(null); } })
      .finally(() => setChecked(true));
    setUnauthorizedHandler(() => { clearAll(); setUser(null); });
    onSignedOutElsewhere(() => setUser(null));
    const pop = () => setPath(window.location.pathname + window.location.search);
    window.addEventListener("popstate", pop);
    return () => window.removeEventListener("popstate", pop);
  }, [setUser]);

  const go = useCallback((p: string) => {
    if (p !== window.location.pathname + window.location.search) window.history.pushState({}, "", p);
    setPath(p);
  }, []);

  const changeSide = useCallback((m: SideMode) => {
    setSide(m);
    localStorage.setItem("echo.sidebar", m);
    document.cookie = `echo_sidebar=${m}; path=/; max-age=31536000; SameSite=Lax`;
  }, []);
  useEffect(() => {
    const k = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (e.key !== "[" || e.metaKey || e.ctrlKey || e.altKey || ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName) || el.isContentEditable) return;
      changeSide(side === "hidden" ? "open" : "hidden");
    };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [side, changeSide]);

  const refreshCounts = useCallback(() => {
    if (!user) return;
    api.get("/api/dashboard").then((d) => setCounts({ review: d.review?.total, unread: d.counts.unread, discoveries: d.counts.discoveries })).catch(() => {});
  }, [user]);
  useEffect(() => { refreshCounts(); }, [refreshCounts]);

  const [pathname, search] = split(path);
  const route = user ? ROUTES.find((r) => r.path === pathname) : undefined;
  const active = user ? (route && allowed(route, user.role) ? route.path : !route ? landing(user) : pathname) : "";
  // remember each tab's own URL (filters, open document …) so coming back restores it
  useEffect(() => {
    if (!user || !active) return;
    const full = active === pathname ? (search ? `${pathname}?${search}` : pathname) : active;
    setTabs((t0) => (t0[active] === full ? t0 : { ...t0, [active]: full }));
    // "/", old links (/admin/runs) and unknown paths land on the right tab's own URL
    if (window.location.pathname + window.location.search !== full && (!route || window.location.pathname !== pathname)) window.history.replaceState({}, "", full);
  }, [user, active, pathname, search, route]);

  const navs = useMemo(() => {
    const out: Record<string, Nav> = {};
    if (!user) return out;
    for (const [p, full] of Object.entries(tabs)) out[p] = { go, path: p, query: new URLSearchParams(split(full)[1]), user, refreshCounts };
    return out;
  }, [tabs, user, go, refreshCounts]);

  if (!checked) return <div className="h-full flex items-center justify-center text-faint">{t("loading")}</div>;
  if (!user) {
    return <SignIn onSignedIn={(u) => {
      setUser(u);
      const want = path.split("?")[0];
      const r = ROUTES.find((x) => x.path === split(path)[0]);
      go(r && allowed(r, u.role) && want !== "/" ? path : landing(u));  // back to the page that was asked for
    }} />;
  }

  const denied = route && !allowed(route, user.role);
  const mini = side === "mini";
  const navItem = (r: Route) => {
    const on = active === r.path;
    const badge = r.badge ? counts[r.badge] : undefined;
    return (
      <button key={r.path} onClick={() => go(tabs[r.path] || r.path)} title={mini ? label(r) : undefined}
        aria-current={on ? "page" : undefined}
        className={cx("w-full flex items-center gap-3 rounded-[4px] text-[13.5px] transition-colors border-l-2",
          mini ? "justify-center h-10" : "px-3 h-9",
          on ? "bg-white/10 text-white border-amber" : "text-slate-300 border-transparent hover:bg-side2 hover:text-white")}>
        <span className="shrink-0">{r.icon}</span>
        {!mini && <span className="flex-1 text-left truncate">{label(r)}</span>}
        {!mini && !!badge && <span className="text-[11px] font-semibold rounded-full px-1.5 min-w-[20px] h-5 leading-5 text-center bg-amber text-white">{badge}</span>}
      </button>
    );
  };

  const signOut = async () => {
    await api.post("/api/auth/logout").catch(() => {});
    clearAll();
    setUser(null);
    go("/");
  };

  return (
    <NavCtx.Provider value={navs[active] ?? { go, path: active, query: new URLSearchParams(search), user, refreshCounts }}>
      <div className="h-full flex flex-col">
        <TopBar user={user} unread={counts.unread ?? 0} side={side} onSide={changeSide} />
        <div className="flex-1 min-h-0 flex">
          {side !== "hidden" && (
            <aside className={cx("bg-side text-white flex flex-col shrink-0 transition-[width] duration-200", mini ? "w-[64px]" : "w-[236px]")} aria-label="Sidebar">
              <nav className="flex-1 overflow-y-auto px-2.5 py-3" aria-label="Main">
                {SECTIONS.map(([sec, k]) => {
                  const items = ROUTES.filter((r) => r.section === sec && allowed(r, user.role));
                  if (!items.length) return null;
                  return (
                    <div key={sec} className="mb-2">
                      {!mini ? <div className="px-3 pt-2 pb-1 text-[10.5px] uppercase tracking-[.12em] text-slate-500">{t(k)}</div>
                        : <div className="my-2 border-t border-white/10" />}
                      <div className="space-y-0.5">{items.map(navItem)}</div>
                    </div>
                  );
                })}
              </nav>
              <div className="border-t border-white/10 p-2.5 space-y-1">
                <button onClick={() => go("/profile")} className={cx("w-full flex items-center gap-2.5 rounded-[4px] hover:bg-side2 p-2", mini && "justify-center")} title={user.full_name}>
                  <span className="w-8 h-8 rounded-full bg-amber text-white text-[12.5px] font-semibold flex items-center justify-center shrink-0">
                    {user.full_name.split(" ").map((s) => s[0]).slice(0, 2).join("")}
                  </span>
                  {!mini && (
                    <span className="text-left min-w-0">
                      <span className="block text-[13px] font-medium truncate">{user.full_name}</span>
                      <span className="block text-[11.5px] text-slate-400 truncate">{user.title || user.role_label}</span>
                    </span>
                  )}
                </button>
                <div className={cx("flex", mini ? "flex-col gap-1" : "gap-1")}>
                  <button onClick={() => changeSide(mini ? "open" : "mini")} className="flex-1 h-8 rounded-[4px] text-slate-400 hover:bg-side2 hover:text-white flex items-center justify-center" aria-label={mini ? "Expand sidebar" : "Collapse sidebar"}>
                    {mini ? <ChevronsRight size={16} /> : <ChevronsLeft size={16} />}
                  </button>
                  <button onClick={signOut} className="flex-1 h-8 rounded-[4px] text-slate-400 hover:bg-side2 hover:text-white flex items-center justify-center gap-1.5 text-[12.5px]" aria-label={t("signout")}>
                    <LogOut size={15} />{!mini && t("signout")}
                  </button>
                </div>
              </div>
            </aside>
          )}
          <main className="flex-1 min-w-0 relative">
            {denied && <Scroller><Denied /></Scroller>}
            {/* Every tab opened in this session stays mounted (hidden when not shown), so its
                state, filters, answers and scroll position are kept when switching. */}
            {ROUTES.filter((r) => tabs[r.path] && allowed(r, user.role)).map((r) => {
              const on = !denied && r.path === active;
              return (
                <TabPane key={r.path} path={r.path} on={on}>
                  <PageActive.Provider value={on}>
                    <NavCtx.Provider value={navs[r.path]}>
                      <div className={cx("mx-auto px-6 py-6", r.wide ? "max-w-[1600px]" : "max-w-[1320px]")}>{r.page()}</div>
                    </NavCtx.Provider>
                  </PageActive.Provider>
                </TabPane>
              );
            })}
          </main>
        </div>
      </div>
    </NavCtx.Provider>
  );
}

/* A kept-alive tab. Browsers reset the scroll position of hidden elements, so it is remembered here. */
function TabPane({ path, on, children }: { path: string; on: boolean; children: React.ReactNode }) {
  const ref = useRef<HTMLDivElement>(null);
  const top = useRef(0);
  useLayoutEffect(() => { if (on && ref.current) ref.current.scrollTop = top.current; }, [on]);
  return (
    <div ref={ref} className="absolute inset-0 overflow-y-auto" style={{ display: on ? "block" : "none" }} data-tab={path}
      onScroll={(e) => { if (on) top.current = e.currentTarget.scrollTop; }}>
      {children}
    </div>
  );
}

function Scroller({ children }: { children: React.ReactNode }) {
  return <div className="absolute inset-0 overflow-y-auto"><div className="max-w-[1320px] mx-auto px-6 py-6">{children}</div></div>;
}

function TopBar({ user, unread, side, onSide }: { user: User; unread: number; side: SideMode; onSide: (m: SideMode) => void }) {
  const { go, refreshCounts } = useNav();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<any[]>([]); // eslint-disable-line @typescript-eslint/no-explicit-any
  const [q, setQ] = useState("");
  const load = () => api.get("/api/notifications").then((d) => setItems(d.items));
  const hidden = side === "hidden";
  return (
    <header className="h-14 bg-top text-white flex items-center gap-3 px-3 shrink-0 border-b-2 border-amber/80">
      <button className="h-9 w-9 rounded-[4px] flex items-center justify-center text-slate-300 hover:bg-white/10 hover:text-white"
        onClick={() => onSide(hidden ? "open" : "hidden")} aria-label={hidden ? t("showsidebar") : t("hidesidebar")} title={`${hidden ? t("showsidebar") : t("hidesidebar")}  [`}>
        {hidden ? <PanelLeftOpen size={18} /> : <PanelLeftClose size={18} />}
      </button>
      <button className="flex items-center gap-2.5 pr-3" onClick={() => go("/dashboard")} aria-label="Echo home">
        <Logo size={30} />
        <span className="leading-tight text-left hidden sm:block">
          <span className="block font-semibold text-[14.5px]">Echo</span>
          <span className="block text-[11px] text-slate-400">Incubation Hub</span>
        </span>
      </button>
      <form className="flex-1 max-w-[560px]" onSubmit={(e) => { e.preventDefault(); if (q.trim()) go(`/ask?q=${encodeURIComponent(q.trim())}`); setQ(""); }}>
        <label className="relative block">
          <FileSearch size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
          <input className="h-9 w-full rounded-[4px] bg-white/10 border border-white/10 pl-9 pr-3 text-[13.5px] text-white placeholder:text-slate-400 outline-none focus:bg-white/15 focus:border-white/30"
            placeholder={t("search")} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t("ask")} />
        </label>
      </form>
      <div className="flex-1" />
      <span className="hidden xl:inline-flex items-center gap-1.5 text-[12px] text-slate-400"><ShieldCheck size={15} className="text-[#86EFAC]" />{t("roleonly")}</span>
      <LanguagePicker dark />
      <div className="relative">
        <button className="h-9 w-9 rounded-[4px] flex items-center justify-center text-slate-300 hover:bg-white/10 hover:text-white relative" onClick={() => { setOpen(!open); if (!open) load(); }} aria-label={t("notifications")}>
          <Bell size={18} />
          {unread > 0 && <span className="absolute -top-0.5 -right-0.5 bg-amber text-white text-[10.5px] font-semibold rounded-full min-w-[18px] h-[18px] leading-[18px] text-center px-1">{unread}</span>}
        </button>
        {open && (
          <div className="absolute right-0 top-11 z-30 w-[380px] card overflow-hidden text-ink">
            <div className="card-h"><span className="card-t">{t("notifications")}</span>
              <button className="link text-[12.5px]" onClick={() => api.post("/api/notifications/read").then(() => { load(); refreshCounts(); })}>{t("markread")}</button>
            </div>
            <div className="max-h-[420px] overflow-y-auto">
              {items.map((n) => (
                <button key={n.id} className={cx("w-full text-left px-4 py-3 border-b border-line hover:bg-gray-50", !n.read && "bg-lav/60")}
                  onClick={() => { setOpen(false); go(n.link || "/discover"); }}>
                  <div className="text-[13px] font-medium">{n.title}</div>
                  <div className="text-[12.5px] text-muted line-clamp-2">{n.body}</div>
                  <div className="text-[11.5px] text-faint mt-0.5">{ago(n.created_at)}</div>
                </button>
              ))}
              {!items.length && <div className="px-4 py-8 text-center text-muted text-[13px]">{t("nonotes")}</div>}
            </div>
          </div>
        )}
      </div>
      <div className="hidden lg:flex items-center gap-1.5 text-[12px] text-slate-400 pl-1">
        <BarChart3 size={15} /><span>{user.role_label}</span>
      </div>
    </header>
  );
}

function Denied() {
  return <div className="card p-10 text-center text-muted">{t("denied")}</div>;
}
