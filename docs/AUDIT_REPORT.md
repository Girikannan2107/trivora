# TRIVORA audit report — orchestration, rules R1–R6, evolution and approval

Date: 5 December 2026. Branch `claude/elegant-cannon-71jnhe`. The application in this repository is **Echo**, the
institutional memory of the incubation hub; TRIVORA is the repository and the earlier version it grew from.

**Result in one paragraph.** The app starts, talks to its database (SQLite and PostgreSQL 16), runs its real
knowledge pipeline, retrieves the indexed text with citations, routes every change to memory through human
approval and keeps a hash-chained audit log. The audit found and fixed eleven defects. The worst: reprocessing
or deleting a document silently corrupted knowledge a person had approved. The second: the MLflow mirror had
never worked against a real MLflow server. The rules engine R1–R6 of the original TRIVORA had been dropped in
the rebuild; it is back, adapted to Echo's data model and run by the pipeline. What could not be verified here is
listed in §15 and §16: the paid model services (Gemma, Gemini embeddings, Sarvam / Google translation) were not
called live, because no keys exist in this environment. **This is not a claim of 100%.**

The demo sign-ins were not changed: `admin`, `manager`, `mentor`, `founder`, `paykirana` and the other demo
users still sign in with their original password, and a test (`test_demo_logins_still_work_with_their_original_password`)
checks it.

---

## 1. Repository architecture

| Part | Where | What |
|---|---|---|
| API | `backend/app` (FastAPI, SQLAlchemy Core) | 87 routes under `/api`; sessions in an HttpOnly cookie or the `X-Echo-Session` header |
| Web app | `frontend/` (React 18, Vite, Tailwind) | 21 pages; every `api.*` call was matched against the backend's route table — all match |
| Database | SQLite locally, Postgres in production | 28 tables; schema created on start, new tables only (columns of existing tables never change) |
| Deployment | `api/index.py` (Vercel Python function), static files on the Vercel CDN | see DEPLOYMENT.md |
| Models (optional) | `llm.py` (Gemma, OpenAI-compatible), `embeddings.py` (Gemini / OpenAI-compatible / local hashing), `translator.py` (Sarvam / Google / Bhashini) | every model feature has a heuristic fallback |
| Tracking | `tracking.py` | every pipeline, answer, discovery and evaluation is a run; optional MLflow REST mirror |
| Tests | `backend/tests` (122), `scripts/e2e_crawl.mjs` (94 browser checks), `python -m app.evaluate`, `python -m app.regression` | |

Internal dependency map of the ingestion path (arrows = "calls"):

```
main.upload ─► pipeline.ingest ─► pipeline.process
                                   ├─ parsing.parse_file / chunk_document
                                   ├─ translator.translate_to_english ─► http_retry
                                   ├─ extract.extract ─► llm.chat_json ─► http_retry   (heuristic fallback)
                                   ├─ rules.apply_unit_rules                          (R1–R4)
                                   ├─ embeddings.Embedder ─► http_retry               (hashing fallback)
                                   ├─ rules.retire_units                              (R6, on reprocess)
                                   ├─ memory.link_document ─► rules.check_link (R5) ─► review.create
                                   ├─ cemetery.propose_from_document ─► review.create
                                   ├─ discovery.run_for_document ─► retrieval.search ─► access (SQL visibility)
                                   └─ features.extraction_report (F4 layer)
review.decide ─► rules.check_link (R5) ─► _apply ─► memories / edges ─► governance.audit_event
tracking.tracked ─► runs table ─► (background) MLflow REST mirror
```

No circular imports at module level (the few cross-module imports are done inside functions on purpose).

## 2. Original errors found, 3. root causes

