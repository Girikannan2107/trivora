<p align="center">
  <img src="frontend/public/echo-logo.svg" width="84" alt="Echo logo: an egg with a sprout and echo arcs" />
</p>

<h1 align="center">Echo</h1>
<p align="center"><b>The organisational memory of a college incubation hub.</b><br/>
Every decision and why it was made · forgotten solutions from other startups · a cemetery of stopped ideas with their lessons · cited answers that show each person only what their role may read.</p>

<p align="center">
  <img src="docs/images/dashboard.png" width="900" alt="Echo dashboard for the programme manager" />
</p>

> All documents, startups and people in this repository are **SAMPLE DATA** invented for the demo.

---

## Why Echo

A college incubation centre runs a new cohort every year. Founders graduate, mentors rotate, and what the hub learned leaves with them. Next year a team hits the same sensor dropout, applies for the same grant that was cut, or rebuilds the feature the last cohort abandoned. The knowledge was written down somewhere, in a mentor transcript, a board note or a retrospective, but nobody can find it or knows that it exists.

Echo reads those documents and keeps:

| | What Echo does | Where |
|---|---|---|
| 🗣️ | **Ask Echo**: answers with numbered citations, follow-up questions, "what did we believe on date X", and an honest *"not enough evidence"* | Ask Echo |
| 🧠 | **Organisational memory**: decisions, problems, fixes, changes and lessons with *why* and *who*. Proposes when a decision **supersedes** an older one and when two facts **contradict** | Decision Timeline, Review Inbox |
| 📡 | **Forgotten Knowledge Discovery**: when a new problem or idea arrives, Echo searches every startup's history for the same *mechanism*, not just the same words. Look-alikes are rejected with a reason | Forgotten Knowledge |
| 🪦 | **Knowledge Cemetery**: stopped ideas, features and pilots: what was tried, why it stopped, what worked, reusable assets, *what changed since*, and whether it is viable now | Knowledge Cemetery |
| 🔒 | **Leak-safe by design**: private / shared / programme visibility, filtered in the SQL query *before* retrieval, discovery, graph expansion or any model call | everywhere |
| ⚡ | **Draft Radar (F1 + F2a)**: while you type a decision or issue, Echo recalls a past problem with the same mechanism and its fix, and warns when a draft reuses a superseded value or reverses a decision | Draft Radar |
| 🔬 | **Decision autopsy (F2b)**: for "why did we…" questions, it lays out context, alternatives, what happened, a verdict (reversed / held up …) and the lesson, beside the unchanged answer | Ask Echo |
| 🚌 | **Bus factor (F3)**: who still knows each system or policy. A person counts as departed only when a document says so | Bus Factor |
| 📋 | **Action extractor (F4)**: on upload, extracts actions with a named owner and a due date (relative dates use the document's date), and flags actions that a later document shows were missed | Library |
| ⏪ | **Project replay (F5)**: a project's decisions, rollouts, blockers and reversals in order, plus the state on any date | Project Replay |
| 🛠️ | **Knowledge-base operations**: hybrid search, chunk viewing and editing with revisions, reprocessing, re-embedding, role-based access, a hash-chained audit log, run tracking and evaluation | Library, Admin |

## Screens

| Sign in | Ask Echo with sources |
|---|---|
| <img src="docs/images/signin.png" alt="Sign-in page" /> | <img src="docs/images/ask.png" alt="Ask Echo with cited sources" /> |
| **Forgotten Knowledge** | **Knowledge Cemetery** |
| <img src="docs/images/discover.png" alt="Forgotten knowledge discovery" /> | <img src="docs/images/cemetery.png" alt="Knowledge cemetery" /> |
| **Decision Timeline** | **Review Inbox** |
| <img src="docs/images/timeline.png" alt="Decision timeline" /> | <img src="docs/images/review.png" alt="Review inbox" /> |
| **Knowledge Library** | **Admin · Evaluation** |
| <img src="docs/images/library.png" alt="Knowledge library" /> | <img src="docs/images/admin-evaluation.png" alt="Evaluation page" /> |
| **Draft Radar (F1 + F2a)** | **Project Replay (F5)** |
| <img src="docs/images/f1-f2-draft-radar.png" alt="Draft radar with a déjà-vu alert and a guardrail warning" /> | <img src="docs/images/f5-project-replay.png" alt="Project replay with a snapshot date" /> |
| **Bus Factor (F3)** | **Action extractor in the Library (F4)** |
| <img src="docs/images/f3-bus-factor.png" alt="Bus factor table" /> | <img src="docs/images/f4-claims-report.png" alt="Claims and actions extracted from a document" /> |
| **Admin · Engines** | **Admin · Flow Track (runs)** |
| <img src="docs/images/admin-engines.png" alt="Engines page" /> | <img src="docs/images/admin-flowtrack.png" alt="Flow track page" /> |
| **Admin · Users & Access** | **Admin · Audit Log** |
| <img src="docs/images/admin-users.png" alt="Users page" /> | <img src="docs/images/admin-audit.png" alt="Audit log page" /> |

## Architecture

<p align="center"><img src="docs/images/architecture.svg" width="960" alt="Echo architecture: browser to the Vercel CDN and the Vercel Python function running the API, to Postgres and optional model APIs" /></p>

* **Everything on Vercel**: the React + Vite + Tailwind web app is served by Vercel's CDN, and every `/api/*` request runs the FastAPI app (`backend/app`) inside one Python function (`api/index.py`). Same domain, so no CORS and no proxy; the session is an HttpOnly, `Secure` cookie.
* **Data in Postgres**: Supabase or Neon, in `us-east-1` next to Vercel's `iad1`. The SAMPLE data loads in resumable slices with database locks, so it fits within Vercel's function time limit even when several functions cold-start at once. SQLite is used for local runs.
* **Run tracking**: every pipeline, query and evaluation is a run in Echo's own database (Admin → Flow Track), optionally mirrored to an MLflow server.
* **Models are optional**: Gemma for extraction, judging and answers, Gemini embeddings, Sarvam translation for Indian languages. Each model reply is validated, and each feature has a heuristic fallback, so the whole product runs, and is evaluated, with no keys at all.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). For how F1–F5 were added without changing the existing features, step by step, see [docs/FEATURES_F1_F5.md](docs/FEATURES_F1_F5.md).

