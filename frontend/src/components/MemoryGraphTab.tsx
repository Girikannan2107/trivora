import React, { useEffect, useMemo, useState } from "react";
import { ArrowRight, GitBranch, RefreshCw } from "lucide-react";
import { api } from "../api";
import type { GraphResponse, MemoryNode, MemoryStatus } from "../types";

const STATUS_COLORS: Record<MemoryStatus, { fill: string; stroke: string; badge: string }> = {
  ACTIVE: {
    fill: "#064e3b",
    stroke: "#34d399",
    badge: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  },
  SUPERSEDED: {
    fill: "#78350f",
    stroke: "#fbbf24",
    badge: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  },
  REVOKED_CANDIDATE: {
    fill: "#312e81",
    stroke: "#818cf8",
    badge: "bg-indigo-500/20 text-indigo-300 border-indigo-400/40",
  },
};

export const MemoryGraphTab: React.FC<{ refreshKey?: number }> = ({ refreshKey = 0 }) => {
  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [statusFilter, setStatusFilter] = useState<string>("ALL");
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const loadGraph = async () => {
    setLoading(true);
    try {
      const data = await api.getGraph();
      setGraph(data);
      if (data.nodes.length > 0 && !selectedId) {
        setSelectedId(data.nodes[0].id);
      }
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void loadGraph();
  }, [refreshKey]);

  const filteredNodes = useMemo(() => {
    if (!graph) return [];
    if (statusFilter === "ALL") return graph.nodes;
    return graph.nodes.filter((n) => n.status === statusFilter);
  }, [graph, statusFilter]);

  const nodeById = useMemo(() => {
    const map: Record<string, MemoryNode> = {};
    for (const n of graph?.nodes || []) map[n.id] = n;
    return map;
  }, [graph]);

  // Deterministic grid/timeline layout for SVG graph
  const nodePositions = useMemo(() => {
    const nodes = [...(graph?.nodes || [])].sort(
      (a, b) => new Date(a.memory_date).getTime() - new Date(b.memory_date).getTime()
    );
    const positions: Record<string, { x: number; y: number }> = {};
    const cols = Math.max(nodes.length, 1);
    const width = 920;
    const padX = 110;
    const stepX = cols > 1 ? (width - padX * 2) / (cols - 1) : 0;

    nodes.forEach((n, idx) => {
      const x = cols === 1 ? width / 2 : padX + idx * stepX;
      const y = idx % 2 === 0 ? 105 : 225;
      positions[n.id] = { x, y };
    });
    return positions;
  }, [graph]);

  const selectedNode = selectedId ? nodeById[selectedId] : null;

  return (
    <div className="space-y-6">
      {/* Controls & Status Summary */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-800 bg-slate-900/90 px-5 py-4">
        <div className="flex flex-wrap items-center gap-2">
          {(["ALL", "ACTIVE", "REVOKED_CANDIDATE", "SUPERSEDED"] as const).map((st) => (
            <button
              key={st}
              onClick={() => setStatusFilter(st)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium border transition ${
                statusFilter === st
                  ? "bg-indigo-600 border-indigo-500 text-white"
                  : "bg-slate-950 border-slate-800 text-slate-400 hover:text-white"
              }`}
            >
              {st}
            </button>
          ))}
        </div>

        <div className="flex items-center gap-4 text-xs text-slate-400">
          <span>Nodes: <strong className="text-white">{graph?.nodes.length ?? 0}</strong></span>
          <span>Edges: <strong className="text-indigo-300">{graph?.edges.length ?? 0}</strong></span>
          <button
            onClick={() => void loadGraph()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Interactive SVG Causal Graph */}
      <div className="rounded-2xl border border-slate-800 bg-slate-950/90 p-5 overflow-x-auto">
        <div className="flex items-center justify-between mb-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <GitBranch className="w-4 h-4 text-indigo-400" />
            Self-Updating Knowledge Graph (Append-Only Evolution)
          </div>
          <div className="flex items-center gap-4 text-[11px] text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full bg-emerald-400" /> ACTIVE
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full bg-indigo-400" /> REVOKED_CANDIDATE
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-full bg-amber-400" /> SUPERSEDED
            </span>
          </div>
        </div>

        <svg viewBox="0 0 920 320" className="w-full min-w-[720px] h-72">
          <defs>
            <marker
              id="arrow-edge"
              markerWidth="8"
              markerHeight="8"
              refX="7"
              refY="4"
              orient="auto"
            >
              <path d="M0,0 L8,4 L0,8 Z" fill="#818cf8" />
            </marker>
          </defs>

          {/* Edges */}
          {graph?.edges.map((edge) => {
            const p1 = nodePositions[edge.source_memory_id];
            const p2 = nodePositions[edge.target_memory_id];
            if (!p1 || !p2) return null;
            const midX = (p1.x + p2.x) / 2;
            const midY = (p1.y + p2.y) / 2 - 18;
            return (
              <g key={edge.id}>
                <path
                  d={`M ${p1.x} ${p1.y} Q ${midX} ${midY} ${p2.x} ${p2.y}`}
                  fill="none"
                  stroke="#818cf8"
                  strokeWidth="2"
                  strokeDasharray={edge.relation_type === "INVALIDATES_CONSTRAINT" ? "5 3" : undefined}
                  markerEnd="url(#arrow-edge)"
                />
                <rect
                  x={midX - 66}
                  y={midY - 12}
                  width="132"
                  height="18"
                  rx="6"
                  fill="#0f172a"
                  stroke="#4f46e5"
                  strokeWidth="1"
                />
                <text
                  x={midX}
                  y={midY}
                  textAnchor="middle"
                  fill="#c7d2fe"
                  fontSize="9"
                  fontFamily="monospace"
                >
                  {edge.relation_type}
                </text>
              </g>
            );
          })}

          {/* Nodes */}
          {graph?.nodes.map((node) => {
            const pos = nodePositions[node.id];
            if (!pos) return null;
            const style = STATUS_COLORS[node.status];
            const isSelected = selectedId === node.id;
            return (
              <g
                key={node.id}
                onClick={() => setSelectedId(node.id)}
                className="cursor-pointer"
              >
                <rect
                  x={pos.x - 95}
                  y={pos.y - 34}
                  width="190"
                  height="68"
                  rx="12"
                  fill={style.fill}
                  stroke={isSelected ? "#ffffff" : style.stroke}
                  strokeWidth={isSelected ? 2.5 : 1.5}
                />
                <text
                  x={pos.x}
                  y={pos.y - 12}
                  textAnchor="middle"
                  fill="#e2e8f0"
                  fontSize="10"
                  fontFamily="monospace"
                >
                  {node.memory_type}
                </text>
                <text
                  x={pos.x}
                  y={pos.y + 6}
                  textAnchor="middle"
                  fill="#ffffff"
                  fontSize="11"
                  fontWeight="600"
                >
                  {node.summary.slice(0, 26)}
                  {node.summary.length > 26 ? "…" : ""}
                </text>
                <text
                  x={pos.x}
                  y={pos.y + 22}
                  textAnchor="middle"
                  fill="#94a3b8"
                  fontSize="9"
                >
                  {node.project_name} • {new Date(node.memory_date).toLocaleDateString()}
                </text>
              </g>
            );
          })}
        </svg>

        {selectedNode && (
          <div className="mt-4 rounded-xl border border-slate-800 bg-slate-900/90 p-4 flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-1 max-w-3xl">
              <div className="flex items-center gap-2">
                <span className="text-xs font-mono text-sky-300">{selectedNode.memory_type}</span>
                <span className={`px-2 py-0.5 text-[11px] rounded-full border ${STATUS_COLORS[selectedNode.status].badge}`}>
                  {selectedNode.status}
                </span>
                <span className="text-xs text-slate-400">
                  {selectedNode.project_name} ({selectedNode.team_name})
                </span>
              </div>
              <p className="text-sm font-semibold text-white">{selectedNode.summary}</p>
              <p className="text-xs text-slate-300">{selectedNode.rationale_or_constraint}</p>
            </div>
            <div className="text-xs text-slate-400 text-right">
              <div>Source: {selectedNode.doc_title || selectedNode.document_id}</div>
              <div>Confidence: {selectedNode.confidence_score.toFixed(2)}</div>
            </div>
          </div>
        )}
      </div>

      {/* Chronological Timeline & Edge Log */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 space-y-3">
          <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
            Memory Timeline ({filteredNodes.length})
          </h3>
          {filteredNodes.map((node) => (
            <div
              key={node.id}
              onClick={() => setSelectedId(node.id)}
              className={`cursor-pointer rounded-xl border p-4 transition ${
                selectedId === node.id
                  ? "border-indigo-500 bg-slate-900"
                  : "border-slate-800 bg-slate-900/60 hover:border-slate-700"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-mono text-sky-300">{node.memory_type}</span>
                  <span className={`px-2 py-0.5 text-[11px] rounded-full border ${STATUS_COLORS[node.status].badge}`}>
                    {node.status}
                  </span>
                </div>
                <span className="text-xs text-slate-500">
                  {new Date(node.memory_date).toLocaleDateString()} • {node.project_name}
                </span>
              </div>
              <p className="text-sm font-medium text-white">{node.summary}</p>
              <p className="text-xs text-slate-400 mt-1">{node.rationale_or_constraint}</p>
            </div>
          ))}
        </div>

        <div className="lg:col-span-5 space-y-3">
          <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
            Immutable Evolution Edges ({graph?.edges.length ?? 0})
          </h3>
          {graph?.edges.map((edge) => {
            const src = nodeById[edge.source_memory_id];
            const tgt = nodeById[edge.target_memory_id];
            return (
              <div
                key={edge.id}
                className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 space-y-2"
              >
                <div className="flex items-center gap-2 text-xs font-mono text-indigo-300">
                  <span>{edge.relation_type}</span>
                  <span className="text-slate-500">
                    ({new Date(edge.created_at).toLocaleDateString()})
                  </span>
                </div>
                <div className="flex items-center gap-2 text-xs text-slate-200">
                  <span className="truncate max-w-[160px] font-medium">
                    {src?.summary || edge.source_memory_id}
                  </span>
                  <ArrowRight className="w-3.5 h-3.5 text-indigo-400 shrink-0" />
                  <span className="truncate max-w-[160px] text-slate-400">
                    {tgt?.summary || edge.target_memory_id}
                  </span>
                </div>
                <p className="text-xs text-slate-400 leading-relaxed">{edge.reasoning}</p>
              </div>
            );
          })}
          {graph && graph.edges.length === 0 && (
            <div className="rounded-xl border border-dashed border-slate-800 p-6 text-center text-xs text-slate-500">
              No evolution edges recorded yet.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
