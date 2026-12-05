import React, { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  FileText,
  FolderGit2,
  GitBranch,
  History,
  Radar,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { api } from "../api";
import type { DejaVuAlertCard, DejaVuResponse } from "../types";

const PRESET_SCENARIOS = [
  {
    label: "Cohort-05 Instant Digital Credit (No Physical KYC)",
    project: "PayRail-Cohort-05",
    query:
      "Our Cohort-05 FinTech startup wants to launch instant Account Aggregator digital credit underwriting without physical KYC for rural merchants.",
  },
  {
    label: "Clinic Tablet Offline Sync Drops",
    project: "GramCare-Cohort-05",
    query:
      "Rural clinic tablets are dropping offline syncs mid-consultation and creating duplicate patient records.",
  },
  {
    label: "Regional Tamil Farmer Voice Onboarding 3G Timeouts",
    project: "KrishiVoice-Cohort-05",
    query:
      "Voice onboarding for Tamil farmers is timing out over low-bandwidth 3G rural connections.",
  },
];

function StatusBadge({ status }: { status: DejaVuAlertCard["status"] }) {
  const styles: Record<string, string> = {
    ACTIVE: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
    SUPERSEDED: "bg-amber-500/15 text-amber-300 border-amber-500/30",
    REVOKED_CANDIDATE: "bg-indigo-500/20 text-indigo-300 border-indigo-400/40",
  };
  return (
    <span className={`px-2.5 py-0.5 text-xs font-medium rounded-full border ${styles[status] || styles.ACTIVE}`}>
      {status}
    </span>
  );
}

function TypeBadge({ type }: { type: DejaVuAlertCard["memory_type"] }) {
  const styles: Record<string, string> = {
    DECISION: "bg-sky-500/15 text-sky-300 border-sky-500/30",
    REJECTED_DECISION: "bg-rose-500/15 text-rose-300 border-rose-500/30",
    PROBLEM_SOLUTION: "bg-teal-500/15 text-teal-300 border-teal-500/30",
    CONSTRAINT_CHANGE: "bg-violet-500/15 text-violet-300 border-violet-500/30",
  };
  return (
    <span className={`px-2.5 py-0.5 text-xs font-mono rounded-full border ${styles[type] || styles.DECISION}`}>
      {type}
    </span>
  );
}

export const DejaVuRadarTab: React.FC = () => {
  const [currentProject, setCurrentProject] = useState(PRESET_SCENARIOS[0].project);
  const [queryText, setQueryText] = useState(PRESET_SCENARIOS[0].query);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<DejaVuResponse | null>(null);

  const runRadar = async (project: string, query: string) => {
    if (query.trim().length < 3) return;
    setLoading(true);
    setError(null);
    try {
      const data = await api.checkDejaVu(project, query, 5);
      setResult(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to query Déjà Vu Radar.");
    } finally {
      setLoading(false);
    }
  };

  // Trigger live check on preset click or debounced typing
  useEffect(() => {
    const timer = setTimeout(() => {
      if (queryText.trim().length >= 8) {
        void runRadar(currentProject, queryText);
      }
    }, 450);
    return () => clearTimeout(timer);
  }, [currentProject, queryText]);

  return (
    <div className="space-y-6">
      {/* Hero Input Card */}
      <div className="rounded-2xl border border-slate-800 bg-gradient-to-br from-slate-900 via-slate-900 to-indigo-950/30 p-6 shadow-xl">
        <div className="flex flex-wrap items-center justify-between gap-4 mb-4">
          <div className="flex items-center gap-3">
            <div className="p-2.5 rounded-xl bg-indigo-500/15 border border-indigo-500/30 text-indigo-400">
              <Radar className="w-6 h-6" />
            </div>
            <div>
              <h2 className="text-lg font-semibold text-white">
                Current Startup Pitch / Founder Blocker / Mentor Review
              </h2>
              <p className="text-sm text-slate-400">
                Enter a startup proposal, regulatory hurdle, or technical blocker — Echo scans all past cohorts in real time.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <label className="text-xs uppercase tracking-wider text-slate-400">Startup / Cohort:</label>
            <input
              type="text"
              value={currentProject}
              onChange={(e) => setCurrentProject(e.target.value)}
              className="px-3 py-1.5 rounded-lg bg-slate-950 border border-slate-700 text-sm text-slate-100 focus:outline-none focus:border-indigo-500"
              placeholder="Startup / Cohort"
            />
          </div>
        </div>

        <div className="relative">
          <textarea
            rows={3}
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            placeholder="Describe what your team is debating or debugging right now..."
            className="w-full rounded-xl bg-slate-950/90 border border-slate-700/80 p-4 pr-36 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:ring-2 focus:ring-indigo-500/50 focus:border-indigo-500"
          />
          <button
            onClick={() => void runRadar(currentProject, queryText)}
            disabled={loading || queryText.trim().length < 3}
            className="absolute right-3 bottom-3 inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-medium text-white transition"
          >
            {loading ? <RefreshCw className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
            Scan Memory
          </button>
        </div>

        {/* Preset Scenario Pills */}
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-xs font-medium text-slate-400 mr-1">Preset scenarios:</span>
          {PRESET_SCENARIOS.map((preset) => (
            <button
              key={preset.label}
              onClick={() => {
                setCurrentProject(preset.project);
                setQueryText(preset.query);
              }}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition ${
                queryText === preset.query
                  ? "bg-indigo-500/20 border-indigo-400/50 text-indigo-200"
                  : "bg-slate-900/80 border-slate-700/80 text-slate-300 hover:border-slate-500 hover:text-white"
              }`}
            >
              {preset.label}
            </button>
          ))}
        </div>
      </div>

      {error && (
        <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-sm text-rose-200">
          {error}
        </div>
      )}

      {/* Summary Banner */}
      {result && (
        <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-slate-800 bg-slate-900/70 px-5 py-3.5">
          <div className="flex items-center gap-3">
            {result.deja_vu_detected ? (
              <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-amber-500/15 border border-amber-500/40 text-amber-300 text-xs font-semibold">
                <AlertTriangle className="w-4 h-4" />
                INSTITUTIONAL DÉJÀ VU DETECTED
              </span>
            ) : (
              <span className="inline-flex items-center gap-2 px-3 py-1 rounded-full bg-slate-800 border border-slate-700 text-slate-300 text-xs font-medium">
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                No High-Overlap Déjà Vu Match
              </span>
            )}
            <span className="text-sm text-slate-300">
              Matched across{" "}
              <strong className="text-white">{result.documents_referenced_count}</strong> document(s) &amp;{" "}
              <strong className="text-white">{result.projects_referenced_count}</strong> project(s)
            </span>
          </div>
          <div className="text-xs font-mono text-slate-400">
            Top Hybrid Relevance:{" "}
            <span className="text-indigo-300 font-semibold">{result.top_relevance_score.toFixed(2)}</span>
          </div>
        </div>
      )}

      {/* Alert Cards */}
      <div className="space-y-4">
        {result?.alerts.map((alert) => (
          <div
            key={alert.memory_id}
            className="rounded-2xl border border-slate-800 bg-slate-900/90 p-6 shadow-lg hover:border-indigo-500/40 transition"
          >
            {/* Card Header */}
            <div className="flex flex-wrap items-start justify-between gap-4 pb-4 border-b border-slate-800">
              <div className="space-y-1.5">
                <div className="flex flex-wrap items-center gap-2">
                  <TypeBadge type={alert.memory_type} />
                  <StatusBadge status={alert.status} />
                  {alert.original_language !== "en" && (
                    <span className="px-2 py-0.5 text-xs rounded-full bg-fuchsia-500/15 text-fuchsia-300 border border-fuchsia-500/30">
                      Translated from {alert.original_language}
                    </span>
                  )}
                </div>
                <h3 className="text-base font-semibold text-white">{alert.past_match}</h3>
                <div className="flex flex-wrap items-center gap-4 text-xs text-slate-400">
                  <span className="inline-flex items-center gap-1">
                    <FolderGit2 className="w-3.5 h-3.5 text-indigo-400" />
                    {alert.past_project} ({alert.past_team})
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <History className="w-3.5 h-3.5 text-slate-400" />
                    {new Date(alert.past_date).toLocaleDateString()}
                  </span>
                  <span className="inline-flex items-center gap-1 text-slate-300">
                    <FileText className="w-3.5 h-3.5 text-sky-400" />
                    {alert.source_doc_title}
                  </span>
                </div>
              </div>

              {/* Relevance Score Pill */}
              <div className="text-right bg-slate-950/80 border border-slate-800 rounded-xl px-4 py-2.5">
                <div className="text-[11px] uppercase tracking-wider text-slate-400">Relevance</div>
                <div className="text-2xl font-bold font-mono text-indigo-400">
                  {alert.relevance_score.toFixed(2)}
                </div>
                <div className="text-[10px] font-mono text-slate-500 mt-0.5">
                  vec {alert.score_breakdown.pgvector_similarity.toFixed(2)} • kw{" "}
                  {alert.score_breakdown.keyword_overlap.toFixed(2)} • graph{" "}
                  {alert.score_breakdown.graph_edge_boost.toFixed(2)}
                </div>
              </div>
            </div>

            {/* 3-Column Institutional Context */}
            <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-4">
              <div className="rounded-xl bg-slate-950/70 border border-slate-800/80 p-4">
                <div className="text-xs font-semibold uppercase tracking-wider text-rose-300 mb-1.5">
                  Why It Happened Then
                </div>
                <p className="text-sm text-slate-300 leading-relaxed">{alert.why_it_happened_then}</p>
              </div>

              <div className="rounded-xl bg-slate-950/70 border border-slate-800/80 p-4">
                <div className="text-xs font-semibold uppercase tracking-wider text-amber-300 mb-1.5">
                  What Has Changed Since
                </div>
                <p className="text-sm text-slate-300 leading-relaxed">{alert.what_has_changed_since}</p>
              </div>

              <div className="rounded-xl bg-indigo-950/30 border border-indigo-500/30 p-4">
                <div className="text-xs font-semibold uppercase tracking-wider text-indigo-300 mb-1.5">
                  Recommended Action
                </div>
                <p className="text-sm text-indigo-100 leading-relaxed">{alert.recommended_action}</p>
              </div>
            </div>

            {/* Connected Evolution Edges */}
            {alert.evolution_edges.length > 0 && (
              <div className="mt-4 pt-3 border-t border-slate-800/80">
                <div className="flex items-center gap-2 text-xs font-medium text-slate-400 mb-2">
                  <GitBranch className="w-3.5 h-3.5 text-indigo-400" />
                  Causal Evolution Edges ({alert.evolution_edges.length})
                </div>
                <div className="space-y-2">
                  {alert.evolution_edges.map((edge) => (
                    <div
                      key={edge.edge_id}
                      className="flex flex-wrap items-center gap-2 text-xs bg-slate-950/60 border border-slate-800 rounded-lg px-3 py-2"
                    >
                      <span className="px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-300 font-mono">
                        {edge.relation_type}
                      </span>
                      <ArrowRight className="w-3.5 h-3.5 text-slate-500" />
                      <span className="text-slate-200 font-medium">{edge.related_summary}</span>
                      <span className="text-slate-500">
                        ({edge.related_project} • {new Date(edge.related_date).toLocaleDateString()})
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        ))}

        {result && result.alerts.length === 0 && (
          <div className="rounded-2xl border border-dashed border-slate-800 bg-slate-900/40 p-10 text-center text-slate-400">
            No matching institutional memories found yet. Try another query or ingest new project artifacts.
          </div>
        )}
      </div>
    </div>
  );
};
