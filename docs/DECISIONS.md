# Decisions

| # | Decision | Why / trade-off |
|---|---|---|
| 1 | **Visibility = private / shared / programme**, enforced in SQL (`access.py`) | The filter runs before retrieval, graph walks, discovery and model calls, so a hidden document cannot reach a prompt or an answer. |
| 2 | **The platform admin can read everything**, like the programme manager | A small college hub has one IT admin who also restores and audits data. The trade-off is that the admin is a trusted role; every admin action is in the audit log. |
| 3 | **Sessions: HttpOnly cookie, plus `X-Echo-Session` for the proxy** | On a Databricks App the `Authorization` header carries the platform token, so Echo's session needs its own header. |
| 4 | **Backend on Databricks Apps, front end on Vercel with a server-side proxy** | The user asked for this. The browser never holds a Databricks credential, and no CORS is needed. |
| 5 | **Postgres via Supabase (or Lakebase with a password role)** instead of Delta tables | The app needs transactional row-level reads and writes. Lakebase OAuth tokens expire hourly, so a password role is required for a static URL. |
| 6 | **Vectors stored as JSON with an encoder signature**; dense retrieval only when all chunks share one signature | Works on SQLite and Postgres without pgvector, and never mixes encoders. The trade-off is in-memory similarity, which is fine for one hub's corpus (thousands of chunks). Switch to pgvector beyond that. |
| 7 | **Ingestion is synchronous** within the upload request | Simple and fully traced. A large PDF can take seconds; a job queue is the next step at scale. |
| 8 | **No streaming (SSE) for answers** | Answers are short. Without streaming, citations can be validated before anything is shown. |
| 9 | **Every model feature has a heuristic fallback**, and replies are validated | The product runs, and can be evaluated, with no keys. A bad model reply degrades to the fallback instead of producing an invented fact. Unknown fields are stored as `unknown`. |
| 10 | **Proposals, not silent edits**: supersede, contradiction, cemetery and lesson links wait in the Review Inbox | A wrong automatic link would rewrite the hub's memory. The manager confirms, and undo is available. |
| 11 | **WeKnora and HippoRAG are used as ideas, not as code** | The kit's CLAUDE.md requires asking before copying code from them. The features (hybrid search, chunk editing, pipeline stages, RBAC, PPR graph) were re-implemented. |
| 12 | **Front end: React + Vite + Tailwind** rather than the SPEC's suggested stack | It reuses the existing repository's tooling. Every screen of the SPEC is present. |
| 13 | **Evaluation splits questions into tune / held-out** | Some generic fixes were made after the held-out results had been seen, so the held-out numbers are optimistic. This is stated in AI_EVALUATION.md. |
| 14 | **F1–F5 use new tables; decisions and lessons are mirrors of existing memory units** | Existing tables and engines stay untouched, and E3 remains the source of truth for supersession of mirrored units. New outputs are attached beside existing ones (`extras`, `existing_feature_output`), never instead of them. |
| 15 | **A frozen regression snapshot gates every change** (`eval/regression_snapshot.json`) | "Do not change existing features" is checked mechanically: answer text, citations, discovery verdicts, memory links and leaks must match. |
| 16 | **T1–T6 adapted to the incubation hub** | The enterprise documents the original tests refer to are not available. Four SAMPLE hub documents reproduce the same situations (implicit supersession, departure, missed action). |
