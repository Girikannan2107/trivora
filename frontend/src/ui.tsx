/* Shared building blocks for Echo: white cards on slate, lavender accents, coloured state chips. */
import React, { createContext, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { captureGets } from "./api";
import { cached, getVersion, remember, subscribe } from "./store";

/** False while a page is kept alive but hidden behind another tab. */
export const PageActive = createContext(true);

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export function fmtDate(iso?: string | null, withTime = false): string {
  if (!iso) return "date unknown";
  if (/^\d{4}-\d{2}$/.test(iso)) {
    const [y, m] = iso.split("-");
    return new Date(Number(y), Number(m) - 1, 1).toLocaleDateString("en-GB", { month: "short", year: "numeric" });
  }
  const d = new Date(iso);
  if (isNaN(d.getTime())) return iso;
  const date = d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  return withTime ? `${date}, ${d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : date;
}
export function ago(iso?: string | null): string {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

export function Logo({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <rect width="64" height="64" rx="10" fill="#1E3A5F" />
      <path d="M32 13c-8.3 0-14 9.6-14 19.2C18 41.4 24.3 49 32 49s14-7.6 14-16.8C46 22.6 40.3 13 32 13z" fill="#fff" />
      <path d="M32 44V31" stroke="#CD881A" strokeWidth="3" strokeLinecap="round" />
      <path d="M32 34c-1-4-4.5-6-8-5.6.4 3.8 3.6 6.4 8 5.6zM32 31.5c.8-3.6 4-5.6 7.4-5.2-.4 3.4-3.4 5.8-7.4 5.2z" fill="#CD881A" />
      <path d="M50.5 22.5c2.3 2.8 3.5 6.3 3.5 9.7s-1.2 6.9-3.5 9.7M55.5 18c3.3 4.1 5 9.1 5 14.2s-1.7 10.1-5 14.2" stroke="#9FB3CF" strokeWidth="2.6" fill="none" strokeLinecap="round" />
    </svg>
  );
}

export function PageHead({ title, sub, right, icon }: { title: string; sub?: React.ReactNode; right?: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-3 mb-5">
      <div className="flex items-center gap-3">
        {icon && <div className="w-10 h-10 rounded-[4px] bg-lav text-brand flex items-center justify-center">{icon}</div>}
        <div>
          <h1 className="text-[22px] font-semibold leading-tight text-ink">{title}</h1>
          {sub && <div className="text-[13.5px] text-muted mt-0.5">{sub}</div>}
        </div>
      </div>
      {right && <div className="flex flex-wrap items-center gap-2">{right}</div>}
    </div>
  );
}

export function Card({ title, sub, right, children, className, bodyClass }: {
  title?: React.ReactNode; sub?: React.ReactNode; right?: React.ReactNode; children: React.ReactNode;
  className?: string; bodyClass?: string;
}) {
  return (
    <section className={cx("card flex flex-col min-w-0", className)}>
      {title && (
        <div className="card-h">
          <div className="min-w-0">
            <h2 className="card-t truncate">{title}</h2>
            {sub && <div className="text-[12.5px] text-muted truncate">{sub}</div>}
          </div>
          {right}
        </div>
      )}
      <div className={cx("min-h-0", bodyClass)}>{children}</div>
    </section>
  );
}

export function Stat({ label, value, sub, tone, icon }: { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: "brand" | "good" | "warn" | "crit"; icon?: React.ReactNode }) {
  const t = { brand: "bg-lav text-brand", good: "bg-goodbg text-good", warn: "bg-warnbg text-warn", crit: "bg-critbg text-crit" }[tone ?? "brand"];
  return (
    <div className="card px-4 py-3.5 flex items-start gap-3">
      {icon && <div className={cx("w-9 h-9 rounded-[4px] flex items-center justify-center shrink-0", t)}>{icon}</div>}
      <div className="min-w-0">
        <div className="text-[12.5px] text-muted">{label}</div>
        <div className="text-[24px] leading-tight font-semibold text-ink">{value}</div>
        {sub && <div className="text-[12px] text-faint mt-0.5">{sub}</div>}
      </div>
    </div>
  );
}

const CHIP: Record<string, string> = {
  brand: "bg-lav text-brand", green: "bg-goodbg text-good", amber: "bg-warnbg text-warn", red: "bg-critbg text-crit",
  violet: "bg-[#F3F0FD] text-violet", grey: "bg-slate-100 text-slate-600", dark: "bg-side text-white",
};
export type Tone = keyof typeof CHIP;
export function Chip({ tone = "grey", children, className, title }: { tone?: Tone; children: React.ReactNode; className?: string; title?: string }) {
  return <span title={title} className={cx("chip", CHIP[tone], className)}>{children}</span>;
}

export const KIND: Record<string, [Tone, string]> = {
  decision: ["brand", "Decision"], issue: ["red", "Problem"], solution: ["green", "Fix"], lesson: ["violet", "Lesson"],
  stop: ["dark", "Stopped"], change: ["amber", "Change"], fact: ["grey", "Fact"], idea: ["brand", "Idea"],
};
export function KindChip({ kind }: { kind: string }) {
  const [t, l] = KIND[kind] ?? ["grey", kind];
  return <Chip tone={t}>{l}</Chip>;
}
export function StatusChip({ status }: { status: string }) {
  const m: Record<string, [Tone, string]> = {
    active: ["green", "Current"], superseded: ["amber", "Superseded"], contested: ["red", "Contested"], revoked: ["grey", "Revoked"],
  };
  const [t, l] = m[status] ?? ["grey", status];
  return <Chip tone={t}>{l}</Chip>;
}
export function VisChip({ v }: { v: string }) {
  const m: Record<string, [Tone, string, string]> = {
    private: ["red", "Private", "The owner and the programme manager"],
    shared: ["amber", "Shared", "The startup's team, its mentors and the programme manager"],
    programme: ["green", "Programme", "Everyone in the incubation hub"],
  };
  const [t, l, title] = m[v] ?? ["grey", v, ""];
  return <Chip tone={t} title={title}>{l}</Chip>;
}
export function StageChip({ stage }: { stage: string }) {
  const m: Record<string, [Tone, string]> = {
    Ready: ["green", "Ready"], Failed: ["red", "Failed"], Processing: ["brand", "Processing"], Queued: ["grey", "Queued"],
    completed: ["green", "Completed"], skipped: ["grey", "Skipped"], fallback: ["amber", "Fallback"], failed: ["red", "Failed"],
    insufficient: ["amber", "Not enough"], FINISHED: ["green", "Finished"], FAILED: ["red", "Failed"], RUNNING: ["brand", "Running"],
    open: ["brand", "Awaiting review"], need_info: ["amber", "Needs info"], confirmed: ["green", "Confirmed"], rejected: ["red", "Rejected"],
    published: ["green", "Published"], proposed: ["amber", "Proposed"],
  };
  const [t, l] = m[stage] ?? ["grey", stage];
  return <Chip tone={t}>{l}</Chip>;
}
export function EngineChip({ state }: { state: string }) {
  const m: Record<string, [Tone, string]> = {
    connected: ["green", "Connected"], ready: ["green", "Ready"], configured: ["green", "Configured"], fallback: ["amber", "Built-in fallback"],
    local: ["grey", "Local only"], off: ["grey", "Off"], unreachable: ["red", "Unreachable"],
  };
  const [t, l] = m[state] ?? ["grey", state];
  return <Chip tone={t}>{l}</Chip>;
}

export function Empty({ children, icon }: { children: React.ReactNode; icon?: React.ReactNode }) {
  return (
    <div className="px-6 py-10 text-center text-[13.5px] text-muted">
      {icon && <div className="mx-auto mb-2 w-10 h-10 rounded-[4px] bg-slate-100 text-faint flex items-center justify-center">{icon}</div>}
      {children}
    </div>
  );
}
export function Loading({ label = "Loading…" }: { label?: string }) {
  return <div className="px-4 py-10 text-center text-[13px] text-faint">{label}</div>;
}
export function ErrorBox({ error }: { error: string }) {
  return <div className="rounded-[4px] border border-[#FECACA] bg-critbg px-4 py-3 text-[13.5px] text-crit mb-4">{error}</div>;
}
export function Notice({ tone = "brand", children, className }: { tone?: "brand" | "green" | "amber" | "red"; children: React.ReactNode; className?: string }) {
  const c = {
    brand: "border-[#BFDBFE] bg-lav text-[#1D4ED8]", green: "border-[#BBF7D0] bg-goodbg text-good",
    amber: "border-[#FDE68A] bg-warnbg text-warn", red: "border-[#FECACA] bg-critbg text-crit",
  }[tone];
  return <div className={cx("border rounded-[4px] px-4 py-3 text-[13.5px]", c, className)}>{children}</div>;
}

export function Seg<T extends string | number>({ value, options, onChange }: { value: T; options: { value: T; label: React.ReactNode }[]; onChange: (v: T) => void }) {
  return (
    <div className="seg">
      {options.map((o) => (
        <button key={String(o.value)} className={cx(o.value === value && "on")} onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

export function Tabs({ value, options, onChange }: { value: string; options: { value: string; label: React.ReactNode }[]; onChange: (v: string) => void }) {
  return (
    <div className="flex gap-1 border-b border-line mb-4">
      {options.map((o) => (
        <button key={o.value} onClick={() => onChange(o.value)}
          className={cx("px-3 py-2.5 text-[13.5px] -mb-px border-b-2", o.value === value ? "border-amber text-ink font-medium" : "border-transparent text-muted hover:text-ink")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Rows({ rows, w = 130 }: { rows: [string, React.ReactNode][]; w?: number }) {
  return (
    <dl className="grid gap-y-2 text-[13.5px]" style={{ gridTemplateColumns: `${w}px 1fr` }}>
      {rows.map(([k, v]) => (
        <React.Fragment key={k}>
          <dt className="text-muted">{k}</dt>
          <dd className="text-ink break-words">{v}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}

export function Drawer({ open, onClose, title, children, width = 640 }: { open: boolean; onClose: () => void; title: React.ReactNode; children: React.ReactNode; width?: number }) {
  useEffect(() => {
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/30" onClick={onClose}>
      <aside className="h-full bg-white shadow-2xl flex flex-col" style={{ width: `min(${width}px, 100vw)` }} onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <div className="flex items-center justify-between gap-3 px-5 py-4 border-b border-line">
          <div className="font-semibold text-[15.5px] min-w-0 truncate">{title}</div>
          <button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="flex-1 overflow-y-auto p-5">{children}</div>
      </aside>
    </div>
  );
}

export function Modal({ open, onClose, title, children, width = 560 }: { open: boolean; onClose: () => void; title: React.ReactNode; children: React.ReactNode; width?: number }) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4" onClick={onClose}>
      <div className="card w-full max-h-[90vh] overflow-y-auto" style={{ maxWidth: width }} onClick={(e) => e.stopPropagation()} role="dialog" aria-modal="true">
        <div className="card-h"><div className="card-t">{title}</div><button className="btn btn-ghost btn-sm" onClick={onClose} aria-label="Close">✕</button></div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export function Bars({ data, color = "#1E3A5F", labelWidth = 120 }: { data: { label: string; value: number; color?: string }[]; color?: string; labelWidth?: number }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <div className="px-5 py-4 space-y-2.5">
      {data.map((d) => (
        <div key={d.label} className="flex items-center gap-3 text-[13px]">
          <div className="text-muted truncate" style={{ width: labelWidth }} title={d.label}>{d.label}</div>
          <div className="flex-1 h-2.5 rounded-full bg-slate-100"><div className="h-full rounded-full" style={{ width: `${(d.value / max) * 100}%`, background: d.color ?? color }} /></div>
          <div className="w-6 text-right font-medium">{d.value}</div>
        </div>
      ))}
      {!data.length && <Empty>Nothing yet.</Empty>}
    </div>
  );
}

/* Render "text [1] more [2]" with clickable citation markers. */
export function Cited({ text, onCite }: { text: string; onCite?: (n: number) => void }) {
  const parts = text.split(/(\[\d+\])/g);
  return (
    <>
      {parts.map((p, i) => {
        const m = p.match(/^\[(\d+)\]$/);
        if (m) return <button key={i} className="cite" onClick={() => onCite?.(Number(m[1]))} aria-label={`Source ${m[1]}`}>{m[1]}</button>;
        return <React.Fragment key={i}>{p}</React.Fragment>;
      })}
    </>
  );
}

const STALE_MS = 30_000;

/* Load data for a page. The result is cached under the request URL: a page that is shown again,
   or reloaded, renders the cached data at once and refreshes it in the background. Any change made
   anywhere in Echo (this tab or another) refreshes visible pages; hidden pages refresh when shown. */
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): { data: T | null; error: string; loading: boolean; reload: () => void; setData: (d: T) => void } {
  const active = useContext(PageActive);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const key = useMemo(() => captureGets(fn).join(" ") || null, deps);
  const first = key ? cached<T>(key) : undefined;
  const [data, setDataState] = useState<T | null>(first ? first.data : null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(!first);
  const [tick, setTick] = useState(0);
  const version = useSyncExternalStore(subscribe, getVersion);
  const last = useRef<{ key: string | null; version: number; tick: number; at: number } | null>(null);
  const shownKey = useRef(key);

  useEffect(() => {
    if (shownKey.current !== key) {  // new filters: show what is cached for them, if anything
      shownKey.current = key;
      const c = key ? cached<T>(key) : undefined;
      setDataState(c ? c.data : null);
      setLoading(!c);
      setError("");
    }
    if (!active) return;
    const l = last.current;
    const due = !l || l.key !== key || l.version !== version || l.tick !== tick || Date.now() - l.at > STALE_MS;
    if (!due) return;
    last.current = { key, version, tick, at: Date.now() };
    let live = true;
    let done = false;
    if (!(key && cached(key))) setLoading(true);
    fn().then((d) => { if (key) remember(key, d); if (live) { setDataState(d); setError(""); } })
      .catch((e) => { if (live) setError(e.message || String(e)); })
      .finally(() => { done = true; if (live) setLoading(false); });
    return () => { live = false; if (!done) last.current = null; };  // interrupted: fetch again when shown
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, version, tick, active]);

  return {
    data, error, loading, reload: () => setTick((t) => t + 1),
    setData: (d: T) => { setDataState(d); if (key) remember(key, d); },
  };
}
