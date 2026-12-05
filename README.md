# Project Echo (TRIVORA 2026)
**Cloud-Hosted Organizational Memory & Institutional Déjà Vu System**

Project Echo captures engineering decisions, rejected proposals, postmortem fixes, and technical constraint changes across multi-format & multilingual artifacts—automatically updating its institutional mental model as constraints evolve and surfacing proactive **"Institutional Déjà Vu Detected"** alerts before teams repeat past mistakes or miss newly unlocked opportunities.

---

## Architecture Overview

- **Backend (`/backend`)**: Python FastAPI + Uvicorn + Pydantic, containerized with `Dockerfile` for **Render** or **Google Cloud Run**.
- **Database (`backend/schema.sql`)**: **Supabase (PostgreSQL + `pgvector`)** with 3 core tables (`documents`, `memories`, `edges`) and the `match_memories` cosine similarity RPC.
- **Frontend (`/frontend`)**: React + Vite + Tailwind CSS + Lucide Icons, deployable to **Vercel**.
- **Core Pipeline (`backend/app/`)**:
  1. `ingest.py` — Parses `.pdf` (`pypdf`), `.pptx` (`python-pptx`), `.txt`/`.md`/`.csv`, and runs built-in **Local OCR** (`rapidocr-onnxruntime` + `pypdfium2`) on scanned PDFs and images (`.png`, `.jpg`).
  2. `translator.py` — Detects Indic scripts & code-switched transcripts (Tamil, Hindi, Telugu, Kannada, Malayalam, etc.), translates via **Indic Translator API** (Sarvam AI / Bhashini / Google), and preserves `original_language` + `raw_text`.
  3. `analyzer.py` + `ruleset.py` — **Gemma 4 + LightRAG** dual-level extraction (`Systems`, `Tools`, `People`, `Metrics` + `DECISION`, `REJECTED_DECISION`, `PROBLEM_SOLUTION`, `CONSTRAINT_CHANGE`) with deterministic filtering (`confidence_score >= 0.70`), mandatory citations/dates, and append-only immutability.
  4. `mental_model.py` — Self-Updating Mental Model on ingest (`> 0.72` cosine similarity → `SUPERSEDES` / `INVALIDATES_CONSTRAINT` → `REVOKED_CANDIDATE`) + Proactive **Institutional Déjà Vu Radar** (`/api/deja-vu`) using hybrid scoring (`0.6 * pgvector_similarity + 0.25 * keyword_overlap + 0.15 * graph_edge_boost`).
  5. `rag_chat.py` — Multi-turn Grounded Q&A (`/api/ask`) with 1-hop `edges` traversal, `[Doc Title, Date]` citations, and **Grounding Score (0–100%)**.

---

## Local Development

### 1. Backend
```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp ../.env.example .env
uvicorn app.main:app --reload --port 8000
```
*(Optional)* Seed demo data manually:
```bash
python seed_demo.py
```

### 2. Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## Cloud Deployment

### 1. Supabase Setup
1. Create a Supabase project.
2. Open the **SQL Editor** and run `backend/schema.sql` to create the `documents`, `memories`, and `edges` tables plus `match_memories`.
3. Copy `SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, and `DATABASE_URL` into your backend environment variables.

### 2. Backend → Render or Google Cloud Run
**Render (Docker):**
- Create a new **Web Service** pointing to `/backend` with runtime **Docker**.
- Set environment variables from `.env.example` (`SUPABASE_URL`, `SUPABASE_SERVICE_KEY`, `TRANSLATOR_API_URL`, `GEMMA_API_URL`, `EMBEDDING_API_URL`, `CORS_ORIGINS`).

**Google Cloud Run:**
```bash
cd backend
gcloud builds submit --tag gcr.io/<PROJECT_ID>/project-echo-backend
gcloud run deploy project-echo-backend \
  --image gcr.io/<PROJECT_ID>/project-echo-backend \
  --platform managed \
  --region asia-south1 \
  --allow-unauthenticated \
  --port 8000
```

### 3. Frontend → Vercel
1. Import the repository in Vercel with **Root Directory** set to `frontend`.
2. Build Command: `npm run build`, Output Directory: `dist`.
3. Set environment variable `VITE_API_BASE_URL` to your deployed Render / Cloud Run URL.