### How a document becomes memory

```
upload ─► parse ─► translate ─► chunk ─► embed ─► extract units ─► verify ─► link ─► cemetery ─► discover
          pdf docx    Tamil/Hindi   by section  Gemini or   decision, problem,   low-confidence  supersedes /    stopped ideas   same mechanism in
          pptx eml    → English     with page   local hash  fix, change, stop,   units go to     contradicts     merged across   another startup's
          csv txt md  (original     numbers                 lesson, fact, idea   the Review      older memory    documents       history → notify
                      kept)                                 with why / who       Inbox                                           owner + mentors
```

Every step is recorded as a run with timings and counts (Admin → Flow Track), and mirrored to MLflow when configured.

### How a question is answered

1. **Scope.** The caller's role and startups become a SQL `WHERE` clause. Nothing outside it is loaded.
2. **Hybrid retrieval.** Three rankers are fused with reciprocal rank fusion and then reranked by query coverage:
   * BM25 keyword search with concept expansion ("dropouts" → connectivity, "pilot" → trial)
   * dense vectors
   * a phrase graph walked with Personalized PageRank, following HippoRAG's idea
3. **Evidence check.** If the best passage does not cover enough of the question, Echo says it does not have enough evidence instead of guessing.
4. **Answer.** With an LLM, Echo answers from numbered passages, and citations that point outside them are dropped. Without one, it builds a memory-first extractive answer. Either way, a cited decision that was later superseded is flagged.

## Quick start (local)

```bash
make install
```

```bash
make dev-api
```

