# Echo: project summary

**TRIVORA 2026 · Project Echo.** Echo is the organisational memory of a college incubation hub. It turns scattered meeting transcripts, emails, reports and decision notes into one searchable, permission-safe memory. Echo answers questions with cited sources, remembers *why* decisions were made, links related knowledge across startups, keeps a cemetery of stopped ideas, and surfaces forgotten knowledge before anyone asks for it.

All data in the demo is fictional and labelled **SAMPLE**.

**Keywords:** RAG · HippoRAG · graphical model (knowledge graph + Memory Map) · Knowledge Cemetery · ingest any format · privileged role-based login · reasoning (decision autopsy) · fallback when the LLM is off · MLflow · Generative AI · Vercel cloud

---

## 1. The problem and Echo's answer

| The problem (from the brief) | What Echo does |
|---|---|
| Knowledge is scattered across meetings, emails, documents and reports | One ingestion pipeline for every common format, building a single memory |
| Decisions and their reasons are forgotten | Every decision is stored with its *why*, *who*, alternatives and source, and "Why did we…" questions get a decision autopsy |
| People repeat old discussions and re-solve old problems | Forgotten Knowledge Discovery and Draft Radar surface past problems with the same mechanism, and their fixes |
| Plain keyword search finds words, not meaning | Hybrid RAG: BM25, vectors and a HippoRAG-style knowledge graph, fused and re-ranked |
| Different people may see different things | Visibility is enforced in the database query, before any search or AI call |

## 2. Key features

### RAG support: Ask Echo
- Ask in natural language and get an answer with **numbered citations** to the original passages.
- Contextual **follow-up questions** are supported.
- Time-travel questions are supported ("what did we believe on date X?").
- When the evidence is too thin, Echo gives an honest *"not enough evidence"* answer instead of guessing.
- Chats can be **forked or rewound** from any answer.
- Retrieval fuses three signals with reciprocal-rank fusion and a coverage re-rank:
  - BM25 keyword search with concept expansion;
  - vector search;
  - the knowledge graph.

### HippoRAG-style graph retrieval
- Inspired by **HippoRAG 2**, implemented independently (ideas only, no copied code).
- Phrases and entities from each passage form a graph, and **Personalized PageRank** over it finds passages connected to the question through several hops, not just matching words.
- Echo was benchmarked on HippoRAG 2's own multi-hop sets (MuSiQue, 2WikiMultiHopQA and HotpotQA, 1,000 questions each). The results are in section 4.

### Graphical model: the Memory Map and knowledge graph
- **Memory Map:** an interactive graph of everything the signed-in user may see. Each startup is a hub, with its decisions, problems, fixes, lessons and facts around it. People, systems and policies link startups together.
  - Edges show *replaces*, *contradicts*, *solves*, *lesson from*, *caused by* and *depends on*.
  - Filters: kind, startup and date.
  - An **Over time** view shows one lane per startup.
  - A search maps Echo's retrieval onto the graph as numbered rings.
  - Clicking a record shows its why, who, source passage and links.
  - The map is built in about 10–25 ms on the sample data.
- **Knowledge graph** of people, teams, systems, policies and projects, with an automatic **Wiki** page for each.
- New uploads appear on the map automatically.

### Knowledge Cemetery
- A record of stopped ideas, features and pilots, and for each one:
  - what was tried and why it stopped;
  - what worked, and the reusable assets;
  - **what has changed since**, and whether it is viable now.
- Stopped work becomes a reusable asset, not lost history.

### Forgotten Knowledge Discovery (the brief's innovation element)
- When a new problem or idea arrives, Echo searches every startup's history for the **same mechanism**, not just the same words.
- It explains why each match is relevant, cites the source, and rejects look-alikes with a reason.
- **Draft Radar:** while someone types a decision or issue, Echo recalls a past problem and its fix. It warns when a draft reuses a superseded value or reverses an earlier decision.