| # | Error (how it was found) | Root cause |
|---|---|---|
| E1 | **Reprocessing a document corrupted approved memory** (probe: confirm a supersede, reprocess the newer document → the older decision stayed "superseded" with no link to anything, and the confirmed proposal pointed at a unit that no longer existed) | `pipeline._clear_derived` deleted every unit, link and discovery of the document and re-extracted with new ids |
| E2 | **Deleting a document left the same inconsistency** | same function, used by delete |
| E3 | **A proposal could be confirmed after its units were gone, or against a unit already superseded** | `review.decide` applied without checking the two units |
| E4 | **The MLflow mirror never worked against a real MLflow server** (live test against MLflow 3.18: HTTP 400 on `runs/log-batch`) | step names `claims (F4)` and `judge · issue · manager` became metric names; MLflow allows only `A-Z a-z 0-9 _ - . / space`. A 400 also paused the mirror for 5 minutes, so every later run showed "skipped" |
| E5 | **One stale chunk vector switched dense retrieval off for every user** | `build_index` used vectors only if *all* chunks had the current encoder's signature |
| E6 | **Search reported "keyword + vector + graph" when the query embedding had failed** | the failure was swallowed (`except: pass`) and the mode string was chosen from the index, not from what ran |
| E7 | **A failed translation was recorded as "skipped"** | the pipeline mapped every non-`translated` status to `skipped` |
| E8 | **No retry on any model call** | none implemented; one 429 or 503 dropped LLM extraction to the heuristic or the embedding to the local encoder |
| E9 | **Review references could repeat** (`R-0009` twice) | `next_ref` used row count + 1; deleting a row lowers the count |
| E10 | **No upload guard for "zip bombs"** (.docx / .pptx are zip files) | the parser unpacked without checking the expanded size |
| E11 | **The rules engine R1–R6 was missing**; future-dated documents were accepted | the rebuild (`2cb17d5`) removed TRIVORA's `ruleset.py`; nothing replaced it |
| E12 | Missing indexes on `proposals` (looked up on every upload), `edges.proposal_id`, `memories.chunk_id/status`, `runs(experiment, started_at)` | not declared |
| E13 | The embedding fallback in the pipeline and in chunk edits hard-coded 768 dimensions | literal `768` instead of `EMBEDDING_DIM` |

Checked and found **correct** (no change): visibility filtering in SQL before retrieval (`access.py`); failed
documents are invisible to retrieval (only `Ready` documents are searched); duplicate-file detection (409);
role guards on every route; validated JSON / citation / evidence ids on model replies; prompt-injection wrapper
`llm.as_document`; HttpOnly session cookie; account lock after 5 failed sign-ins; CORS from an allow-list (never
`*`); API keys never in error messages (the Google translator key is a URL parameter, but only the exception
*type* is ever logged); hash-chained audit log; MLflow token never returned by the API.

## 4–5. Files modified and what changed

