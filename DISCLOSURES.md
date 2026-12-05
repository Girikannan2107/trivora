# Disclosures

## AI assistance
Echo's code, sample data and documentation were written with an AI coding assistant (Claude Code), directed and reviewed by the project owner. Every claim in the docs about behaviour was checked by running the tests, the evaluation or the app; where something was not run (live model APIs, a real Databricks workspace), the docs say so.

## Third-party ideas
* **HippoRAG** (MIT): Echo's graph retriever follows its idea of a phrase graph walked with Personalized PageRank. It is re-implemented in `backend/app/retrieval.py`; no code was copied.
* **WeKnora** (Tencent, MIT): Echo's knowledge-base operations follow its feature set: hybrid search, chunk viewing and editing, pipeline stages and role-based access. They are re-implemented; no code was copied.
* Open-source libraries are listed in `backend/requirements.txt` and `frontend/package.json` under their own licences.

## Data
All startups, people, documents, emails and transcripts in `data/sample/` are invented **SAMPLE DATA**. Any resemblance to real organisations is unintended. No real personal or confidential data is included.

## Model providers
When keys are configured, passages the asking user may read are sent to the configured providers: Google (Gemma, Gemini embeddings) and Sarvam (translation). With no keys, nothing leaves the deployment.