### Ingest by any format
- Supported formats: **PDF** (page numbers kept), **Word (DOCX)** (headings and tables kept), **PowerPoint (PPTX)** (one section per slide), Markdown, plain text, **meeting transcripts** (TXT/VTT), **email exports (.eml)**, **CSV**, and pasted text.
- Content in **22 Indian languages** is detected, and translated to English for search when a translator key is set.
- Large uploads are processed in resumable steps. The Task Queue shows each step (parse → translate → chunk → embed → extract) and lets you retry or continue.
- On upload Echo extracts decisions, problems, fixes, changes, lessons and facts. It also extracts **actions with an owner and due date**, and flags actions that a later document shows were missed.

### Privileged, role-based login
- Four roles: **Platform Administrator**, **Programme Manager**, **Mentor** and **Founder**.
- One table (the role map) defines which pages and actions each role gets, and tests check every page and its API against it for all four roles.
- Documents can be **private, shared or programme**-wide.
  - Filtering happens **in the SQL query, before** retrieval, discovery, graph expansion or any LLM call. Nothing is filtered after the fact.
  - A founder sees only their own startup's documents plus programme-wide ones.
- Security controls:
  - signed sessions in an HttpOnly cookie;
  - sign-in lockout;
  - a **hash-chained audit log** with CSV export;
  - protected demo accounts.

### Reasoning: why things happened
- **Decision autopsy:** "Why did we…" questions return the context, the alternatives considered, the outcome, a verdict and the lesson.
- **Memory evolution:** Echo proposes when a new decision **supersedes** an older one and when two records **contradict** each other. A person confirms each proposal in the Review Inbox, so the history is preserved, not overwritten.
- **Cause and dependency links** between claims ("caused by", "depends on") are shown on the Memory Map.
- Limit: Echo reports causes that the documents *state*. It does not infer root causes that nobody wrote down.

### Generative AI, with a fallback when the LLM is off
- **LLM:** Gemma (`gemma-4-31b-it`) through Google AI Studio's OpenAI-compatible endpoint. Any OpenAI-compatible endpoint can be configured. It is used for knowledge extraction, answer writing, autopsies and discovery explanations.
- **Embeddings:** `gemini-embedding-001` (768 dimensions).
- **Translation:** Sarvam, for the 22 Indian languages.
- **Responsible use:**
  - Uploaded text is wrapped as data, never followed as instructions.
  - Every model reply is validated: JSON shape, citation numbers, and evidence ids that must exist.
  - A field the source does not state is stored as `unknown`.
  - A spend cap (default 5 USD) stops calls, and every call is logged with its tokens, cost and latency.
- **Fallback:** every AI feature has a built-in heuristic path. If no key is set, the model fails, its reply is invalid, or the cap is reached, Echo falls back to:
  - rule-based extraction;
  - extractive answers that quote the source;
  - local hashing embeddings.

  The fallback is not a second LLM. The app keeps working with no AI at all, and all the evaluation numbers below were measured in that mode.

### MLflow experiment tracking
- Every pipeline run, answer, discovery and evaluation is recorded as a run with parameters and metrics.
- An **Experiments** page shows charts over time and compares runs.
- Runs can be mirrored to any **MLflow** tracking server (`MLFLOW_TRACKING_URI`).

## 3. Architecture and cloud

- **Backend:** FastAPI (Python) with SQLAlchemy. **Frontend:** React and Vite with Tailwind.
- **Cloud:** everything is deployed on **Vercel**. The web app is served from the CDN and the API runs as a Python serverless function (`api/index.py`). Postgres is reached through a connection pooler, and SQLite is used for local runs and tests.
- **Reliability:**
  - Large uploads are split into requests that each fit the function's time limit and resume from saved progress.
  - Search and map caches are rebuilt automatically when data or visibility changes.
  - Failures are reported by their cause.
- **Cost:**
  - Serverless, so there is no idle server cost.
  - The LLM is optional and capped, and responses are cached so a repeated question costs nothing.

