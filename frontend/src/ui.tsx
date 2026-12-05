/* Shared building blocks, in SENTRA's console style: flat white cards on warm grey,
   thin rules, mono meta text, navy primary actions, coloured state chips. */
import React, { useEffect, useState } from "react";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export function fmtDate(iso?: string | null, withTime = false): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const date = d.toLocaleDateString("en-GB", { day: "2-digit", month: "short", year: "numeric" });
  return withTime ? `${date}, ${d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : date;
}
export function fmtTime(iso?: string | null): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });
}
export function ago(iso?: string | null): string {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 90) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} h ago`;
  return `${Math.round(s / 86400)} d ago`;
}

export const LANG: Record<string, string> = {
  en: "English", hi: "Hindi", ta: "Tamil", te: "Telugu", kn: "Kannada", ml: "Malayalam", bn: "Bengali",
  gu: "Gujarati", "ta-Latn": "Tamil-English", "hi-Latn": "Hindi-English",
};
export const TYPE_LABEL: Record<string, string> = {
  DECISION: "Decision", REJECTED_DECISION: "Rejected", PROBLEM_SOLUTION: "Problem → fix", CONSTRAINT_CHANGE: "Constraint change",
};
export const TYPE_COLOR: Record<string, string> = {
  DECISION: "#1f3a5f", REJECTED_DECISION: "#d92d20", PROBLEM_SOLUTION: "#15803d", CONSTRAINT_CHANGE: "#6d28d9",
};

export function PageHead({ title, sub, right }: { title: string; sub?: React.ReactNode; right?: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3 mb-3">
      <div>
        <h1 className="text-[22px] font-bold leading-tight text-ink">{title}</h1>
        {sub && <div className="mono text-[11.5px] text-faint mt-0.5">{sub}</div>}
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
          <div className="flex items-baseline gap-2 min-w-0">
            <h2 className="card-t truncate">{title}</h2>
            {sub && <span className="text-[12px] text-faint truncate">{sub}</span>}
          </div>
          {right}
        </div>
      )}
      <div className={cx("min-h-0", bodyClass)}>{children}</div>
    </section>
  );
}

export function Kpis({ items }: { items: { label: string; value: React.ReactNode; sub?: React.ReactNode; tone?: "crit" | "good" | "amber" }[] }) {
  return (
    <div className="card grid mb-3" style={{ gridTemplateColumns: `repeat(${items.length}, minmax(0, 1fr))` }}>
      {items.map((k, i) => (
        <div key={i} className={cx("px-4 py-3", i > 0 && "border-l border-line")}>
          <div className="text-[12.5px] text-muted">{k.label}</div>
          <div className="flex items-center gap-1.5 mt-1">
            {k.tone === "crit" && <span className="text-crit text-[15px]">▲</span>}
            {k.tone === "good" && <span className="text-good text-[15px]">◆</span>}
            {k.tone === "amber" && <span className="text-amber text-[15px]">◆</span>}
            <span className="text-[30px] leading-none font-bold text-ink">{k.value}</span>
          </div>
          {k.sub && <div className="text-[11.5px] text-faint mt-1.5">{k.sub}</div>}
        </div>
      ))}
    </div>
  );
}

const CHIP: Record<string, string> = {
  navy: "bg-[#eaf0f8] border-[#c3d3e8] text-navy",
  red: "bg-[#fdecea] border-[#f5c2bd] text-crit",
  green: "bg-[#e9f6ee] border-[#b9e2c8] text-good",
  amber: "bg-[#fff6e0] border-[#f3d79b] text-[#a85d00]",
  violet: "bg-[#f1ecfb] border-[#d6c8f3] text-violet",
  grey: "bg-[#f3f3f0] border-line2 text-muted",
  dark: "bg-[#1f2a37] border-[#1f2a37] text-white",
  blue: "bg-[#e8f1ff] border-[#b7d0f7] text-[#1d4ed8]",
};
export function Chip({ tone = "grey", children, className, mono }: { tone?: keyof typeof CHIP; children: React.ReactNode; className?: string; mono?: boolean }) {
  return <span className={cx("chip", CHIP[tone], mono && "font-mono font-normal", className)}>{children}</span>;
}