| File | Change |
|---|---|
| `backend/app/rules.py` (new) | R1–R6 (§7). `apply_unit_rules`, `check_document_date`, `check_link`, `retire_units`, `policy` |
| `backend/app/http_retry.py` (new) | retry on timeouts, dropped connections, 429 / 500 / 502 / 503 / 504; two retries (0.5 s, 1.5 s, or Retry-After ≤ 5 s); other errors raised at once |
| `backend/app/pipeline.py` | stages are now `validate → parse → translate → chunk → extract → rules → embed → index → link → cemetery → discover → claims`, each recorded with its real status. Reprocess keeps the id of every unit extracted again and retires the rest under R6; delete retires all under R6. Translation failure is `fallback`. Embedding fallback uses `EMBEDDING_DIM`. R2 date check at upload |
| `backend/app/review.py` | R5 check before a confirm (409 with the reason, proposal left open); refs from the highest one in use; a proposal closed under R6 cannot be undone |
| `backend/app/memory.py` | link proposals go through `rules.check_link` (R5) |
| `backend/app/retrieval.py` | vectors used for every chunk that has one of the current encoder; `vector_chunks` in index stats; the reported mode says when vectors were off and why; warning logged |
| `backend/app/tracking.py` | MLflow names made valid (`mlflow_key`); a 4xx from MLflow marks that run failed with MLflow's own reason and no longer pauses the mirror; 5xx / 429 / unreachable still pause it for 5 minutes |
| `backend/app/translator.py` | status `failed` when a configured translator errors (original kept); retries |
| `backend/app/llm.py`, `embeddings.py` | retries through `http_retry` |
| `backend/app/parsing.py` | .docx / .pptx refused when they expand past 200 MB or 200:1 |
| `backend/app/db.py` | `EXTRA_INDEXES` created with `CREATE INDEX IF NOT EXISTS` (also on databases made before; checked on Postgres) |
| `backend/app/governance.py` | setting `rule_min_confidence` (0.70), editable in Admin → Settings |
| `backend/app/overview.py`, `main.py` | `GET /api/rules`; the rules and what they did on the last ingestion in `GET /api/admin/engines` |
| `frontend/src/pages/admin/Engines.tsx` | "Rules engine R1–R6" card |
| `backend/tests/test_orchestration.py` (new) | 21 tests (§13) |
| `backend/tests/test_hub.py` | step order now starts with `validate`; the fake HTTP response has the `status_code` a real one has |
| `scripts/e2e_crawl.mjs` | the MLflow test-connection check accepts either answer (local only, or a configured server) |
| `docs/ARCHITECTURE.md`, `README.md`, `DEPLOYMENT.md` | pipeline order, rules module, test count |

**Effect on existing data:** none destructive. New indexes only; no column added or changed. Units already
stored are kept. The next reprocess of a document matches its units by kind and statement and keeps their ids.

## 6. Dependencies

None added to `requirements.txt` or `package.json`. MLflow 3.18.0 was installed **only in a throwaway virtual
environment** to run a real tracking server for the mirror test; Echo talks to MLflow over REST and does not
import it.

**Follow-up security upgrade.** `pip-audit` found published advisories in three pinned packages: pypdf 5.1.0
(103, almost all crafted-PDF loops or memory exhaustion), starlette 0.41.3 via fastapi 0.115.6 (14: multipart and
large-file blocking, Range header, Host header) and python-multipart 0.0.20 (12: form parsing). Both
`requirements.txt` files now pin fastapi 0.165.2 (starlette 1.10.0), pydantic 2.14.4, pydantic-settings 2.16.4,
python-multipart 0.0.34 and pypdf 7.2.0; `pip-audit` then reports no known vulnerabilities. PDFs over 500 pages
are refused (`MAX_PDF_PAGES` in `parsing.py`). With these versions: 122 tests pass on SQLite and on PostgreSQL 16,
the regression check passes, the evaluation is unchanged (0 leaks), and the API boots under uvicorn and ingests a
SAMPLE PDF. FastAPI now warns that `@app.on_event` is deprecated; it still works.

## 7. Rules R1–R6 (adapted from TRIVORA `ruleset.py`, commit `777f9db`)

Order of execution on each extracted unit: R2 → R1 → R3 → R4 (the original order). R5 runs when a link is
proposed and again when a person confirms it; R6 when units are removed. No rule is skipped silently: every
ingestion run records, per rule, how many units it checked, refused or changed, and the refused statements
are kept on the run (tag `rules.refused`).

