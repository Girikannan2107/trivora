import { useEffect, useRef, useState } from "react";
import { AlertTriangle, FileText, Radar, ShieldAlert, X } from "lucide-react";
import { api } from "./api";
import { useNav } from "./App";
import { Chip, cx, fmtDate } from "./ui";

export type Evidence = { filename: string; date: string; span: string; document_id?: string };
export type Item = { claim: string; confidence: number; label: "fact" | "possible"; evidence: Evidence[]; implicit?: boolean; [k: string]: any };
export type Envelope = {
  mode: string; summary: string; items: Item[]; existing_feature_output: any; warnings: string[]; not_found: string[];
  data?: any; verdict?: string; self_check?: string;
};

export function EvidenceList({ ev }: { ev: Evidence[] }) {
  const { go } = useNav();
  return (
    <div className="mt-1.5 space-y-1">
      {ev.map((e, i) => (
        <button key={i} className="flex items-start gap-1.5 text-left text-[12px] text-muted hover:text-brand w-full"
          onClick={() => e.document_id && go(`/library?doc=${e.document_id}`)}>
          <FileText size={13} className="mt-0.5 shrink-0" />
          <span><span className="mono">{e.filename}</span> · {fmtDate(e.date)}{e.span ? <> — “{e.span.slice(0, 160)}{e.span.length > 160 ? "…" : ""}”</> : null}</span>
        </button>
      ))}
    </div>
  );
}

export function ConfidenceChip({ it }: { it: Item }) {
  return (
    <>
      <Chip tone={it.label === "fact" ? "green" : "amber"}>{it.label === "fact" ? "fact" : "possible"} · {Math.round(it.confidence * 100)}%</Chip>
      {it.implicit && <Chip tone="violet">implicit</Chip>}
    </>
  );
}

export function ItemCard({ it, children, onDismiss }: { it: Item; children?: React.ReactNode; onDismiss?: () => void }) {
  return (
    <div className="rounded-[4px] border border-line p-3 bg-white">
      <div className="flex flex-wrap items-center gap-1.5 mb-1">
        <ConfidenceChip it={it} />{children}
        {onDismiss && <button className="ml-auto text-faint hover:text-ink" onClick={onDismiss} aria-label="Dismiss"><X size={15} /></button>}
      </div>
      <div className="text-[13.5px] whitespace-pre-line">{it.claim}</div>
      <EvidenceList ev={it.evidence} />
    </div>
  );
}

export function EnvelopeView({ env, title }: { env: Envelope; title?: string }) {
  return (
    <div className="space-y-2">
      {title && <div className="text-[12px] uppercase tracking-wide text-faint font-semibold">{title}</div>}
      <div className="text-[13.5px] font-medium">{env.summary}</div>
      {env.items.map((it, i) => <ItemCard key={i} it={it}>{it.step && <Chip tone="brand">{String(it.step).replace(/_/g, " ")}</Chip>}</ItemCard>)}
      {!!env.not_found?.length && <div className="text-[12.5px] text-muted">Not found in knowledge base: {env.not_found.map((n) => n.replace(/_/g, " ")).join(", ")}</div>}
      {env.warnings?.map((w, i) => <div key={i} className="text-[12.5px] text-warn">{w}</div>)}
      {env.self_check && <div className="text-[12px] text-faint">{env.self_check}</div>}
    </div>
  );
}

/** F1 + F2a: checks a draft while the user types (≥12 words, or after a 1.5 s pause). */
export function RadarPanel({ text, compact }: { text: string; compact?: boolean }) {
  const [env, setEnv] = useState<Envelope | null>(null);
  const [busy, setBusy] = useState(false);
  const [dismissed, setDismissed] = useState<Set<string>>(new Set());
  const session = useRef(`s-${Math.random().toString(36).slice(2, 10)}`);
  const timer = useRef<number | undefined>();
  const lastSent = useRef("");
  useEffect(() => {
    window.clearTimeout(timer.current);
    const words = text.trim().split(/\s+/).filter(Boolean).length;
    if (words < 4) { setEnv(null); return; }
    const send = (paused: boolean) => {
      if (text === lastSent.current) return;
      lastSent.current = text;
      setBusy(true);
      api.post("/api/radar", { text, session_id: session.current, paused })
        .then((e: Envelope) => setEnv((prev) => {
          if (!prev) return e;
          // keep earlier alerts visible (max 3) when a new check is throttled
          const keep = prev.items.filter((p) => !e.items.some((n) => n.claim_id === p.claim_id));
          return { ...e, items: [...e.items, ...keep].slice(0, 3) };
        }))
        .catch(() => {}).finally(() => setBusy(false));
    };
    if (words >= 12) timer.current = window.setTimeout(() => send(false), 400);
    else timer.current = window.setTimeout(() => send(true), 1500);
    return () => window.clearTimeout(timer.current);
  }, [text]);
  const dismiss = (id: string) => {
    setDismissed((d) => new Set(d).add(id));
    api.post("/api/radar/dismiss", { session_id: session.current, claim_id: id }).catch(() => {});
  };
  const items = (env?.items || []).filter((i) => !dismissed.has(i.claim_id)).slice(0, 3);
  if (!env && !busy) return compact ? null : <div className="text-[12.5px] text-faint flex items-center gap-1.5"><Radar size={14} />The radar checks your draft against the hub's memory as you type.</div>;
  return (
    <div className="space-y-2" aria-live="polite">
      <div className="flex items-center gap-1.5 text-[12.5px] text-muted"><Radar size={14} className={cx(busy && "animate-pulse text-brand")} />
        {busy ? "Checking the hub's memory…" : env?.summary}</div>
      {items.map((it) => (
        <ItemCard key={it.claim_id} it={it} onDismiss={() => dismiss(it.claim_id)}>
          {it.feature === "F1" ? <Chip tone="brand"><span className="inline-flex items-center gap-1"><AlertTriangle size={12} />Déjà vu · {it.how_long_ago}</span></Chip>
            : <Chip tone="red"><span className="inline-flex items-center gap-1"><ShieldAlert size={12} />Guardrail · {String(it.type).replace(/_/g, " ")}</span></Chip>}
        </ItemCard>
      ))}
      {env?.warnings?.map((w, i) => <div key={i} className="text-[12px] text-faint">{w}</div>)}
    </div>
  );
}

/** New sections attached beside an unchanged Ask Echo answer. */
export function AskExtras({ extras }: { extras: any }) {
  if (!extras) return null;
  const env: Envelope | undefined = extras.autopsy || extras.bus_factor || extras.replay;
  if (!env || !env.items?.length) return null;
  const title = extras.autopsy ? `Decision autopsy${env.verdict ? ` · ${env.verdict}` : ""}` : extras.bus_factor ? "Bus factor" : "Project replay";
  return (
    <details className="mt-2 rounded-[4px] border border-line bg-slate-50 px-4 py-3">
      <summary className="cursor-pointer text-[13px] font-medium text-brand">{title}</summary>
      <div className="mt-2"><EnvelopeView env={env} /></div>
    </details>
  );
}
