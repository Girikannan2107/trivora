import React, { useState } from "react";
import { BookOpenCheck, FileText, GitBranch, Send, ShieldCheck } from "lucide-react";
import { api } from "../api";
import type { AskResponse, ChatMessage, CitationSource } from "../types";

interface Turn {
  user: string;
  response: AskResponse;
}

const SUGGESTED_QUESTIONS = [
  "Why did Cohort-02 FinSetu-UPI reject instant digital credit underwriting, and should Cohort-05 reconsider it now?",
  "How did MedScan-Vernacular fix rural clinic offline tablet sync drops?",
  "What did the AgriPulse-Tamil mentor review decide about 3G farmer voice onboarding?",
];

export const GroundedChatTab: React.FC = () => {
  const [question, setQuestion] = useState("");
  const [projectFilter, setProjectFilter] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [activeCitation, setActiveCitation] = useState<CitationSource | null>(null);

  const sendQuestion = async (q: string) => {
    const trimmed = q.trim();
    if (trimmed.length < 2) return;
    setLoading(true);
    setError(null);

    const history: ChatMessage[] = turns.flatMap((t) => [
      { role: "user" as const, content: t.user },
      { role: "assistant" as const, content: t.response.answer },
    ]);

    try {
      const resp = await api.ask(trimmed, history, projectFilter || undefined);
      setTurns((prev) => [...prev, { user: trimmed, response: resp }]);
      if (resp.citations.length > 0) {
        setActiveCitation(resp.citations[0]);
      }
      setQuestion("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to query memory chat.");
    } finally {
      setLoading(false);
    }
  };

  const groundingColor = (score: number) => {
    if (score >= 80) return "bg-emerald-500/15 text-emerald-300 border-emerald-500/40";
    if (score >= 55) return "bg-amber-500/15 text-amber-300 border-amber-500/40";
    return "bg-rose-500/15 text-rose-300 border-rose-500/40";
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      {/* Left: Multi-Turn Conversation */}
      <div className="lg:col-span-8 flex flex-col rounded-2xl border border-slate-800 bg-slate-900/90 overflow-hidden min-h-[540px]">
        <div className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 border-b border-slate-800 bg-slate-950/60">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <BookOpenCheck className="w-4 h-4 text-indigo-400" />
            Grounded Institutional Memory Chat (1-Hop Graph Traversal)
          </div>
          <input
            type="text"
            value={projectFilter}
            onChange={(e) => setProjectFilter(e.target.value)}
            placeholder="Optional project filter..."
            className="px-3 py-1 rounded-lg bg-slate-900 border border-slate-700 text-xs text-slate-200 focus:outline-none focus:border-indigo-500"
          />
        </div>

        <div className="flex-1 p-5 space-y-5 overflow-y-auto max-h-[520px]">
          {turns.length === 0 && (
            <div className="space-y-4 py-8 text-center">
              <p className="text-sm text-slate-400">
                Ask about past architectural decisions, constraint changes, or cross-team fixes. Every answer is scored for faithfulness and backed by <code className="text-indigo-300">[Doc Title, Date]</code> citations.
              </p>
              <div className="flex flex-wrap justify-center gap-2">
                {SUGGESTED_QUESTIONS.map((sq) => (
                  <button
                    key={sq}
                    onClick={() => void sendQuestion(sq)}
                    className="px-3 py-2 rounded-xl bg-slate-950 border border-slate-800 hover:border-indigo-500/50 text-xs text-slate-300 hover:text-white transition text-left"
                  >
                    {sq}
                  </button>
                ))}
              </div>
            </div>
          )}

          {turns.map((turn, idx) => (
            <div key={idx} className="space-y-3">
              {/* User message */}
              <div className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-indigo-600/90 px-4 py-2.5 text-sm text-white">
                  {turn.user}
                </div>
              </div>

              {/* Assistant message */}
              <div className="rounded-2xl rounded-tl-sm border border-slate-800 bg-slate-950/80 p-4 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-slate-800/80">
                  <span
                    className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-semibold border ${groundingColor(
                      turn.response.grounding_score
                    )}`}
                  >
                    <ShieldCheck className="w-3.5 h-3.5" />
                    Grounding Score: {turn.response.grounding_score}%
                  </span>
                  <span className="inline-flex items-center gap-1 text-xs text-slate-400">
                    <GitBranch className="w-3.5 h-3.5 text-indigo-400" />
                    {turn.response.traversed_edges_count} 1-hop edge(s) traversed
                  </span>
                </div>

                <p className="text-sm text-slate-200 whitespace-pre-wrap leading-relaxed">
                  {turn.response.answer}
                </p>

                <p className="text-[11px] text-slate-500">{turn.response.grounding_explanation}</p>

                {/* Clickable Source Pills */}
                {turn.response.citations.length > 0 && (
                  <div className="flex flex-wrap gap-2 pt-1">
                    {turn.response.citations.map((cit) => (
                      <button
                        key={cit.memory_id}
                        onClick={() => setActiveCitation(cit)}
                        className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs border transition ${
                          activeCitation?.memory_id === cit.memory_id
                            ? "bg-indigo-500/20 border-indigo-400 text-indigo-200"
                            : "bg-slate-900 border-slate-800 text-slate-300 hover:border-slate-600"
                        }`}
                      >
                        <FileText className="w-3 h-3 text-sky-400" />
                        [{cit.doc_title}, {cit.doc_date}]
                        {cit.hop_depth === 1 && (
                          <span className="text-[10px] text-indigo-300 font-mono">• 1-hop</span>
                        )}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>

        {error && (
          <div className="mx-5 mb-2 rounded-lg bg-rose-500/10 border border-rose-500/40 p-2.5 text-xs text-rose-200">
            {error}
          </div>
        )}

        <form
          onSubmit={(e) => {
            e.preventDefault();
            void sendQuestion(question);
          }}
          className="p-4 border-t border-slate-800 bg-slate-950/70 flex gap-2"
        >
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask Project Echo about past decisions, rejections, or solutions..."
            className="flex-1 px-4 py-2.5 rounded-xl bg-slate-900 border border-slate-700 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-indigo-500"
          />
          <button
            type="submit"
            disabled={loading || question.trim().length < 2}
            className="inline-flex items-center gap-2 px-4 py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-medium text-white transition"
          >
            <Send className="w-4 h-4" />
            Ask
          </button>
        </form>
      </div>

      {/* Right: Source Citation Inspector */}
      <div className="lg:col-span-4 rounded-2xl border border-slate-800 bg-slate-900/90 p-5 space-y-4">
        <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-400">
          Source Attribution Card
        </h3>
        {activeCitation ? (
          <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-950/80 p-4">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-mono text-sky-300">{activeCitation.memory_type}</span>
              <span className="text-xs font-mono text-indigo-300">{activeCitation.status}</span>
            </div>
            <h4 className="text-sm font-semibold text-white">{activeCitation.doc_title}</h4>
            <div className="text-xs text-slate-400">
              {activeCitation.project_name} • {activeCitation.team_name} • {activeCitation.doc_date}
            </div>
            <div className="pt-2 border-t border-slate-800 space-y-2">
              <div>
                <div className="text-[11px] uppercase tracking-wider text-slate-500">Memory Summary</div>
                <p className="text-xs text-slate-200 mt-0.5 leading-relaxed">{activeCitation.summary}</p>
              </div>
              <div>
                <div className="text-[11px] uppercase tracking-wider text-slate-500">Rationale / Constraint</div>
                <p className="text-xs text-slate-300 mt-0.5 leading-relaxed">
                  {activeCitation.rationale_or_constraint}
                </p>
              </div>
            </div>
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-slate-800 p-6 text-center text-xs text-slate-500">
            Click any citation pill in the chat to inspect its full institutional memory record.
          </div>
        )}
      </div>
    </div>
  );
};