| Rule | Original | In Echo | Deviation and why |
|---|---|---|---|
| R1 Confidence gate | refuse < 0.70 | refuse < `rule_min_confidence` (0.70); 0.70–0.75 stored and sent to a person to verify | the verify band already existed |
| R2 Provenance | document id, title, startup, mentor pod, date not > 1 day ahead | upload refused if its date is > 1 day ahead (SAMPLE exempt: fixed fictional dates); every unit needs a statement and a source chunk of its own document; a malformed or future unit date is stored as **unknown** | Echo has no mentor pods; hub-wide documents have no startup by design |
| R3 Completeness | statement ≥ 12, rationale ≥ 20, no placeholders | statement ≥ 12 and no placeholder; placeholder reasons stored as "not stated"; decisions without a stated reason are **counted, not refused** | refusing them would drop facts the source states, against "never invent; store unknown" |
| R4 Deduplication | Jaccard ≥ 0.88 in a document, ≥ 0.94 against the startup's memory | same thresholds; the second only against units of documents with **exactly the same audience** | otherwise a private document could suppress a unit in a shared one — a leak, and lost knowledge for those who cannot see it |
| R5 Causal lifecycle | typed edges, no self-edges, forward in time, target still active | supersede = decision → decision, contradiction = fact / decision / change; no self-links; newer not dated before older; at confirm both units must exist and the older must be active | Echo's link kinds replace TRIVORA's four relation types |
| R6 Append-only | never delete; transition via edges | approved knowledge is never removed silently: removal closes confirmed links (decision record "closed", audit entry `memory.link_closed`), restores the statuses they set, and unchanged units keep their ids on reprocess | deleting a document stays possible for its owner or the manager (audited) |

On the 29 SAMPLE documents the rules checked 45 extracted units and refused none; R3 counted 6 decisions
with no stated reason. In the live workflow (§14) R4 refused two units that repeated knowledge already stored
for the same audience — the intended behaviour.

## 8–12. What was fixed, by area

* **APIs:** `/api/review/{id}/decide` returns 409 with the R5 reason instead of writing an inconsistent state;
  `/api/review/{id}/undo` returns 409 for a proposal closed under R6; `/api/documents/text` and `/api/documents`
  return 400 for a future date (R2); new `GET /api/rules`. All 71 distinct frontend calls match a backend route.
* **ML integrations:** retrieval keeps dense scores when part of the corpus uses another encoder, and reports
  honestly when vectors were not used; retries on the LLM, embedding and translation APIs; embedding fallback
  dimension follows the configuration. Embedding and query vectors use the same `Embedder` and signature, and
  vectors of different signatures are never compared (checked in `build_index`). PPR (`run_ppr`) and the
  vector-only baseline were left as they were; the evaluation numbers are identical before and after.
* **Orchestration:** two stages were not recorded (validation, indexing) and one was missing (rules); each is now
  a step of the run. The order matches the requested pipeline (embedding after rules).
* **Database:** indexes; unique references; reprocess and delete keep memory consistent.
* **Frontend:** rules card on Engines; earlier in this branch every page was aligned to the Users & Access
  layout. No console errors in the browser test for any role.
* **Security:** zip-bomb guard; R2 date validation; MLflow error text no longer contains the request URL;
  everything in "checked and found correct" (§2) re-verified.

## 13. Tests executed and 14. results

All numbers below are from runs in this session.

| Test | Result |
|---|---|
| `pytest` on SQLite | **121 passed** (100 before + 21 new); 122 after the dependency upgrade |
| `pytest` on PostgreSQL 16 | **121 passed**; 122 after the dependency upgrade |
| `python -m app.regression --check` | **passed** — existing outputs unchanged |
| `make eval` (fresh SAMPLE database) | identical to before: Ask Echo evidence decision 96%, source recall 100%, citation precision 69%, key fact 100% (24 questions); vector-only baseline source recall 95%; recall@5 hybrid 100% vs vector-only 95%; discovery 10/10; **leak test 774 + 204 checks, 0 leaks**. Known miss unchanged: h05 (founder) answers when it should say there is not enough evidence |
| Live MLflow 3.18 server | run mirrored, status FINISHED, 3 params, 17 metrics equal to Echo's own record, step trail as tag; with the server down, ingestion still succeeds and the run shows "mirror failed: ConnectError" |
| Existing Postgres database without the new indexes | indexes created on the next start |
| End-to-end workflow over HTTP on a running server (§14 below) | **17/17** |
| Browser crawl, every page for every role (`scripts/e2e_crawl.mjs`) | **94/94**, twice in a row. One earlier run had "admin: Task Queue opens" fail once; it did not reproduce in three later runs and a direct check of the page showed no error — recorded as a flaky check |
| Front-end type-check and build | passed |

