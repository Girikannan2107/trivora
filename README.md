<p align="center">
  <img src="frontend/public/echo-logo.svg" width="84" alt="Echo logo: an egg with a sprout and echo arcs" />
</p>

<h1 align="center">Echo</h1>

<p align="center"><b>The organisational memory of a college incubation hub.</b><br/>
Every decision and why it was made · forgotten fixes from other startups · a cemetery of stopped ideas with their lessons · cited answers that show each person only what their role may read.</p>

<p align="center">
  <img alt="Python 3.12+" src="https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white" />
  <img alt="FastAPI 0.165" src="https://img.shields.io/badge/FastAPI-0.165-009688?logo=fastapi&logoColor=white" />
  <img alt="React 18" src="https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black" />
  <img alt="PostgreSQL" src="https://img.shields.io/badge/PostgreSQL-Supabase%20%7C%20Neon-4169E1?logo=postgresql&logoColor=white" />
  <img alt="Vercel" src="https://img.shields.io/badge/Deploy-Vercel-000000?logo=vercel&logoColor=white" />
  <img alt="Tests: 158 passing" src="https://img.shields.io/badge/tests-158%20passing-16A34A" />
  <img alt="Leak test: 0 leaks" src="https://img.shields.io/badge/leak%20test-0%20leaks-16A34A" />
</p>

<p align="center">
  <img src="docs/images/dashboard.png" width="920" alt="Echo dashboard for the programme manager" />
</p>

> All documents, startups and people in this repository are **SAMPLE DATA** invented for the demo.

## Highlights

| | |
|---|---|
| **RAG with citations** | Ask in plain language; answers cite numbered source passages, follow-ups keep context, and thin evidence gets an honest *"not enough evidence"* |
| **HippoRAG-style graph retrieval** | BM25 + vectors + a phrase graph walked with Personalized PageRank, fused with RRF |
| **Graphical memory** | The **Memory Map**: an animated graph of every record you may see, with a spider chart and bar charts that filter it |
| **Reasoning** | Decision autopsies (context, alternatives, outcome, lesson), supersede and contradiction proposals, cause and dependency links |
| **Knowledge Cemetery** | Stopped ideas with why they stopped, what worked and what changed since |
| **Forgotten knowledge** | A new problem surfaces another startup's fix for the same mechanism, before anyone asks |
| **Any format in** | PDF, Word, PowerPoint, Markdown, text, transcripts, email, CSV, pasted text; 22 Indian languages |
| **Privileged login** | Four roles; visibility filtered in the SQL query before any search or model call; 0 leaks measured |
| **Fallback when the LLM is off** | Gemma when configured, validated and spend-capped; every feature also runs on built-in heuristics with no keys |
| **MLflow** | Every pipeline, answer and evaluation is a tracked run, mirrored to MLflow when configured |

One-page project summary mapped to the TRIVORA 2026 brief: [docs/ECHO_SUMMARY.md](docs/ECHO_SUMMARY.md).

---

## Contents