export function TypeChip({ type }: { type: string }) {
  const tone = ({ DECISION: "navy", REJECTED_DECISION: "red", PROBLEM_SOLUTION: "green", CONSTRAINT_CHANGE: "violet" } as const)[type as "DECISION"] ?? "grey";
  return <Chip tone={tone}>{TYPE_LABEL[type] ?? type}</Chip>;
}
export function StatusChip({ status }: { status: string }) {
  if (status === "ACTIVE") return <Chip tone="grey">Active</Chip>;
  if (status === "SUPERSEDED") return <Chip tone="amber">Superseded</Chip>;
  if (status === "REVOKED_CANDIDATE") return <Chip tone="green">Worth revisiting</Chip>;
  return <Chip>{status}</Chip>;
}
export function StateChip({ state }: { state: string }) {
  const m: Record<string, [keyof typeof CHIP, string]> = {
    open: ["blue", "Awaiting review"], need_info: ["amber", "Needs info"], confirmed: ["green", "✓ Confirmed"],
    rejected: ["red", "✕ Rejected"], closed: ["grey", "Closed · moot"],
  };
  const [t, l] = m[state] ?? ["grey", state];
  return <Chip tone={t}>{l}</Chip>;
}
export function StepChip({ status }: { status: string }) {
  const m: Record<string, [keyof typeof CHIP, string]> = {
    completed: ["green", "✓ Completed"], skipped: ["grey", "– Skipped"], stubbed: ["amber", "◆ Fallback"],
    failed: ["red", "✕ Failed"], unavailable: ["red", "✕ Unavailable"], FINISHED: ["green", "Finished"],
    FAILED: ["red", "Failed"], RUNNING: ["blue", "Running"],
  };
  const [t, l] = m[status] ?? ["grey", status];
  return <Chip tone={t}>{l}</Chip>;
}
export function EngineChip({ state }: { state: string }) {
  const m: Record<string, [keyof typeof CHIP, string]> = {
    ready: ["green", "✓ Ready"], fallback: ["amber", "◆ Fallback"], off: ["grey", "Off"],
    unavailable: ["red", "✕ Unavailable"], warning: ["amber", "◆ Not reached"],
  };
  const [t, l] = m[state] ?? ["grey", state];
  return <Chip tone={t}>{l}</Chip>;
}

export function ScoreBar({ value, max = 100 }: { value: number; max?: number }) {
  const pct = Math.max(0, Math.min(1, value / max));
  const color = pct >= 0.7 ? "#d92d20" : pct >= 0.45 ? "#f59e0b" : "#1f3a5f";
  return (
    <span className="inline-flex items-center gap-2">
      <b className="mono text-[13px] w-7 text-right" style={{ color }}>{Math.round(value)}</b>
      <span className="h-[3px] w-10 bg-[#eee] rounded"><span className="block h-full rounded" style={{ width: `${pct * 100}%`, background: color }} /></span>
    </span>
  );
}

