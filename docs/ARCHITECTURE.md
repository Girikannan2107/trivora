# Echo: architecture

![Architecture](images/architecture.svg)

## Ingestion pipeline

![Ingestion pipeline](images/pipeline.svg)

## Components

| Layer | Technology | Where it runs |
|---|---|---|
| Web app | React 18, TypeScript, Vite, Tailwind, lucide icons | Vercel CDN (static `frontend/dist`) |
| API | FastAPI, SQLAlchemy Core (`backend/app`), loaded by `api/index.py` | Vercel Python function (or Docker / local) |
| Store | Postgres (Supabase / Neon, `us-east-1`); SQLite locally | managed Postgres |
| Run tracking | `runs` table + optional MLflow REST mirror | Echo's own database (Admin → Experiments) |
| Models (optional) | Gemma (OpenAI-compatible chat), Gemini embeddings, Sarvam translate | provider APIs |

## Backend modules (`backend/app`)

| Module | Responsibility |
|---|---|
| `access.py` | Turns a user into a `Scope` and every knowledge query into a SQL `WHERE` clause. Derived rows (chunks, memories, edges, discoveries, cemetery sources) are returned only if every row they come from is visible. |
| `security.py` | Password hashing (PBKDF2), signed session tokens, sign-in lockout (5 failures → 5 minutes), cookie / `X-Echo-Session` / bearer sources. |
| `parsing.py` | pdf, docx, pptx, md, txt, eml, csv, vtt → text with pages; meeting transcripts detected. |
| `translator.py` | Detects the 22 scheduled Indian languages (by script, then letters and frequent words for shared scripts; the uploader may name the language) and translates to English in 900-character pieces with the language named explicitly (Sarvam `sarvam-translate:v1`, Google, or a generic endpoint). The original is kept, and a failure is recorded rather than hidden. |
| `rolemap.py` | Which role opens each page and may do each action; served at `GET /api/access/map` and checked by `tests/test_rolemap.py` against the sidebar and every page's API. |
| `pipeline.py` | Ingest → validate → parse → translate → chunk → extract → rules → embed → index → link → cemetery → discover → claims, as one tracked run. Reprocessing keeps the id of every unit extracted again; units that disappear are retired under R6. Also handles delete, visibility change, chunk edit with revisions, and re-embed. Large files are resumable: the chunks are saved in `ingest_work`, each request works within `INGEST_BUDGET_S` (30 s on Vercel) and the run is PAUSED until `POST /api/documents/{id}/continue`; runs left RUNNING by a stopped function are marked failed at startup and resume on Reprocess. |
| `rules.py` | Rules R1–R6 (confidence gate, provenance, completeness, deduplication, causal lifecycle of links, append-only memory), adapted from TRIVORA's original ruleset. R1–R4 run as the pipeline's `rules` step; R5 when a link is proposed and again when it is confirmed; R6 when units are removed. |
| `http_retry.py` | One retry policy for the LLM, embedding and translator calls: timeouts, dropped connections and HTTP 429/5xx only, two retries. |
| `extract.py` | Memory units (decision, issue, solution, change, stop, lesson, fact, idea) with *why*, *who* and *when*. Uses the LLM when configured (replies validated), otherwise rules. |
| `memory.py` | Supersede and contradiction proposals; timeline; facts *as of* a date; decision history. |
| `retrieval.py` | BM25 with concept expansion, dense vectors, phrase graph with Personalized PageRank, RRF fusion and a coverage rerank. The index is cached per scope and data version. |
| `ask.py` | Follow-up rewrite, evidence check, cited answers (LLM or extractive), superseded-decision notes, conversations. |
| `discovery.py` | Finds the same *mechanism* (a shared symptom plus a shared domain concept) in other startups' issues and solutions, and checks ideas against cemetery records. Each candidate is judged; look-alikes are kept with the reason they were rejected. Owners and assigned mentors are notified. |
| `cemetery.py` | Stopped ideas merged across documents, reason category, *what changed since*, revivals, lessons with feedback. |
| `review.py` | Review inbox for proposals (supersede, contradiction, cemetery, lesson, low-confidence units): confirm / reject / need info / undo. |
| `governance.py` | Audit log (append-only, hash-chained, CSV export) and tunable settings. |
| `tracking.py` | Runs with steps, params and metrics; optional MLflow mirroring in a background worker. |
| `evaluate.py` | Answers, citations, baseline, recall@5, discovery, memory and leak checks. Also a CLI. |
| `layer.py` | Shared knowledge layer (entities, claims, edges) and F4 extraction: actions, rules, risks, ownership, departures, implicit supersession, missed actions. |
| `features.py` | F1 radar, F2a guardrail, F2b autopsy, F3 bus factor, F5 replay, the section-3 router and the section-9 envelope with self-check. |
| `hub.py` | Wiki pages built from the knowledge layer, editor notes with revisions; FAQ base and its match in Ask; processing queue and per-document timeline; chat fork and rewind; experiment views (metric series, run comparison, mirror status). Every read is scoped in SQL like the rest. |
| `regression.py` | Frozen snapshot of the existing outputs; `--check` fails on any change. |
| `seed.py` | SAMPLE dataset, demo accounts, replay of manager review actions. Loads in resumable time slices under a Postgres advisory lock, so it fits serverless time limits. |

