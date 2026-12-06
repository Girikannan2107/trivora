import { useEffect, useRef, useState } from "react";

/* Small SVG charts in Sentra's style (ui5/charts.py): light dashed grid, grey ticks, navy bars with rounded ends,
   a spider chart with rings at round counts and faint filled polygons. No chart library: values tween with
   requestAnimationFrame so the charts move when the data behind them changes. */

export const CHART = { grid: "#F0F0F0", ring: "#E5E7EB", tick: "#9CA3AF", label: "#6B7280", navy: "#1E3A5F",
  red: "#DC2626", grey: "#9CA3AF", amber: "#CD881A" };

/** Round axis ticks up to at least ``top`` (1, 2, 5 × 10^n steps). */
export function niceTicks(top: number, count = 4): number[] {
  const t = Math.max(1, top), raw = t / count, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * mag).find((s) => s >= raw) || raw;
  const out: number[] = [];
  for (let v = 0; v < t + step - 1e-9; v += step) out.push(Math.round(v * 100) / 100);
  return out;
}

/** The values, eased from what was shown before to what is asked now. */
export function useTween(target: number[], ms = 450): number[] {
  const [shown, setShown] = useState(target);
  const from = useRef(target), raf = useRef(0), key = target.join(",");
  useEffect(() => {
    const start = performance.now(), a = from.current, b = target;
    const step = (t: number) => {
      const p = Math.min(1, (t - start) / ms), e = 1 - (1 - p) ** 3;
      const v = b.map((x, i) => (a[i] ?? 0) + (x - (a[i] ?? 0)) * e);
      from.current = v; setShown(v);
      if (p < 1) raf.current = requestAnimationFrame(step);
    };
    cancelAnimationFrame(raf.current);
    raf.current = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf.current);
  }, [key]);  // eslint-disable-line react-hooks/exhaustive-deps
  return shown.length === target.length ? shown : target;
}

export type Series = { name: string; color: string; values: number[]; fill?: number; dash?: string };

