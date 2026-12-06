# Progress

## Done
- Rebranded TRIVORA to **Echo** for a college incubation hub: new logo, name, copy and roles (admin, programme manager, mentor, founder).
- Username/password sign-in with lockout, HttpOnly session cookie, password change, admin user management.
- Leak-safe visibility in SQL; independent leak test (0 leaks in 774 checks).
- Ingestion pipeline (9 stages) for pdf, docx, pptx, md, txt, eml, csv and vtt; Indic translation; chunk edit with revisions; reprocess; re-embed.
- Hybrid retrieval (BM25 + vectors + PPR graph, RRF, rerank) with a vector-only baseline.
- Ask Echo: citations, follow-ups, as-of dates, evidence check, superseded notes, conversations.
- Organisational memory: timeline, supersede and contradiction proposals, decision history, facts as of a date.
- Forgotten Knowledge Discovery with look-alike rejection and notifications.
- Knowledge Cemetery with merged records, *changed since*, revivals and lessons.
- Review inbox with keyboard shortcuts and undo; hash-chained audit log; settings; run tracking and MLflow mirroring.
- Evaluation runner (CLI + admin page) and a report.
- Deployment: everything on Vercel (CDN + one Python function) with Postgres; resumable SAMPLE loading with database locks; Docker and docker-compose; `.env.example`.
- README with screenshots and an architecture diagram; architecture, decisions, evaluation, deployment and disclosure docs.

- F1–F5 on a shared knowledge layer: Draft Radar, guardrail, decision autopsy, bus factor, action extractor with missed-action check, project replay. Acceptance tests T1–T7 pass; the regression snapshot of every existing output is unchanged. See docs/FEATURES_F1_F5.md.

## Not yet verified
- A deployment to the real Vercel project with Supabase or Neon (needs the owner's credentials). The Vercel function was simulated locally against PostgreSQL 16; see DEPLOYMENT.md.
- Live Gemma, Gemini-embedding and Sarvam calls.

## Next
- Background ingestion queue for large files.
- pgvector when the corpus grows beyond a few thousand chunks.
- Fix `h05`: when the asker can see only generic programme documents, say that evidence is insufficient.
- SSO (college Google Workspace) instead of local passwords.