- [Highlights](#highlights)
- [Why Echo](#why-echo)
- [Features](#features)
- [Screens](#screens)
- [Architecture](#architecture)
  - [How a document becomes memory](#how-a-document-becomes-memory)
  - [How a question is answered](#how-a-question-is-answered)
- [Roles and access](#roles-and-access)
- [Tech stack](#tech-stack)
- [Getting started](#getting-started)
- [Deploy on Vercel](#deploy-on-vercel)
- [Configuration](#configuration)
- [Evaluation](#evaluation)
  - [Multi-hop benchmark](#multi-hop-benchmark)
- [Repository map](#repository-map)
- [Credits and disclosures](#credits-and-disclosures)

## Why Echo

A college incubation centre runs a new cohort every year. Founders graduate, mentors rotate, and what the hub learned leaves with them. Next year a team hits the same sensor dropout, applies for the same grant that was cut, or rebuilds the feature the last cohort abandoned. The knowledge was written down somewhere, in a mentor transcript, a board note or a retrospective, but nobody can find it or knows that it exists.

Echo reads those documents and turns them into a memory that people can question, that warns them before they repeat a mistake, and that never shows anyone a document their role may not read.

## Features

| | Feature | What it does | Where |
|---|---|---|---|
| 🗣️ | **Ask Echo** | Answers with numbered citations, follow-up questions, "what did we believe on date X", and an honest *"not enough evidence"*. "Why did we…" questions add a decision autopsy (context, alternatives, outcome, verdict, lesson); "who knows…" and "how did … evolve" questions show who still holds the knowledge and a project's history | Ask Echo |
| 🧠 | **Organisational memory** | Decisions, problems, fixes, changes and lessons with *why* and *who*. Proposes when a decision **supersedes** an older one and when two facts **contradict** | Decision Timeline, Review Inbox |
| 🕸️ | **Memory Map** | Every record you can see as one interactive graph: startups as hubs, decisions, problems, fixes, lessons and facts around them, and the people, systems and policies they name linking startups together. Filter by kind, startup and date; switch to *Over time* for one lane per startup. Nodes glide between views and the camera frames each search. Below the map, a spider chart of record kinds and bar charts of startups, people and link types are drawn from the same view, and clicking them filters the map. A search maps Echo's own retrieval onto the graph (numbered rings, neighbours lit), and a click shows the why, who, source passage and links. Built in the SQL-scoped query, about 10–25 ms on the sample data | Memory Map |
| 📡 | **Forgotten knowledge discovery** | When a new problem or idea arrives, Echo searches every startup's history for the same *mechanism*, not just the same words. Look-alikes are rejected with a reason | Forgotten Knowledge |
| 🪦 | **Knowledge cemetery** | Stopped ideas, features and pilots: what was tried, why it stopped, what worked, reusable assets, *what changed since*, and whether it is viable now | Knowledge Cemetery |
| ⚡ | **Draft Radar** | While you type a decision or issue, Echo recalls a past problem with the same mechanism and its fix, and warns when the draft reuses a superseded value or reverses a decision | Draft Radar |
| 📋 | **Action extractor** | On upload, extracts actions with a named owner and a due date (relative dates use the document's date), and flags actions that a later document shows were missed | Library |
| 📦 | **Large uploads** | A big file is read and embedded over several short requests, each within the server's time limit. The button shows the progress (*Embedding 412 of 1008 chunks…*), and a stopped upload continues from its saved part when reprocessed | Library, Task Queue |
| 🧭 | **Role map** | One table of which role opens each page and may do each action. The sidebar and every page's API are tested against it, for all four roles | Admin → Users & Access |
| 🔒 | **Leak-safe by design** | Private, shared and programme visibility, filtered in the SQL query *before* retrieval, discovery, graph expansion or any model call | everywhere |
| 📖 | **Automatic wiki** | A page for every person, team, system and policy named in documents you can read, with its decisions, rules, risks, lessons and sources. Managers add notes with revisions and rollback | Wiki |
| ❓ | **FAQ base** | Answers the programme team writes once; Ask Echo shows a matching entry beside its own answer. An entry is never more visible than its sources | FAQ, Ask Echo |
| 🌿 | **Fork and rewind a chat** | Continue a copy of a conversation from any answer, or go back to a question, change it and ask again. The original stays | Ask Echo |
| 🗂️ | **Task queue** | Documents waiting, running, paused, stuck or failed, with retry and continue; each document shows its parse → translate → chunk → … steps | Task Queue, Library |
| 🧪 | **Experiments** | Every pipeline, answer, discovery and evaluation is a run with params and metrics; charts over time, run comparison, and an optional mirror to any MLflow server | Admin → Experiments |
| 🇮🇳 | **22 Indian languages** | The interface in English and the 22 scheduled languages (machine-quality drafts for native review). Documents in any of them are detected, and translated to English for search when a translator key is set | everywhere |
| 🛡️ | **Governance** | Sign-in lockout, Review Inbox for proposals, a hash-chained audit log with CSV export, and protected demo accounts | Review Inbox, Admin |

## Screens

| Sign in | Ask Echo with sources |
|---|---|
| <img src="docs/images/signin.png" alt="Sign-in page with the demo accounts" /> | <img src="docs/images/ask.png" alt="Ask Echo with cited sources" /> |
| **Forgotten Knowledge** | **Knowledge Cemetery** |
| <img src="docs/images/discover.png" alt="Forgotten knowledge discovery" /> | <img src="docs/images/cemetery.png" alt="Knowledge cemetery" /> |
| **Decision Timeline** | **Review Inbox** |
| <img src="docs/images/timeline.png" alt="Decision timeline" /> | <img src="docs/images/review.png" alt="Review inbox" /> |
| **Memory Map** | **Memory Map · search mapped onto the graph** |
| <img src="docs/images/memory-map.png" alt="Memory map grouped by startup" /> | <img src="docs/images/memory-map-search.png" alt="Memory map with search results ringed and numbered" /> |
| **Memory Map · charts of the same view** | **Memory Map · charts for a search** |
| <img src="docs/images/memory-map-charts.png" alt="Spider chart and bar charts under the memory map" /> | <img src="docs/images/memory-map-search-charts.png" alt="Charts comparing search matches with everything in view" /> |
| **Memory Map · a record's detail** | **Memory Map · over time** |
| <img src="docs/images/memory-map-node.png" alt="Memory map with one record's detail open" /> | <img src="docs/images/memory-map-timeline.png" alt="Memory map with one lane per startup over time" /> |
| **Knowledge Library** | **Claims and actions from a document** |
| <img src="docs/images/library.png" alt="Knowledge library" /> | <img src="docs/images/f4-claims-report.png" alt="Claims and actions extracted from a document" /> |
| **Draft Radar** | **Wiki** |
| <img src="docs/images/f1-f2-draft-radar.png" alt="Draft radar with a déjà-vu alert and a guardrail warning" /> | <img src="docs/images/wiki.png" alt="Automatic wiki page" /> |
| **FAQ** | **Task Queue** |
| <img src="docs/images/faq.png" alt="FAQ base" /> | <img src="docs/images/tasks.png" alt="Processing task queue" /> |
| **A founder's dashboard (own startup only)** | **Interface in Tamil (one of 22 languages)** |
| <img src="docs/images/founder-dashboard.png" alt="Dashboard seen by a founder" /> | <img src="docs/images/language-tamil.png" alt="Echo with its interface in Tamil" /> |
| **Admin · Engines** | **Admin · Experiments** |
| <img src="docs/images/admin-engines.png" alt="Engines page" /> | <img src="docs/images/admin-experiments.png" alt="Experiments page with a metric chart" /> |
| **Admin · Evaluation** | **Admin · Audit Log** |
| <img src="docs/images/admin-evaluation.png" alt="Evaluation page" /> | <img src="docs/images/admin-audit.png" alt="Audit log page" /> |
| **Admin · Users & Access** | **Admin · Settings** |
| <img src="docs/images/admin-users.png" alt="Users page with protected demo accounts" /> | <img src="docs/images/admin-settings.png" alt="Settings page" /> |

**Working in Echo.** Every tab you open stays alive with its filters, answers and scroll position, and has its own URL. A change anywhere (an upload, a review decision, a FAQ edit) refreshes the tabs on screen and the other Echo tabs in your browser. The sidebar hides with the button at the top left or the <kbd>[</kbd> key. The sidebar state and the interface language are kept in preference cookies (`echo_sidebar`, `echo_lang`), with no personal data.

## Architecture

<p align="center"><img src="docs/images/architecture.svg" width="960" alt="Echo architecture: the browser, the Vercel CDN and Python function running FastAPI, Postgres and optional model APIs" /></p>

* **One deployment on Vercel.** The React web app is served by Vercel's CDN, and every `/api/*` request runs the FastAPI app (`backend/app`) inside one Python function (`api/index.py`). Same domain, so no CORS and no proxy. The session is an HttpOnly, `Secure` cookie.
* **Postgres through a transaction pooler.** Supabase (port 6543) or Neon, in `us-east-1` next to Vercel's `iad1`. Each function instance holds at most 5 connections, and a failed connection is reported by its cause (connection limit used up, wrong password, unknown host, timeout), never with the connection string. SQLite is used for local runs and tests.
* **Work that fits a 60-second function.** The SAMPLE data loads in resumable slices under a database lock. A large upload saves its chunks in `ingest_work`, works for about 30 seconds per request, and continues in the next one.
* **Models are optional.** Gemma for extraction, judging and answers, Gemini embeddings, Sarvam translation. Each model reply is validated, and each feature has a heuristic fallback, so the whole product runs, and is evaluated, with no keys at all.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) (modules, tables, trust boundaries) and [docs/FEATURES_F1_F5.md](docs/FEATURES_F1_F5.md).

### How a document becomes memory

<p align="center"><img src="docs/images/pipeline.svg" width="960" alt="The ingestion pipeline: validate, parse, translate, chunk, extract, rules, embed, index, link, cemetery, discover, claims" /></p>

Each upload is one tracked run, and every step is recorded with its timings and counts. Extracted units pass six rules before they become memory:

| Rule | What it enforces |
|---|---|
| **R1 Confidence gate** | A unit below 0.70 confidence is not stored as memory; low-confidence units go to the Review Inbox |
| **R2 Provenance stamp** | No future document dates; every unit keeps its source chunk; a bad unit date is stored as `unknown` |
| **R3 Completeness** | Statements of at least 12 characters, with no placeholders |
| **R4 Deduplication** | A unit already in memory is not stored twice |
| **R5 Causal lifecycle** | A supersede link runs from the newer unit to the older one, and the older unit must still be active when the link is confirmed |
| **R6 Append-only memory** | Removing a unit closes its confirmed links, with an audit entry; nothing is silently overwritten |

### How a question is answered

1. **Scope.** The caller's role and startups become a SQL `WHERE` clause (`access.py`). Nothing outside it is loaded.
2. **Hybrid retrieval.** Three rankers are fused with reciprocal rank fusion, then reranked by query coverage:
   * BM25 keyword search with concept expansion ("dropouts" → connectivity, "pilot" → trial);
   * dense vectors (768 dimensions);
   * a phrase graph walked with Personalized PageRank, following HippoRAG's idea.
3. **Evidence check.** If the best passage does not cover enough of the question, Echo says it does not have enough evidence instead of guessing.
4. **Answer.** With a model, Echo answers from numbered passages, and citations that point outside them are dropped. Without one, it builds a memory-first extractive answer. Either way, a cited decision that was later superseded is flagged.

## Roles and access

<p align="center"><img src="docs/images/role-map.png" width="920" alt="The role map in Admin → Users & Access: pages and actions for each role" /></p>

| Role | Pages | Sees inside the pages |
|---|---|---|
| **Founder** | Dashboard, Ask Echo, Library, Wiki, FAQ, Forgotten Knowledge, Cemetery, Timeline, Draft Radar, Profile | Programme documents, shared documents of their own startup, own private uploads |
| **Mentor** | Same pages as a founder | Programme documents, shared documents of assigned startups and of the hub, own private uploads |
| **Programme manager** | Plus Review Inbox and Task Queue | Every document |
| **Platform admin** | Plus Engines, Experiments, Evaluation, Users & Access, Settings, Audit Log | Every document |

The map lives in [`backend/app/rolemap.py`](backend/app/rolemap.py) and is served at `GET /api/access/map`. [`backend/tests/test_rolemap.py`](backend/tests/test_rolemap.py) fails if the sidebar or any page's API disagrees with it. Visibility itself is decided per document in the database query, never after the fact.

## Tech stack

| Layer | Technology | Why |
|---|---|---|
| **Web app** | React 18, TypeScript 5, Vite 6, Tailwind CSS 3, lucide-react | Fast builds, typed API calls, one design system |
| **API** | Python 3.12+, FastAPI 0.165, Pydantic 2 | Typed request models, role checks as dependencies |
| **Database access** | SQLAlchemy 2 Core, psycopg 3 | Plain SQL with visibility in every `WHERE` clause |
| **Store** | PostgreSQL (Supabase transaction pooler or Neon); SQLite locally | Durable data; zero-setup local runs |
| **Document parsing** | pypdf, python-docx, python-pptx; email, CSV, VTT, Markdown, text | Text with page numbers from common formats; PDFs up to 500 pages |
| **Retrieval** | BM25, numpy dense vectors, phrase graph with Personalized PageRank, RRF | Hybrid search that works with or without an embedding key |
| **Models (optional)** | Gemma (OpenAI-compatible chat), Gemini embeddings, Sarvam translation | Better extraction and answers; every reply validated, with a fallback |
| **Run tracking** | `runs` table, optional MLflow REST mirror (DagsHub, Databricks, self-hosted) | Every pipeline, answer and evaluation is measurable |
| **Hosting** | Vercel: CDN for the web app, one Python function for the API | One domain, no servers to run |
| **Testing** | pytest (158 tests), Playwright crawl of every tab for every role, `make eval` | Behaviour, permissions and quality are all checked |
| **Containers** | Docker and docker-compose with Postgres | Everything locally in one command |

## Getting started

### Prerequisites

* Python 3.12 or newer
* Node.js 20 or newer, with npm
* Git and `make`
* Optional: Docker, for the all-in-one container with Postgres

No database or model keys are needed to run Echo locally: it uses SQLite and its heuristic engines, and loads the SAMPLE data on first start.

### Run it locally

1. Clone the repository and enter it:

```bash
git clone https://github.com/Girikannan2107/trivora.git
```

```bash
cd trivora
```

2. Install the backend and frontend dependencies:

```bash
make install
```

3. Start the API on http://localhost:8000 (SQLite, SAMPLE data):

```bash
make dev-api
```

4. In a second terminal, start the web app on http://localhost:5173 (it sends `/api` to port 8000):

```bash
make dev-web
```

5. Open http://localhost:5173 and sign in with a demo account. The password for all of them is `echo2026`.

| Username | Role | Sees |
|---|---|---|
| `manager` | Programme Manager | every document; reviews proposals; Task Queue |
| `admin` | Platform Administrator | every document, plus engines, runs, evaluation, users, settings and audit |
| `mentor` | Mentor (IoT & hardware) | assigned startups and programme documents |
| `founder` | Founder · AgroSense | own startup and programme documents |
| `paykirana` | Founder · PayKirana | own startup and programme documents |

The demo accounts are protected: an admin cannot disable them, change their role or reset their password, and they are restored at startup if they were changed.

### A five-minute tour

1. Sign in as `manager` and open **Ask Echo**. Ask *"Why did PayKirana switch away from Northbank?"* and open a citation.
2. Open **Forgotten Knowledge** and check a new problem, for example *"Our soil sensor gateway modem stops reporting overnight and reconnects only in daylight; the solar battery runs low before dawn."* Echo finds VitalLink's fix for the same mechanism, and lists the look-alikes it rejected.
3. Open **Knowledge Cemetery** and pick a stopped idea: why it stopped, what worked, and what has changed since.
4. Sign out and sign in as `founder`: the Dashboard and Library show 22 documents instead of the manager's 29, because other startups' shared and private documents are filtered out in the database query.
5. Open **Memory Map** and search *"Why did VitalLink have night-time data gaps?"*: the camera frames the matches, and the spider chart compares them with everything you can see. Click a startup bar to show only that startup.
6. Sign in as `admin` and open **Users & Access** to see the role map, or **Evaluation** to run the leak test.

### Run with Docker

Everything in one container with Postgres, on http://localhost:8000:

```bash
make docker
```

### Test, evaluate and build

Backend tests (all must pass before a commit):

```bash
make test
```

Full evaluation on a fresh SAMPLE database; it writes `docs/EVALUATION_REPORT.md` and must report 0 leaks:

```bash
make eval
```

Production build and type-check of the web app:

```bash
make build
```

Browser test of every tab for every role (needs `make dev-api` running and `make build` done):

```bash
make e2e
```

## Deploy on Vercel

The short version is below. The full steps, the error messages and what was verified are in [DEPLOYMENT.md](DEPLOYMENT.md).

1. **Database.** Create a Supabase project in `us-east-1`. Under *Connect*, copy the **Transaction pooler** URI (port **6543**, not the Session pooler on 5432) and add `?sslmode=require`. Neon also works, or connect either one under Vercel → Storage, which sets `POSTGRES_URL`.
2. **Import.** Import the repository into Vercel and keep the root directory as the repository root.
3. **Environment variables** (Production and Preview):
   * `DATABASE_URL`: the connection string from step 1.
   * `SESSION_SECRET`: 32 or more random characters, for example from `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
4. **Deploy.** `vercel.json` builds the web app and routes `/api/*` to the API function.
5. **First visit.** The first visit loads the SAMPLE data, and the sign-in page waits for it by itself.

**Troubleshooting.** If a page says *"the database refused new connections because its connection limit is used up"*, `DATABASE_URL` most likely points at the Session pooler (port 5432). Switch it to the Transaction pooler on port 6543 and redeploy.

## Configuration

All settings are environment variables. [`.env.example`](.env.example) lists them with comments; copy it to `.env` for local runs and never commit `.env`.

| Variable | Default | Purpose |
|---|---|---|
| `DATABASE_URL` | empty (SQLite locally) | Postgres connection string. Required on Vercel. `POSTGRES_URL` is read next |
| `SESSION_SECRET` | none | Signs session tokens. Required in production, 32+ characters |
| `APP_ENV`, `COOKIE_SECURE` | `development`, `false` | Production mode and secure cookies |
| `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_CONNECT_TIMEOUT` | 2, 3, 10 s on Vercel | Connections per instance and how long to wait for the database |
| `INGEST_BUDGET_S` | 0 (30 s on Vercel, no limit elsewhere) | Time one request may spend on an upload before continuing in the next |
| `AUTO_SEED_DEMO`, `SHOW_DEMO_LOGINS`, `DEMO_PASSWORD` | `true`, `true`, `echo2026` | SAMPLE data and demo accounts |
| `GEMMA_API_URL`, `GEMMA_API_KEY`, `GEMMA_MODEL_NAME` | empty key | Optional chat model for extraction, judging and answers |
| `ECHO_SPEND_CAP_USD` | 5 | Spending cap for model calls |
| `EMBEDDING_PROVIDER`, `EMBEDDING_API_KEY`, `EMBEDDING_MODEL_NAME`, `EMBEDDING_DIM` | empty key, 768 | Optional semantic embeddings (re-embed from Admin → Engines after a change) |
| `TRANSLATOR_PROVIDER`, `TRANSLATOR_API_URL`, `TRANSLATOR_API_KEY` | `sarvam`, empty key | Optional translation of the 22 languages to English |
| `MLFLOW_TRACKING_URI` and credentials | empty | Optional mirror of runs to an MLflow server |
| `ECHO_ANTHROPIC_API_KEY` | empty | Read only if a Claude engine is added. `ANTHROPIC_API_KEY` is never used |

## Evaluation

Run with `make eval` on a fresh SAMPLE database with no model keys. The full report is in [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md), and the method and caveats are in [AI_EVALUATION.md](AI_EVALUATION.md).

| Measure | Echo (hybrid) | Vector-only baseline |
|---|---|---|
| Evidence decision (answer vs. "not enough evidence"), 24 questions | 96% | 100% |
| Expected source retrieved | 100% | 95% |
| Key fact present in the answer | 100% | 95% |
| Recall@5, 20 answerable questions | **100%** | 95% |
| Citation precision | 69% | n/a |
| Forgotten-knowledge cases fully right (including look-alikes to reject) | 10 / 10 | n/a |
| Supersede · contradiction · cemetery reason | 1/1 · 1/1 · 3/3 | n/a |
| **Leak test**: every user × every document × every feature | **0 leaks in 774 checks** | n/a |
| Leak test for claims, entities, radar, autopsy, history and Memory Map views | **0 leaks in 333 checks** | n/a |

These are honest numbers on a small, hand-built set, not a benchmark. The baseline does better on the evidence decision. Some generic fixes were made after the held-out results were seen, so treat the held-out split as optimistic. The one known miss (`h05`) is a founder asking about mentor-council notes they may not read: Echo answers from the programme handbook instead of saying it lacks evidence. No data leaked, but the answer is still wrong.

### Multi-hop benchmark

[`scripts/bench_multihop.py`](scripts/bench_multihop.py) runs Echo's unchanged `retrieval.search`, with no model keys, on the three multi-hop sets HippoRAG 2 reports on. Each set has 1,000 questions over the corpora the HippoRAG authors publish, and the metric is passage recall (gold passages chosen as in HippoRAG's `main.py`). Results: [docs/BENCHMARK_MULTIHOP.json](docs/BENCHMARK_MULTIHOP.json).

| Recall@2 / Recall@5 | MuSiQue | 2WikiMultiHopQA | HotpotQA |
|---|---|---|---|
| Echo hybrid (default) | 21.4 / 30.5 | 44.9 / 56.0 | 46.8 / 62.6 |
| BM25 baseline | **34.2 / 45.0** | **55.2 / 66.1** | **57.2 / 74.0** |
| Echo vector only (local hashing vectors) | 6.8 / 8.8 | 22.1 / 29.2 | 28.7 / 37.4 |

**Known miss: plain BM25 beats Echo's default on all three sets.** Without keys the phrase graph comes from rules and the vectors are lexical hashes, so the extra signals add noise on long multi-hop questions. Echo's default also takes 0.9–1.6 s per question here, against under a millisecond for BM25. HippoRAG 2's published gains need an LLM extractor and neural embeddings, which this run did not use. These numbers are not a claim against HippoRAG 2's results.

## Repository map

```
api/index.py         Vercel Python function: loads the whole FastAPI app
backend/app/         FastAPI app
  access.py          visibility as SQL WHERE clauses (every read goes through it)
  rolemap.py         which role opens each page and may do each action
  pipeline.py        resumable ingestion: validate → … → claims, one tracked run
  rules.py           rules R1–R6
  retrieval.py       BM25 + vectors + phrase graph (PPR) + RRF
  memorymap.py       the Memory Map graph, filters and search, built from the SQL-scoped reads
  ask.py memory.py discovery.py cemetery.py review.py hub.py features.py
  db.py config.py    tables, connection pool, settings
  governance.py      audit log and settings (tracking.py: runs, evaluate.py: evaluation)
  seed.py            SAMPLE data and demo accounts
backend/tests/       pytest: API, permissions, role map, large uploads, resilience, LLM paths
frontend/src/        React app: App.tsx (routes = sidebar), pages/, api.ts, store.ts, i18n.ts, charts.tsx
scripts/             e2e_crawl.mjs (every tab for every role), bench_multihop.py, SAMPLE report PDFs
data/sample/         SAMPLE dataset: documents, startups, users, expected results
eval/                evaluation questions and discovery cases
docs/                architecture, evaluation report, images and diagrams
```

## Credits and disclosures

* The retrieval graph follows the idea of **HippoRAG** (phrase graph and Personalized PageRank).
* The knowledge-base operations follow the feature set of **WeKnora**: hybrid search, chunk editing, pipeline stages, role-based access, an automatic wiki, a parsing timeline with a task queue, a FAQ base and chat forking.

Both are re-implemented here: no code was copied. See [DISCLOSURES.md](DISCLOSURES.md) for this and for AI assistance.