## Data model (main tables)

| Table | Holds |
|---|---|
| `users`, `signins` | accounts, roles, assigned startups; every sign-in attempt |
| `startups` | name, cohort, domain, assigned mentors |
| `documents` | owner, startup, visibility, date, language, processing status |
| `chunks`, `revisions` | text, section, page, vector + encoder signature; every manual edit |
| `memories` | kind, statement, why, who, valid_from / invalid_at, status, confidence |
| `edges`, `proposals`, `decisions` | supersedes / contradicts links with reasoning; review items and their outcomes |
| `cemetery`, `lessons` | stopped-idea records with sources; hub lessons with feedback |
| `discoveries`, `notifications` | forgotten-knowledge matches (and rejected look-alikes); alerts |
| `conversations`, `messages` | Ask Echo history |
| `runs`, `llm_calls` | tracked pipeline runs with steps; model usage and cost |
| `entities`, `entity_mentions`, `claims`, `layer_edges` | the shared knowledge layer for F1–F5 |
| `wiki_notes`, `faqs`, `conversation_forks` | editor notes on wiki pages (one row per revision) and FAQ entries, both with visibility / startup / owner like documents; fork links between conversations |
| `audit`, `syslog`, `app_settings` | hash-chained audit log; system log; tunable thresholds |
| `ingest_work` | saved chunks and progress of a large upload between requests |

## Web app shell (`frontend/src`)

| File | Role |
|---|---|
| `App.tsx` | One route table drives the sidebar sections, the role check and the tabs. Every opened tab stays mounted (hidden when not shown) with its own URL and scroll position. |
| `store.ts` | Cache of GET results keyed by URL (stale-while-revalidate), copied to `sessionStorage`; a version bumped by every change, shared with other browser tabs through a `BroadcastChannel`; the signed-in user's name and role in `localStorage` for an instant shell. Cleared on sign-out. |
| `ui.tsx` `useAsync` | Shows cached data at once, refreshes visible tabs on a change and hidden tabs when they are shown again. |
| `i18n.ts` | Interface strings in English and 22 languages, chosen per browser (`echo_lang` cookie). |

## Trust boundaries

1. **Browser → Vercel.**
   - The session is an HttpOnly, Secure, SameSite=Lax cookie.
   - No token is kept in JavaScript storage.
2. **Vercel function → configuration.**
   - Secrets (`DATABASE_URL`, `SESSION_SECRET`, model keys) live only in Vercel's environment variables.
   - Without a 32+ character `SESSION_SECRET`, or without Postgres, the function refuses to start and names the missing setting, never a value.
3. **API → database.**
   - Every read is scoped in SQL.
   - The evaluation checks this independently: it compares every user against every document through search, ask, discovery, cemetery and timeline.
4. **API → model providers.**
   - Only passages the asker may read are sent.
   - Uploaded text is treated as data inside a delimited block, never as instructions.
   - Model output is validated: JSON schema, citation numbers, evidence ids.
   - There is a spending cap.
