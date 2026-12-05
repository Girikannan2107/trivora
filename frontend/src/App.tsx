import React, { useEffect, useState } from "react";
import {
  Database,
  FileUp,
  GitBranch,
  MessageSquareQuote,
  Radar,
  RefreshCw,
} from "lucide-react";
import { api } from "./api";
import { DejaVuRadarTab } from "./components/DejaVuRadarTab";
import { GroundedChatTab } from "./components/GroundedChatTab";
import { IngestionPipelineTab } from "./components/IngestionPipelineTab";
import { MemoryGraphTab } from "./components/MemoryGraphTab";
import type { SystemStatusResponse } from "./types";

type TabId = "radar" | "ingest" | "graph" | "chat";

const TABS: { id: TabId; label: string; icon: React.ReactNode }[] = [
  { id: "radar", label: "Institutional Déjà Vu Radar", icon: <Radar className="w-4 h-4" /> },
  { id: "ingest", label: "Ingestion & Multilingual Pipeline", icon: <FileUp className="w-4 h-4" /> },
  { id: "graph", label: "Self-Updating Memory Graph", icon: <GitBranch className="w-4 h-4" /> },
  { id: "chat", label: "Grounded Memory Chat", icon: <MessageSquareQuote className="w-4 h-4" /> },
];

export function App() {
  const [activeTab, setActiveTab] = useState<TabId>("radar");
  const [status, setStatus] = useState<SystemStatusResponse | null>(null);
  const [backendError, setBackendError] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const loadStatus = async () => {
    try {
      const s = await api.getStatus();
      setStatus(s);
      setBackendError(null);
    } catch {
      setBackendError(
        "Backend API unreachable. Start FastAPI on port 8000 or set VITE_API_BASE_URL."
      );
    }
  };

  useEffect(() => {
    void loadStatus();
  }, [refreshKey]);

  const handleSeedReset = async () => {
    await api.seedDemo(true);
    setRefreshKey((k) => k + 1);
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Top Bar */}
      <header className="sticky top-0 z-20 border-b border-slate-800/90 bg-slate-950/90 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center shadow-lg shadow-indigo-500/20">
              <Radar className="w-5 h-5 text-white" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-lg font-bold tracking-tight text-white">
                  Project Echo
                </h1>
                <span className="px-2 py-0.5 text-[10px] font-mono uppercase rounded-md bg-indigo-500/15 text-indigo-300 border border-indigo-500/30">
                  Incubation Hub
                </span>
              </div>
              <p className="text-xs text-slate-400">
                Cohort Institutional Memory, Mentor Governance Ruleset &amp; Founder Déjà Vu Radar
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-3">
            {status && (
              <div className="flex items-center gap-2 px-3 py-1.5 rounded-xl bg-slate-900 border border-slate-800 text-xs">
                <Database className="w-3.5 h-3.5 text-emerald-400" />
                <span className="text-slate-300">
                  {status.counts.documents} Docs • {status.counts.memories} Memories •{" "}
                  {status.counts.edges} Edges
                </span>
                <span className="px-1.5 py-0.5 rounded bg-slate-800 text-[10px] font-mono text-slate-400">
                  {status.connectors.supabase?.mode === "live" ? "Supabase Live" : "Stub Mode"}
                </span>
              </div>
            )}
            <button
              onClick={() => void handleSeedReset()}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-300 transition"
              title="Reset & re-seed demo scenarios"
            >
              <RefreshCw className="w-3.5 h-3.5" />
              Re-seed Demo
            </button>
          </div>
        </div>

        {/* Navigation Tabs */}
        <div className="max-w-7xl mx-auto px-4 sm:px-6 flex gap-1 overflow-x-auto">
          {TABS.map((tab) => {
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => setActiveTab(tab.id)}
                className={`inline-flex items-center gap-2 px-4 py-3 text-sm font-medium border-b-2 whitespace-nowrap transition ${
                  active
                    ? "border-indigo-500 text-white"
                    : "border-transparent text-slate-400 hover:text-slate-200 hover:border-slate-700"
                }`}
              >
                {tab.icon}
                {tab.label}
              </button>
            );
          })}
        </div>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-4 sm:px-6 py-6 space-y-6">
        {backendError && (
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-xs text-amber-200">
            {backendError}
          </div>
        )}

        {activeTab === "radar" && <DejaVuRadarTab />}
        {activeTab === "ingest" && (
          <IngestionPipelineTab onIngested={() => setRefreshKey((k) => k + 1)} />
        )}
        {activeTab === "graph" && <MemoryGraphTab refreshKey={refreshKey} />}
        {activeTab === "chat" && <GroundedChatTab />}
      </main>
    </div>
  );
}

export default App;