```bash
make dev-web
```

Open http://localhost:5173 and sign in with a demo account (password `echo2026`):

| Username | Role | Sees |
|---|---|---|
| `manager` | Programme Manager | everything; reviews proposals |
| `admin` | Platform Administrator | everything + engines, runs, evaluation, users, settings, audit |
| `mentor` | Mentor (IoT & hardware) | assigned startups + programme documents |
| `founder` | Founder · AgroSense | own startup + programme documents |
| `paykirana` | Founder · PayKirana | own startup + programme documents |

Other ways to run Echo:
* Everything in one container with Postgres: `make docker` (http://localhost:8000).
* Tests: `make test`.
* Full evaluation: `make eval`.

## Deploy on Vercel

The short version is below. The full steps, the error messages and what was verified are in [DEPLOYMENT.md](DEPLOYMENT.md).

1. **Database.** Create a Supabase project in `us-east-1` and copy its *Session pooler* connection string, adding `?sslmode=require`. (Or connect Neon or Supabase under Vercel → Storage, which sets `POSTGRES_URL`.)
2. **Vercel.** Import the repository and keep the root directory as the repository root.
3. **Environment variables** (Production and Preview):
   * `DATABASE_URL`: the connection string.
   * `SESSION_SECRET`: 32+ random characters.
4. **Deploy.** `vercel.json` builds the web app and routes `/api/*` to the API function. The first visit loads the SAMPLE data, and the sign-in page waits for it by itself.

## Evaluation (SAMPLE data, no model keys)

Run with `make eval`. The full report is in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md), and the method and caveats are in [AI_EVALUATION.md](AI_EVALUATION.md).

| Measure | Echo (hybrid) | Vector-only baseline |
|---|---|---|
| Evidence decision (answer vs. "not enough evidence"), 24 questions | 96% | 100% |
| Expected source retrieved | 100% | 95% |
| Key fact present in the answer | 100% | 95% |
| Recall@5, 20 answerable questions | **100%** | 95% |
| Citation precision | 69% | n/a |
| Forgotten-knowledge cases fully right (incl. look-alikes to reject) | 10 / 10 | n/a |
| Supersede · contradiction · cemetery reason | 1/1 · 1/1 · 3/3 | n/a |
| **Leak test**: every user × every document × every feature | **0 leaks in 774 checks** | n/a |
| Leak test for F1–F5 (claims, entities, radar, autopsy, bus factor, replay) | **0 leaks in 204 checks** | n/a |
| Acceptance tests T1–T7 for F1–F5, incl. regression of every existing answer | **7 / 7 pass** | n/a |

These are honest numbers on a small, hand-built set. Some generic fixes were made after the held-out results were seen, so treat the held-out split as optimistic. The one miss (`h05`) is a founder asking about mentor-council notes they may not read: Echo answers from the programme handbook instead of saying it lacks evidence. The data stayed hidden, but the answer is still wrong.

## Repository map

```
backend/app/        FastAPI app: access (visibility), pipeline, retrieval, ask, memory,
                    discovery, cemetery, review, governance, tracking, evaluate, seed
backend/tests/      API, permission and LLM-path tests (pytest)
frontend/           React web app (Vite, Tailwind, lucide icons)
api/index.py        Vercel Python function: runs the whole API
scripts/            manual_edge_cases.py (the hand-run test behind docs/SAMPLE_REPORT.md)
data/sample/        SAMPLE dataset: 31 documents, 5 startups, users, expected results
eval/               evaluation questions and discovery cases
docs/               architecture, decisions, progress, evaluation report, images
```

## Credits and disclosures

* The retrieval graph follows the idea of **HippoRAG** (phrase graph + Personalized PageRank).
* The knowledge-base operations follow the feature set of **WeKnora**: hybrid search, chunk editing, pipeline stages and RBAC.

Both are re-implemented here: no code was copied. See [DISCLOSURES.md](DISCLOSURES.md) for this and for AI assistance.