The 21 new tests (`backend/tests/test_orchestration.py`) cover the requested areas: demo sign-in unchanged;
startup and health (through the session fixture); every stage runs in order with its real status; data passed
from stage to stage (units point at stored chunks of their own document); retrieval of the new document with a
citation; R1, R2, R3, R4 (including the same-audience limit), R5 (unit and API), R6 (reprocess keeps confirmed
links; delete restores statuses, closes the proposal, writes the audit entry, refuses undo); approval applied
only on confirm, reject leaves memory unchanged, undo restores; unique references after deletes; dense retrieval
with a stale chunk; query-embedding failure reported in the mode; vector-only baseline reports when it cannot
run; translation failure recorded as fallback; retry only on temporary errors; MLflow names; MLflow unreachable
does not break ingestion; zip bomb refused; indexes exist. Existing tests already covered parsing of every file
type, damaged files, translation detection for 22 languages, discovery, cemetery, F1–F5, the leak test, Vercel
start-up and the session cookie.

### Phase 12 — one document through the whole pipeline on a running server

Fresh database, `run_app.py` on port 8765, MLflow mirror on, all calls over HTTP. The founder of AgroSense
uploads a note that switches the startup from LoRa to a Wi-SUN mesh; the manager approves.

| # | Stage | Observed |
|---|---|---|
| 1 | Upload | 200, stage Ready |
| 2 | Validate | size, not empty, new content (sha256), role may upload, date |
| 3 | Parse | md, 342 characters |
| 4 | Translate | skipped: English |
| 5 | Extract | heuristic engine: 1 decision, 1 issue, both pointing at the stored chunk |
| 6 | Rules | R1–R4 ran; 0 refused; 1 decision without a stated reason counted |
| 7 | Embed | hashing-lexical:768, 1 vector (no embedding key in this environment) |
| 8 | Index | 1 chunk, 2 units stored |
| 9 | Retrieve | "Why did AgroSense move to a Wi-SUN mesh?" → answer cites the new note; mode keyword + vector + graph |
| 10 | Evolution | proposal R-0008: the new decision supersedes the SAMPLE decision "we will use LoRa for the node-to-gateway links…" |
| 11 | Approval | the older decision is still **active** while the proposal waits |
| 12 | Approve | manager confirms → confirmed |
| 13 | Memory update | older decision **superseded** from 2026-11-28, linked from the new one; decision history shows both |
| 14 | Audit | `document.upload` and `review.confirm R-0008` present; chain intact (41 entries) |
| 15 | Monitoring | run FINISHED; mirrored to MLflow; no ERROR entries in the system log |
| – | Duplicate upload | refused with 409 |

## 15. Remaining errors and limits (not fixed)

* **Live model services not exercised.** Gemma (LLM), Gemini embeddings and the Sarvam / Google / Bhashini
  translators were not called: no keys exist here and none were invented. Their request formats, validation,
  retries and fallbacks are covered by tests with stand-in HTTP servers only.
* **No OCR.** Images are refused with a clear message, and a scanned PDF without a text layer fails with "No
  readable text found". Adding OCR needs a Tesseract binary, which Vercel's Python runtime does not provide.
* **Ingestion is synchronous.** A document is processed inside its upload request (Vercel cannot keep
  background work alive). Very large documents are bounded by the function timeout; the Task Queue shows stuck
  or failed documents and reprocesses them.
* **Not one database transaction per document.** A stage failing after the index stage leaves the document
  `Failed` with its rows in place; such a document is hidden from retrieval (only `Ready` documents are
  searched) and reprocessing replaces its rows cleanly.
* **Editing a chunk does not re-extract its units** (only the F4 claims). Reprocess the document after editing.
* **MLflow artifacts and model registry are not used.** Echo trains no models; params, metrics and the step
  trail are mirrored, nothing is uploaded as an artifact.
