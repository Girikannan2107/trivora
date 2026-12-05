import type {
  AskResponse,
  ChatMessage,
  DejaVuResponse,
  GraphResponse,
  IngestResponse,
  RulesetPolicy,
  SystemStatusResponse,
} from "./types";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "");

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, init);
  if (!res.ok) {
    const body = await res.text();
    throw new Error(body || `API error ${res.status}`);
  }
  return res.json() as Promise<T>;
}

export const api = {
  getStatus: () => requestJson<SystemStatusResponse>("/api/status"),

  getRuleset: () => requestJson<RulesetPolicy>("/api/ruleset"),

  getGraph: () => requestJson<GraphResponse>("/api/graph"),

  checkDejaVu: (current_project: string, query_text: string, top_k = 5) =>
    requestJson<DejaVuResponse>("/api/deja-vu", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ current_project, query_text, top_k }),
    }),

  ingestFile: (formData: FormData) =>
    requestJson<IngestResponse>("/api/ingest", {
      method: "POST",
      body: formData,
    }),

  ingestText: (payload: {
    title: string;
    source_type: string;
    project_name: string;
    team_name: string;
    author: string;
    doc_date?: string;
    content: string;
  }) =>
    requestJson<IngestResponse>("/api/ingest/text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),

  ask: (question: string, history: ChatMessage[], project_filter?: string) =>
    requestJson<AskResponse>("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, history, project_filter: project_filter || null }),
    }),

  seedDemo: (reset = false) =>
    requestJson<{ documents: number; memories: number; edges: number }>(
      `/api/seed?reset=${reset}`,
      { method: "POST" }
    ),
};
