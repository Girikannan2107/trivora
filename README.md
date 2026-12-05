# TRIVORA — Incubation Hub knowledge & institutional memory

TRIVORA turns what an incubator's cohorts write down (mentor reviews, board notes, field notes,
policy updates, in English or Indian languages) into a governed knowledge base that founders can
learn from. It catches a rejected idea before it is tried again, and flags when the blocker that
killed an idea has been lifted.

It works like a Zoho Learn-style knowledge base (Spaces → Articles → Courses with knowledge
checks), runs inside a sentra-style operations console, retrieves with HippoRAG, and tracks every
pipeline and retrieval run like MLflow.

## Workspaces

One sign-in. The account's role decides the workspace.

| Role | Workspace | Tabs |
|---|---|---|
| Program Analyst | Knowledge workspace | Home · Ingest · Dashboard · Review · Learn · Déjà Vu Radar · Ask · Memory Graph · Profile |
| Founder / Learner | Knowledge workspace | Home · Learn · Déjà Vu Radar · Ask · Memory Graph · Profile |
| Administrator | Administration (orange bar) | Engines · Flow Track · Settings · SysLog · Audit Log · Users · Data · Profile |

Demo logins (password `trivora2026`): `mentor` (analyst), `founder` (learner), `admin` (administrator).
Administrators record no review decisions, and the admin and workspace sign-in tabs are separate.

## How it works

```
Upload → Parse/OCR → Translate → Extract → Ruleset R1–R6 → Embed → Index (HippoRAG) → Evolve → Review
```

* **Each document is one tracked run** (experiment `ingestion`), with params, metrics and step timings.
  Déjà vu checks and answers are `retrieval` runs; evaluations and re-indexing are `evaluation` and `maintenance` runs.
  Admin → Flow Track shows them. Set `MLFLOW_TRACKING_URI` to mirror every run to an MLflow server too.
* **HippoRAG retrieval**: phrase nodes plus passage nodes, with mention, co-mention, synonym and
  confirmed evolution edges. Personalized PageRank is seeded from the phrases the query links to.
  With no phrase linked, it falls back to dense retrieval.
* **Mental model**: the engine proposes `SUPERSEDES`, `INVALIDATES_CONSTRAINT` and `SOLVES` edges between memories.
  Nothing changes until a program analyst confirms the proposal in Review. Every decision can be undone and stays on the trail.
* **Governance**: a hash-chained, append-only audit log (verify it from Admin → Audit Log), tunable thresholds
  (Admin → Settings), account lockout after 5 failed sign-ins, and PBKDF2 password hashes.

## Run locally

```bash
cd backend && python -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173, proxies /api to :8000
```

Tests: `cd backend && pytest -q`. For OCR of scanned PDFs and images, install
`requirements-ocr.txt` (Python ≤ 3.12) or use the Dockerfile.

## Deploy on Vercel (frontend + API in one project)

1. In Vercel, choose **Add New → Project**, import this GitHub repository, and keep the **root directory** at the repo root.
   `vercel.json` builds `frontend/` into static files and serves `backend/` as a Python function at `/api/*`.
2. Set the environment variables in the project settings (see `.env.example`):
   * `JWT_SECRET`: required, 32+ random characters.
   * `DATABASE_URL`: a Postgres URL (Neon, Supabase or Vercel Postgres) so data survives restarts.
     Without it the deployment runs on a temporary SQLite file that is re-seeded with the demo data on every cold start.
   * Optional: `GEMMA_*` (LLM extraction and answers), `EMBEDDING_*` (semantic vectors), `TRANSLATOR_*`, `MLFLOW_*`.
3. Deploy. Open the URL and sign in with a demo login, then check Admin → Engines.

OCR is not available on Vercel (the ONNX runtime is too large for a function). Text PDFs, PPTX
and pasted text all work. Scanned files return a clear "needs OCR" error.

The CLI works too: `npm i -g vercel && vercel --prod` from the repo root.

## Layout

```
api/index.py          Vercel entry → backend/app/main.py
backend/app/          FastAPI: auth, pipeline, hipporag, tracking, review, learn, governance
backend/tests/        API tests
frontend/src/         React + Vite + Tailwind console (pages/, pages/admin/)
vercel.json           build + routing for Vercel
```