Diagrams and data flow: [ARCHITECTURE.md](ARCHITECTURE.md). Deployment: [../DEPLOYMENT.md](../DEPLOYMENT.md).

## 4. Evaluation (measured, reported as they are)

All numbers were measured with the **LLM off** (extractive answers and local hashing embeddings).

**SAMPLE question set:** 24 questions, each asked as a specific role. 12 were used for tuning and 12 were held out.

| Metric | Result |
|---|---|
| Answer-or-decline decision correct | 96% (tune 100%, held-out 92%) |
| Correct source retrieved (recall@5, hybrid) | 100% (vector-only baseline: 95%) |
| Key fact in the answer | 100%. The vector-only baseline scores 95%, and this score was partly tuned on these questions |
| Citation precision | 69% |
| **Permission leak test** | **0 leaks** in 774 retrieval checks and 333 graph and Memory Map checks, across 10 users |

**Multi-hop benchmark** (HippoRAG 2 sets, 1,000 questions each, passage recall@5):

| | MuSiQue | 2WikiMultiHopQA | HotpotQA |
|---|---|---|---|
| Echo hybrid (default) | 30.5 | 56.0 | 62.6 |
| BM25 baseline | 45.0 | 66.1 | 74.0 |

**Known miss:** without an LLM and neural embeddings, plain BM25 beats Echo's default mode on all three sets. Echo's graph is built by rule-based extraction in this mode. HippoRAG 2's published gains need an LLM extractor and neural embeddings, and that setup has not been measured here.

Full report: [EVALUATION_REPORT.md](EVALUATION_REPORT.md).

## 5. How Echo meets the brief

| Requirement | Where in Echo |
|---|---|
| 3.1 Knowledge ingestion: many sources, extraction, knowledge units | Library upload in 8 file formats plus pasted text; decisions, facts, lessons and actions as units; Task Queue |
| 3.2 Intelligent retrieval: natural language, multiple sources, references, follow-ups | Ask Echo with hybrid RAG, HippoRAG-style graph, numbered citations and follow-ups |
| 3.3 Organisational memory: decisions and events, connections, history, updates | Decision Timeline, supersede and contradict links, Memory Map, Wiki |
| 3.4 Generative AI: extraction, answers, no fabrication, attribution | Gemma for extraction and answers; validated replies; `unknown` for missing facts; citations |
| 3.5 User experience | Sidebar app with an Ask bar on every page, Memory Map, 22-language interface |
| 4. Knowledge graphs, memory evolution, conflict detection, decision intelligence | Knowledge graph and Wiki, supersede and contradict proposals with a Review Inbox, decision autopsy |
| 4. Personalised retrieval, knowledge analytics | SQL-scoped roles; Dashboard, Experiments and Memory Map counts |
| 4.1 Forgotten Knowledge Discovery | Forgotten Knowledge page, Draft Radar, Knowledge Cemetery ("what changed since") |
| 5.1 Generative AI evaluation and responsible handling | `make eval`, the leak test, MLflow runs, data-not-instructions wrapping, spend cap |
| 5.2 Cloud deployment and cost | Vercel serverless + Postgres; capped, cached LLM use |
| 6. Deliverables | Working prototype; Vercel deployment; ARCHITECTURE.md; the AI section above; SAMPLE dataset with `make eval`; source and setup in README.md |
| 7. Disclosure of third-party tools | FastAPI, SQLAlchemy, React, Vite, Tailwind, pypdf, python-docx, python-pptx, NumPy, Gemma and Gemini embeddings (Google AI Studio), Sarvam, MLflow (optional), Vercel. HippoRAG 2 and WeKnora were used for ideas only, with no copied code |

## 6. Run the demo

```bash
make dev-api      # API on :8000 with SAMPLE data
make dev-web      # web app on :5173
make test         # backend tests
make eval         # evaluation and leak test (writes docs/EVALUATION_REPORT.md)
```

Demo accounts (password `echo2026`): `admin`, `manager`, `mentor`, `founder` (AgroSense) and `paykirana` (PayKirana).
