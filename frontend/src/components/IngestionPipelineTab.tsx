import React, { useEffect, useState } from "react";
import {
  CheckCircle2,
  Cpu,
  FileUp,
  GitMerge,
  Languages,
  Loader2,
  ScanText,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import { api } from "../api";
import type { IngestResponse, PipelineStepStatus, RulesetPolicy } from "../types";

const SAMPLE_MULTILINGUAL_TRANSCRIPT = `Karthik: நamma KrishiFlow Cohort-04 cold-storage sensor sync romba slow-aa irukku.
Meera: நாம் இப்போது continuous cellular polling வேண்டாம், ஏனென்றால் rural battery drain அதிகமாக இருக்கு.
Decision: Adopted LoRaWAN edge batching every 15 minutes with local flash buffering because continuous cellular polling drained solar IoT nodes within 6 hours.`;

export const IngestionPipelineTab: React.FC<{ onIngested?: () => void }> = ({ onIngested }) => {
  const [mode, setMode] = useState<"file" | "text">("file");
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);

  const [title, setTitle] = useState("");
  const [projectName, setProjectName] = useState("KrishiFlow-Cohort-04");
  const [teamName, setTeamName] = useState("AgriTech & IoT Pod");
  const [author, setAuthor] = useState("Founder / Mentor");
  const [sourceType, setSourceType] = useState<"transcript" | "text">("transcript");
  const [rawContent, setRawContent] = useState(SAMPLE_MULTILINGUAL_TRANSCRIPT);

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<IngestResponse | null>(null);
  const [rulesetPolicy, setRulesetPolicy] = useState<RulesetPolicy | null>(null);

  useEffect(() => {
    void api.getRuleset().then(setRulesetPolicy).catch(() => undefined);
  }, []);

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    const dropped = e.dataTransfer.files?.[0];
    if (dropped) {
      setFile(dropped);
      if (!title) setTitle(dropped.name);
    }
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      let resp: IngestResponse;
      if (mode === "file") {
        if (!file) throw new Error("Please select or drop a file first.");
        const form = new FormData();
        form.append("file", file);
        form.append("title", title || file.name);
        form.append("project_name", projectName);
        form.append("team_name", teamName);
        form.append("author", author);
        resp = await api.ingestFile(form);
      } else {
        if (rawContent.trim().length < 10) {
          throw new Error("Please enter transcript or document text.");
        }
        resp = await api.ingestText({
          title: title || "Multilingual Team Sync Transcript",
          source_type: sourceType,
          project_name: projectName,
          team_name: teamName,
          author,
          content: rawContent,
        });
      }
      setResult(resp);
      onIngested?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ingestion failed.");
    } finally {
      setSubmitting(false);
    }
  };

  const stepIcon = (stepName: string) => {
    if (stepName.includes("OCR")) return <ScanText className="w-4 h-4" />;
    if (stepName.includes("Translator")) return <Languages className="w-4 h-4" />;
    if (stepName.includes("Gemma")) return <Cpu className="w-4 h-4" />;
    return <GitMerge className="w-4 h-4" />;
  };

  const stepBadge = (status: PipelineStepStatus["status"]) => {
    if (status === "completed") return "bg-emerald-500/15 text-emerald-300 border-emerald-500/30";
    if (status === "stubbed") return "bg-amber-500/15 text-amber-300 border-amber-500/30";
    return "bg-slate-800 text-slate-400 border-slate-700";
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
      {/* Left: Ingestion Form */}
      <form
        onSubmit={handleSubmit}
        className="lg:col-span-5 rounded-2xl border border-slate-800 bg-slate-900/90 p-6 space-y-5"
      >
        <div className="flex items-center justify-between">
          <h2 className="text-lg font-semibold text-white">Ingest Knowledge Artifact</h2>
          <div className="inline-flex rounded-lg bg-slate-950 p-1 border border-slate-800">
            <button
              type="button"
              onClick={() => setMode("file")}
              className={`px-3 py-1 rounded-md text-xs font-medium transition ${
                mode === "file" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
              }`}
            >
              File Upload
            </button>
            <button
              type="button"
              onClick={() => setMode("text")}
              className={`px-3 py-1 rounded-md text-xs font-medium transition ${
                mode === "text" ? "bg-indigo-600 text-white" : "text-slate-400 hover:text-white"
              }`}
            >
              Transcript / Text
            </button>
          </div>
        </div>

        {mode === "file" ? (
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragOver(true);
            }}
            onDragLeave={() => setDragOver(false)}
            onDrop={handleDrop}
            className={`rounded-xl border-2 border-dashed p-6 text-center transition ${
              dragOver
                ? "border-indigo-400 bg-indigo-500/10"
                : "border-slate-700 bg-slate-950/60 hover:border-slate-500"
            }`}
          >
            <FileUp className="w-8 h-8 mx-auto text-indigo-400 mb-2" />
            <p className="text-sm text-slate-200 font-medium">
              {file ? file.name : "Drag & drop PDF, PPTX, CSV, MD, TXT, or Scan (PNG/JPG)"}
            </p>
            <p className="text-xs text-slate-500 mt-1">
              Scanned PDFs &amp; images automatically route through built-in Local OCR
            </p>
            <label className="mt-3 inline-block cursor-pointer px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700">
              Browse File
              <input
                type="file"
                accept=".pdf,.pptx,.txt,.md,.csv,.png,.jpg,.jpeg,.webp"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0] || null;
                  setFile(f);
                  if (f && !title) setTitle(f.name);
                }}
              />
            </label>
          </div>
        ) : (
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label className="text-xs font-medium text-slate-400">
                Raw Text or Indic Code-Switched Transcript
              </label>
              <button
                type="button"
                onClick={() => {
                  setTitle("KrishiFlow Mentor Sync (Tamil-English Transcript)");
                  setSourceType("transcript");
                  setRawContent(SAMPLE_MULTILINGUAL_TRANSCRIPT);
                }}
                className="text-xs text-indigo-400 hover:text-indigo-300"
              >
                Load Tamil-English Mentor Sample
              </button>
            </div>
            <textarea
              rows={6}
              value={rawContent}
              onChange={(e) => setRawContent(e.target.value)}
              className="w-full rounded-xl bg-slate-950 border border-slate-700 p-3 text-xs font-mono text-slate-200 focus:outline-none focus:border-indigo-500"
            />
          </div>
        )}

        {/* Metadata */}
        <div className="grid grid-cols-2 gap-3">
          <div className="col-span-2">
            <label className="block text-xs text-slate-400 mb-1">Pitch / Review / Document Title</label>
            <input
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="e.g. Cohort-04 Mentor Review — Cold-Chain IoT"
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white focus:outline-none focus:border-indigo-500"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Startup / Venture</label>
            <input
              type="text"
              value={projectName}
              onChange={(e) => setProjectName(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white focus:outline-none focus:border-indigo-500"
            />
          </div>
          <div>
            <label className="block text-xs text-slate-400 mb-1">Track / Mentor Pod</label>
            <input
              type="text"
              value={teamName}
              onChange={(e) => setTeamName(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white focus:outline-none focus:border-indigo-500"
            />
          </div>
          <div className="col-span-2">
            <label className="block text-xs text-slate-400 mb-1">Founder / Mentor / EIR</label>
            <input
              type="text"
              value={author}
              onChange={(e) => setAuthor(e.target.value)}
              className="w-full px-3 py-2 rounded-lg bg-slate-950 border border-slate-700 text-sm text-white focus:outline-none focus:border-indigo-500"
            />
          </div>
        </div>

        {error && (
          <div className="rounded-lg bg-rose-500/10 border border-rose-500/40 p-3 text-xs text-rose-200">
            {error}
          </div>
        )}

        <button
          type="submit"
          disabled={submitting}
          className="w-full inline-flex items-center justify-center gap-2 py-2.5 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 text-sm font-semibold text-white transition"
        >
          {submitting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Sparkles className="w-4 h-4" />}
          {submitting ? "Running Echo Pipeline..." : "Run Multilingual Ingestion Pipeline"}
        </button>
      </form>

      {/* Right: Pipeline Execution & Extracted Knowledge */}
      <div className="lg:col-span-7 space-y-5">
        {/* 4-Stage Pipeline Tracker */}
        <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-6">
          <h3 className="text-sm font-semibold uppercase tracking-wider text-slate-400 mb-4">
            Pipeline Execution Telemetry
          </h3>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {(result?.pipeline_steps || [
              { step: "Local OCR", status: "skipped", detail: "Awaiting upload..." },
              { step: "Indic Translator", status: "skipped", detail: "Awaiting text..." },
              { step: "Gemma 4 + LightRAG", status: "skipped", detail: "Awaiting extraction..." },
              { step: "Mental Model Updated", status: "skipped", detail: "Awaiting vector match..." },
            ]).map((st) => (
              <div
                key={st.step}
                className="rounded-xl border border-slate-800 bg-slate-950/70 p-3.5 space-y-1.5"
              >
                <div className="flex items-center justify-between">
                  <span className="inline-flex items-center gap-2 text-sm font-medium text-white">
                    {stepIcon(st.step)}
                    {st.step}
                  </span>
                  <span className={`px-2 py-0.5 text-[11px] rounded-full border ${stepBadge(st.status as PipelineStepStatus["status"])}`}>
                    {st.status}
                  </span>
                </div>
                <p className="text-xs text-slate-400 leading-relaxed">{st.detail}</p>
              </div>
            ))}
          </div>
        </div>

        {/* Incubation Hub Governance Ruleset */}
        {rulesetPolicy && (
          <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-300">
                <ShieldCheck className="w-4 h-4" />
                Active Incubation Hub Ruleset ({rulesetPolicy.rules.length} Enforced Gates)
              </h3>
              <span className="text-[11px] font-mono text-slate-400">
                min_conf ≥ {rulesetPolicy.min_confidence_score.toFixed(2)}
              </span>
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
              {rulesetPolicy.rules.map((r) => (
                <div key={r.id} className="rounded-lg bg-slate-950/70 border border-slate-800 p-2.5">
                  <div className="text-[11px] font-mono text-indigo-300">{r.id}</div>
                  <div className="text-xs font-medium text-white">{r.name}</div>
                  <p className="text-[11px] text-slate-400 mt-0.5 leading-snug">{r.description}</p>
                </div>
              ))}
            </div>
          </div>
        )}

        {result && (
          <>
            {/* Translation Preservation */}
            <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-6 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-semibold text-white">Source Attribution &amp; Translation</h3>
                <span className="px-2.5 py-0.5 rounded-full text-xs bg-fuchsia-500/15 text-fuchsia-300 border border-fuchsia-500/30">
                  original_language: {result.document.original_language}
                </span>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                <div className="rounded-xl bg-slate-950 p-3 border border-slate-800">
                  <div className="text-slate-400 font-medium mb-1">Preserved Raw Text</div>
                  <p className="text-slate-300 whitespace-pre-wrap">{result.document.raw_text}</p>
                </div>
                <div className="rounded-xl bg-slate-950 p-3 border border-slate-800">
                  <div className="text-indigo-300 font-medium mb-1">English Translated Text</div>
                  <p className="text-slate-200 whitespace-pre-wrap">{result.document.translated_text}</p>
                </div>
              </div>
            </div>

            {/* Entities & Memories Created */}
            <div className="rounded-2xl border border-slate-800 bg-slate-900/90 p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-sm font-semibold text-white">
                  LightRAG Dual-Level Extraction ({result.memories_created.length} memories stored)
                </h3>
                {result.filtered_low_confidence_count > 0 && (
                  <span className="text-xs text-amber-300">
                    Filtered {result.filtered_low_confidence_count} unit(s) below 0.70 confidence
                  </span>
                )}
              </div>

              {result.entities.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {result.entities.map((ent, idx) => (
                    <span
                      key={`${ent.name}-${idx}`}
                      className="px-2.5 py-1 rounded-lg text-xs bg-slate-950 border border-slate-800 text-slate-300"
                    >
                      <span className="text-indigo-400 font-mono mr-1">{ent.category}:</span>
                      {ent.name}
                    </span>
                  ))}
                </div>
              )}

              <div className="space-y-2.5">
                {result.memories_created.map((mem) => (
                  <div
                    key={mem.id}
                    className="rounded-xl bg-slate-950/80 border border-slate-800 p-4 space-y-1.5"
                  >
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-mono text-sky-300">{mem.memory_type}</span>
                      <span className="text-xs font-mono text-emerald-400">
                        conf {mem.confidence_score.toFixed(2)}
                      </span>
                    </div>
                    <p className="text-sm font-medium text-white">{mem.summary}</p>
                    <p className="text-xs text-slate-400">{mem.rationale_or_constraint}</p>
                  </div>
                ))}
              </div>

              {result.ruleset_audit && result.ruleset_audit.rejections.length > 0 && (
                <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-3 space-y-1.5">
                  <div className="text-xs font-semibold text-amber-300">
                    Ruleset Audit Rejections ({result.ruleset_audit.rejected_count})
                  </div>
                  {result.ruleset_audit.rejections.map((rej, idx) => (
                    <div key={idx} className="text-xs text-amber-100">
                      <span className="font-mono text-amber-300">{rej.rule_id}</span>: {rej.reason} —{" "}
                      <span className="text-slate-300">"{rej.candidate_summary}"</span>
                    </div>
                  ))}
                </div>
              )}

              {result.mental_model_updates.length > 0 && (
                <div className="rounded-xl bg-indigo-950/40 border border-indigo-500/30 p-4 space-y-2">
                  <div className="flex items-center gap-2 text-xs font-semibold text-indigo-300">
                    <CheckCircle2 className="w-4 h-4" />
                    Self-Updating Mental Model Triggered ({result.mental_model_updates.length} edge(s))
                  </div>
                  {result.mental_model_updates.map((upd, idx) => (
                    <div key={idx} className="text-xs text-indigo-100">
                      <span className="font-mono text-indigo-300">{upd.relation_type}</span>:{" "}
                      {upd.reasoning}
                      {upd.target_new_status && (
                        <span className="ml-2 px-2 py-0.5 rounded bg-indigo-500/20 text-indigo-200 font-mono">
                          target → {upd.target_new_status}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};