* **Account lock can be triggered by anyone** who knows a demo username (5 wrong passwords lock it for 5 minutes).
  This is existing behaviour and was left as is, because changing demo-account sign-in was out of bounds.
  There is no per-IP rate limit on other endpoints.
* **The local encoder is lexical**, not semantic; it is labelled so on the Engines page and in every run.
* **One flaky browser check** (§13).

## 16. Missing external configuration

| Variable | Needed for | Status here |
|---|---|---|
| `DATABASE_URL` (Postgres) | persistent data on Vercel | set in Vercel by the owner; tests used a local Postgres 16 |
| `SESSION_SECRET` | sessions | must be set in production |
| `GEMMA_API_KEY`, `GEMMA_API_URL` | LLM extraction, judging, answers | not set — heuristics used |
| `EMBEDDING_API_KEY` | semantic vectors | not set — local encoder used |
| `TRANSLATOR_PROVIDER`, `TRANSLATOR_API_KEY` | Indian-language translation | not set — originals kept |
| `MLFLOW_TRACKING_URI` + token or user/password | MLflow mirror | not set in production; verified against a local server |

## 17. Deployment

Unchanged: see DEPLOYMENT.md. After deploying this branch, nothing has to be migrated by hand. On the first cold
start the new indexes are created, and the Engines page shows the rules. To check a deployment:
`GET /api/health`, then Admin → Engines (each engine's state and the rules), and Admin → Experiments → Test
connection if MLflow is configured. Nothing was pushed or deployed during this audit.

## 18. Recommended next steps

1. Set `EMBEDDING_API_KEY` and press **Re-embed all chunks**. Dense retrieval becomes semantic; the
   evaluation should then be run again and compared with the numbers above.
2. Run the evaluation with the LLM on (`GEMMA_API_KEY`) and record the numbers next to the heuristic ones.
3. Re-extract units after a chunk edit (§15).
4. Add a per-IP limit on sign-in attempts so that demo accounts cannot be locked by strangers, without
   changing their credentials.
5. If scanned documents matter, run OCR outside Vercel (for example a small worker with Tesseract) and upload
   its text.
6. Send the refused units (R1–R4) to the Review Inbox as an optional "check refused" list.

## Final orchestration diagram (as implemented)

```mermaid
flowchart TD
  U[Upload: file or pasted text] --> V["validate<br/>type · size · empty · duplicate sha256 · role · R2 date"]
  V --> P["parse<br/>PDF DOCX PPTX MD TXT EML CSV VTT<br/>(images refused: no OCR)"]
  P --> T["translate<br/>22 Indian languages → English<br/>original kept · fallback on failure"]
  T --> C["chunk<br/>by template"]
  C --> X["extract units<br/>LLM (validated) or heuristic"]
  X --> R["rules R1–R4<br/>confidence · provenance · completeness · dedup"]
  R --> E["embed chunks<br/>Gemini / OpenAI-compatible / local hashing"]
  E --> I["index<br/>chunks + units stored · unchanged units keep ids<br/>R6 retires removed units"]
  I --> L["link<br/>supersede / contradiction proposals (R5)"]
  I --> K["cemetery proposal"]
  I --> D["discover<br/>Forgotten Knowledge per recipient"]
  I --> F["claims (F4 layer)"]
  L --> Q[(Review Inbox)]
  K --> Q
  Q -->|person confirms · R5 re-checked| M[(Memory update<br/>status · validity dates · edges)]
  Q -->|reject / need info / undo| Q
  M --> A[(Audit log<br/>hash-chained)]
  V & P & T & C & X & R & E & I & L & K & D & F -.-> RUN[(Run record<br/>steps · params · metrics)]
  RUN -.->|background| ML[MLflow server]
  I --> G["retrieval index per access scope<br/>BM25 + vectors + phrase graph (PPR), RRF"]
  G --> ASK["Ask Echo · answers with citations"]
  S[(SQL visibility filter<br/>access.py)] --> G
```
