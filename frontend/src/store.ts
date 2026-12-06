/* Shared data cache for every page.

   - Each GET result is kept under its URL. A page that opens again shows the cached data at once and
     refreshes it in the background (stale-while-revalidate), so switching tabs never starts from blank.
   - Any successful change (POST, PUT, PATCH, DELETE) bumps a version: every visible page refetches,
     and hidden pages refetch when they are shown again. Other browser tabs of Echo hear about it
     through a BroadcastChannel, so all tabs stay in step.
   - The cache is copied to sessionStorage, so a reload shows the last data instead of a loading
     screen. sessionStorage belongs to one browser tab and is cleared on sign-out; nothing is written
     to localStorage except the signed-in user's name and role. */

type Entry = { data: unknown; at: number };
const KEY = "echo.cache.v1";
const MAX_ENTRIES = 80;
const MAX_ENTRY_CHARS = 400_000;

const cache = new Map<string, Entry>();
try {
  const saved = JSON.parse(sessionStorage.getItem(KEY) || "{}") as Record<string, Entry>;
  Object.entries(saved).forEach(([k, v]) => cache.set(k, v));
} catch { /* empty or unreadable */ }

let saveTimer: number | undefined;
function persist() {
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => {
    const keep: Record<string, Entry> = {};
    [...cache.entries()].sort((a, b) => b[1].at - a[1].at).slice(0, MAX_ENTRIES).forEach(([k, v]) => {
      try {
        if (JSON.stringify(v.data).length <= MAX_ENTRY_CHARS) keep[k] = v;
      } catch { /* not serialisable */ }
    });
    try { sessionStorage.setItem(KEY, JSON.stringify(keep)); } catch { /* storage full: keep in memory only */ }
  }, 300);
}

export function cached<T>(key: string): Entry & { data: T } | undefined {
  return cache.get(key) as (Entry & { data: T }) | undefined;
}
export function remember(key: string, data: unknown) {
  cache.set(key, { data, at: Date.now() });
  persist();
}

// ---- version: bumped by every change, here or in another tab --------------------------------------
let version = 0;
const listeners = new Set<() => void>();
const channel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("echo-sync") : null;
channel?.addEventListener("message", (e) => {
  if (e.data === "changed") { version++; listeners.forEach((l) => l()); }
  if (e.data === "signed-out") { clearAll(false); listeners.forEach((l) => l()); signedOutHandler(); }
});
let signedOutHandler: () => void = () => {};
export const onSignedOutElsewhere = (fn: () => void) => { signedOutHandler = fn; };

export const getVersion = () => version;
export function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}
export function changed(broadcast = true) {
  version++;
  listeners.forEach((l) => l());
  if (broadcast) channel?.postMessage("changed");
}

export function clearAll(broadcast = true) {
  cache.clear();
  try { sessionStorage.removeItem(KEY); } catch { /* ignore */ }
  localStorage.removeItem("echo.user");
  if (broadcast) channel?.postMessage("signed-out");
}

// ---- the signed-in user, for an instant shell on reload (name and role only, no token) -------------
export function savedUser<T>(): T | null {
  try { return JSON.parse(localStorage.getItem("echo.user") || "null"); } catch { return null; }
}
export function saveUser(u: unknown) {
  if (u) localStorage.setItem("echo.user", JSON.stringify(u));
  else localStorage.removeItem("echo.user");
}

// coming back to a tab that was hidden for a while: refresh what is on screen
let hiddenAt = 0;
if (typeof document !== "undefined") {
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) hiddenAt = Date.now();
    else if (hiddenAt && Date.now() - hiddenAt > 30_000) changed(false);
  });
}