/** A spider chart: one spoke per axis, one polygon per series, all on one scale so shapes compare honestly. */
export function RadarChart({ axes, series, size = 300, onAxis, dimmed = [], share = false }: {
  axes: { key: string; label: string }[]; series: Series[]; size?: number; onAxis?: (key: string) => void; dimmed?: string[];
  /** plot each series as its share of its own total (%), so profiles of different sizes compare */
  share?: boolean;
}) {
  const [hover, setHover] = useState(-1);
  const plotted = share ? series.map((s) => { const t = s.values.reduce((a, b) => a + b, 0) || 1; return s.values.map((v) => Math.round((1000 * v) / t) / 10); })
    : series.map((s) => s.values);
  const flat = useTween(plotted.flat());
  const n = axes.length, c = size / 2, R = size / 2 - 64;
  const top = Math.max(share ? 10 : 4, ...plotted.flat());
  const ticks = niceTicks(top, 4).filter((t) => t > 0), scale = ticks[ticks.length - 1] || 1;
  const pt = (i: number, share: number) => {
    const a = -Math.PI / 2 + (2 * Math.PI * i) / n;
    return [c + R * share * Math.cos(a), c + R * share * Math.sin(a)];
  };
  if (n < 3) return <div className="text-[12px] text-faint p-6 text-center">Not enough categories to draw.</div>;
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${size} ${size}`} className="w-full block max-w-[360px] mx-auto" style={{ overflow: "visible" }} role="img" aria-label="Spider chart">
        {ticks.map((t) => <polygon key={t} points={axes.map((_, i) => pt(i, t / scale).join(",")).join(" ")} fill="none" stroke={CHART.ring} />)}
        {axes.map((_, i) => { const [x, y] = pt(i, 1); return <line key={i} x1={c} y1={c} x2={x} y2={y} stroke={CHART.ring} />; })}
        {ticks.map((t) => { const [x, y] = pt(0, t / scale); return <text key={t} x={x + 4} y={y + 10} fontSize={9} fill={CHART.tick}>{t}{share ? "%" : ""}</text>; })}
        {series.map((s, si) => {
          const vals = flat.slice(si * n, si * n + n), pts = vals.map((v, i) => pt(i, Math.max(0, v) / scale));
          return <g key={s.name}>
            <polygon points={pts.map((p) => p.join(",")).join(" ")} fill={s.color} fillOpacity={s.fill ?? 0.18} stroke={s.color}
              strokeWidth={si === 0 ? 1 : 1.8} strokeDasharray={s.dash} strokeLinejoin="round" />
            {si > 0 && pts.map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={2.6} fill={s.color} />)}
          </g>;
        })}
        {axes.map((a, i) => {
          const [x, y] = pt(i, 1.16), anchor = Math.abs(x - c) < 8 ? "middle" : x > c ? "start" : "end";
          return <g key={a.key} style={{ cursor: onAxis ? "pointer" : undefined }} onClick={() => onAxis?.(a.key)}
            onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(-1)}>
            <line x1={c} y1={c} x2={pt(i, 1)[0]} y2={pt(i, 1)[1]} stroke="transparent" strokeWidth={14} />
            <text x={x} y={y + 4} fontSize={11} fontWeight={hover === i ? 700 : 500} textAnchor={anchor}
              fill={dimmed.includes(a.key) ? "#D1D5DB" : hover === i ? "#111827" : CHART.label}>{a.label}
              <tspan fill={CHART.tick} fontWeight={500}> {series[0]?.values[i] ?? ""}</tspan></text>
          </g>;
        })}
      </svg>
      {hover >= 0 && <div className="absolute top-1 left-1 bg-white border border-line rounded-[4px] shadow-sm px-2 py-1 text-[11.5px] pointer-events-none">
        <div className="font-semibold mb-0.5">{axes[hover].label}</div>
        {series.map((s) => <div key={s.name} className="flex items-center gap-1.5"><span className="w-2 h-2 rounded-full" style={{ background: s.color }} />{s.name}: <b>{s.values[hover]}</b>{share ? ` (${plotted[series.indexOf(s)][hover]}%)` : ""}</div>)}
      </div>}
      <div className="flex flex-wrap justify-center gap-x-3 gap-y-1 text-[11.5px] text-muted mt-1">
        {series.map((s) => <span key={s.name} className="flex items-center gap-1">
          <svg width="16" height="8"><line x1="0" y1="4" x2="16" y2="4" stroke={s.color} strokeWidth="2" strokeDasharray={s.dash} /></svg>{s.name}</span>)}
      </div>
    </div>
  );
}

export type Bar = { key: string; label: string; value: number; color?: string; overlay?: number; hint?: string };

/** Horizontal bars over a value axis, labels on the left, dashed vertical grid; an optional amber overlay per bar. */
export function BarChart({ items, onBar, active, unit = "", overlayName = "" }: {
  items: Bar[]; onBar?: (key: string) => void; active?: string; unit?: string; overlayName?: string;
}) {
  const [hover, setHover] = useState(-1);
  const vals = useTween(items.flatMap((b) => [b.value, b.overlay || 0]));
  const row = 24, lw = 104, w = 300, plotW = w - lw - 22, h = items.length * row + 24;
  const ticks = niceTicks(Math.max(1, ...items.map((b) => b.value)), 4), top = ticks[ticks.length - 1] || 1;
  const x = (v: number) => lw + (plotW * v) / top;
  if (!items.length) return <div className="text-[12px] text-faint p-6 text-center">Nothing to show for this view.</div>;
  return (
    <div className="relative">
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full block" role="img" aria-label="Bar chart">
        {ticks.map((t) => <g key={t}><line x1={x(t)} x2={x(t)} y1={4} y2={h - 20} stroke={CHART.grid} strokeDasharray="3 3" />
          <text x={x(t)} y={h - 6} fontSize={9.5} fill={CHART.tick} textAnchor="middle">{t}</text></g>)}
        {items.map((b, i) => {
          const y = 6 + i * row, v = vals[2 * i] || 0, o = vals[2 * i + 1] || 0, on = !active || active === b.key;
          return <g key={b.key} style={{ cursor: onBar ? "pointer" : undefined }} opacity={on ? 1 : 0.35}
            onClick={() => onBar?.(b.key)} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(-1)}>
            <rect x={0} y={y} width={w} height={row} fill={hover === i ? "#F7F7F5" : "transparent"} />
            <text x={lw - 8} y={y + row / 2 + 4} fontSize={10.5} fill={hover === i ? "#111827" : CHART.label} textAnchor="end">
              {b.label.length > 16 ? b.label.slice(0, 15) + "…" : b.label}</text>
            <rect x={lw} y={y + (row - 11) / 2} width={Math.max(2, x(v) - lw)} height={11} rx={3} fill={b.color || CHART.navy} />
            {o > 0 && <rect x={lw} y={y + (row - 5) / 2} width={Math.max(2, x(o) - lw)} height={5} rx={2} fill={CHART.amber} />}
            <text x={x(v) + 5} y={y + row / 2 + 4} fontSize={10} fill={CHART.label}>{Math.round(v)}</text>
          </g>;
        })}
      </svg>
      {hover >= 0 && <div className="absolute right-1 top-1 bg-white border border-line rounded-[4px] shadow-sm px-2 py-1 text-[11.5px] pointer-events-none max-w-[220px]">
        <div className="font-semibold">{items[hover].label}</div>
        <div>{items[hover].value}{unit}{items[hover].overlay ? ` · ${items[hover].overlay} ${overlayName}` : ""}</div>
        {items[hover].hint && <div className="text-faint">{items[hover].hint}</div>}
      </div>}
    </div>
  );
}