export function Empty({ children }: { children: React.ReactNode }) {
  return <div className="px-4 py-8 text-center text-[13px] text-faint">{children}</div>;
}
export function Loading() {
  return <div className="px-4 py-10 text-center text-[13px] text-faint mono">loading…</div>;
}
export function ErrorBox({ error }: { error: string }) {
  return <div className="card border-[#f5c2bd] bg-[#fdf3f2] px-4 py-3 text-[13px] text-crit mb-3">{error}</div>;
}
export function Notice({ tone = "navy", children }: { tone?: "navy" | "green" | "amber" | "red"; children: React.ReactNode }) {
  const c = {
    navy: "border-[#c3d3e8] bg-[#f2f6fb] text-navy", green: "border-[#b9e2c8] bg-[#eff9f2] text-good",
    amber: "border-[#f3d79b] bg-[#fffaf0] text-[#8a4b00]", red: "border-[#f5c2bd] bg-[#fdf3f2] text-crit",
  }[tone];
  return <div className={cx("border rounded-[3px] px-4 py-2.5 text-[13.5px] mb-3", c)}>{children}</div>;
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
    <div className="flex border-b border-line px-2">
      {options.map((o) => (
        <button key={o.value} onClick={() => onChange(o.value)}
          className={cx("px-3 py-2.5 text-[13.5px] -mb-px border-b-2", o.value === value ? "border-navy text-ink font-medium" : "border-transparent text-muted hover:text-ink")}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Rows({ rows }: { rows: [string, React.ReactNode][] }) {
  return (
    <dl className="grid grid-cols-[120px_1fr] gap-y-2 text-[13.5px]">
      {rows.map(([k, v]) => (
        <React.Fragment key={k}>
          <dt className="text-muted">{k}</dt>
          <dd className="mono text-[13px] text-ink break-words">{v}</dd>
        </React.Fragment>
      ))}
    </dl>
  );
}

/* ---- charts (plain SVG) ---- */
export function HBars({ data, color = "#1f3a5f", labelWidth = 150 }: { data: { label: string; value: number; color?: string }[]; color?: string; labelWidth?: number }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <div className="px-4 py-3 space-y-2">
      {data.map((d) => (
        <div key={d.label} className="flex items-center gap-2 text-[12.5px]">
          <div className="text-right text-muted truncate" style={{ width: labelWidth }} title={d.label}>{d.label}</div>
          <div className="flex-1 h-3 bg-[#f3f3f0]"><div className="h-full" style={{ width: `${(d.value / max) * 100}%`, background: d.color ?? color }} /></div>
          <div className="mono w-6 text-right">{d.value}</div>
        </div>
      ))}
      {!data.length && <Empty>No data in this range.</Empty>}
    </div>
  );
}

export function LineChart({ series, labels, height = 220, kind = "line" }: {
  series: { name: string; color: string; values: number[]; dashed?: boolean }[]; labels: string[]; height?: number; kind?: "line" | "bar";
}) {
  const W = 760, H = height, P = { l: 34, r: 12, t: 12, b: 28 };
  const max = Math.max(1, ...series.flatMap((s) => s.values));
  const n = labels.length;
  const x = (i: number) => P.l + (n <= 1 ? 0 : (i * (W - P.l - P.r)) / (n - 1));
  const y = (v: number) => H - P.b - (v / max) * (H - P.t - P.b);
  const ticks = [0, Math.ceil(max / 2), max];
  const bw = (W - P.l - P.r) / Math.max(n, 1) / (series.length + 1);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-auto">
      {ticks.map((t) => (
        <g key={t}><line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} stroke="#ececE7" /><text x={P.l - 6} y={y(t) + 4} fontSize="10" textAnchor="end" fill="#a3a39c" fontFamily="JetBrains Mono">{t}</text></g>
      ))}
      {labels.map((l, i) => (i % Math.ceil(n / 8) === 0 || i === n - 1) && (
        <text key={i} x={x(i)} y={H - 8} fontSize="10" textAnchor="middle" fill="#a3a39c" fontFamily="JetBrains Mono">{l}</text>
      ))}
      {series.map((s, si) => kind === "bar"
        ? s.values.map((v, i) => <rect key={`${si}-${i}`} x={x(i) - (bw * series.length) / 2 + si * bw} y={y(v)} width={bw * 0.9} height={H - P.b - y(v)} fill={s.color} />)
        : <polyline key={s.name} fill="none" stroke={s.color} strokeWidth={2} strokeDasharray={s.dashed ? "5 4" : undefined}
            points={s.values.map((v, i) => `${x(i)},${y(v)}`).join(" ")} />)}
    </svg>
  );
}

export function Radar({ axes, values, compare }: { axes: string[]; values: number[]; compare?: number[] }) {
  const S = 300, c = S / 2, R = 105;
  const max = Math.max(1, ...values, ...(compare ?? []));
  const pt = (i: number, v: number) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / axes.length;
    return [c + Math.cos(a) * R * (v / max), c + Math.sin(a) * R * (v / max)];
  };
  const poly = (vals: number[]) => vals.map((v, i) => pt(i, v).join(",")).join(" ");
  return (
    <svg viewBox={`0 0 ${S} ${S}`} className="w-full max-w-[360px] mx-auto">
      {[0.25, 0.5, 0.75, 1].map((f) => <polygon key={f} points={poly(axes.map(() => max * f))} fill="none" stroke="#e5e5df" />)}
      {axes.map((a, i) => {
        const [x, y] = pt(i, max * 1.22);
        const [x2, y2] = pt(i, max);
        return (<g key={a}><line x1={c} y1={c} x2={x2} y2={y2} stroke="#ececE7" /><text x={x} y={y} fontSize="10.5" textAnchor="middle" fill="#5f5f59">{a}</text></g>);
      })}
      {compare && <polygon points={poly(compare)} fill="#1f3a5f22" stroke="#1f3a5f" strokeWidth={1.5} />}
      <polygon points={poly(values)} fill="#d92d2033" stroke="#d92d20" strokeWidth={1.5} />
    </svg>
  );
}

export function useAsync<T>(fn: () => Promise<T>, deps: unknown[]): { data: T | null; error: string; loading: boolean; reload: () => void; setData: (d: T) => void } {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setLoading(true);
    fn().then((d) => { if (live) { setData(d); setError(""); } })
      .catch((e) => { if (live) setError(e.message || String(e)); })
      .finally(() => { if (live) setLoading(false); });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { data, error, loading, reload: () => setTick((t) => t + 1), setData };
}
