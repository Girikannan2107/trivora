# Deploying Echo on Vercel

Echo runs entirely on **Vercel**, with its data in **Postgres** (Supabase or Neon).

```
browser ──► Vercel CDN: web app (frontend/dist)
        └─► Vercel Python function /api/* (api/index.py = the whole FastAPI app) ──► Postgres
```

- The web app and the API share one domain, so no CORS and no proxy are needed.
- The session is an HttpOnly, `Secure` cookie set by the API itself.
- A Vercel function's disk is temporary, and each function instance has its own. All data therefore lives in Postgres.

> **Secrets never go in the repository.** Put them in Vercel → Project → Settings → Environment Variables. For local runs use a `.env` file (git-ignored, see `.env.example`).
> If a key was ever pasted into a chat, an issue or a commit, **rotate it** at the provider first.

---

## 1. Create the database (Postgres)

Choose one.

**Supabase.**
1. Create a project in region **East US (N. Virginia), `us-east-1`**. Vercel functions run in `iad1` (Washington, D.C.), right next to it.
2. Open Project → **Connect** → *Session pooler* and copy the URI:
   `postgresql://postgres.<project-ref>:<db-password>@aws-0-us-east-1.pooler.supabase.com:5432/postgres`
3. Add `?sslmode=require` to the end.

**Neon, or Supabase through the Vercel Marketplace.**
1. Vercel → Project → **Storage** → connect a database.
2. Vercel sets `POSTGRES_URL` for you. Echo reads it when `DATABASE_URL` is empty, and drops the options Postgres itself rejects (`supa=`, `pgbouncer=` …).

Notes:
- The Supabase *project URL* and the *anon* / *service-role* keys are **not** needed. Echo talks to Postgres directly.
- Use a **new, empty** database. Echo creates its tables on first start. It refuses to touch a database that already holds other tables with the same names, for example from the older TRIVORA version.
- Why the region matters: loading the SAMPLE data makes about 2,000 small database calls. That takes about 8 s when the database is next to `iad1`, and about 3 minutes from another continent. Both work (see *First start* below), but every page is faster in the same region.

## 2. Create the Vercel project

1. **Add New → Project**, then import the repository. Leave the **root directory** as the repository root and the **framework preset** as *Other*. `vercel.json` sets everything:
   - `installCommand` / `buildCommand` build `frontend/` into `frontend/dist`, which the CDN serves.
   - `/api/*` is rewritten to the Python function `api/index.py`, with a 60-second limit.
   - Any other path falls back to `index.html`, so links like `/ask` work.
2. Add these **environment variables**, ticking both **Production** and **Preview**:

   | Name | Value | Required |
   |---|---|---|
   | `DATABASE_URL` | the Postgres URI from step 1 (not needed if the integration set `POSTGRES_URL`) | yes |
   | `SESSION_SECRET` | 32+ random characters: `python -c "import secrets; print(secrets.token_urlsafe(48))"` | yes |
   | `GEMMA_API_KEY`, `EMBEDDING_API_KEY`, `TRANSLATOR_API_KEY` | model keys | optional |

   Older versions of this guide used `ECHO_BACKEND_URL` and `DATABRICKS_*`. Delete them: Echo no longer reads them.
3. **Deploy.** Then open the Vercel URL and sign in with a demo account. The password is `echo2026`.

## 3. First start

- On the first request, Echo creates its tables and loads the SAMPLE data in **slices of about 40 seconds**, so a Vercel function is never stopped mid-load.
- Until loading is finished, the API answers *503 "Echo is loading its SAMPLE data…"* with `Retry-After: 3`. The web app waits and retries by itself, so the user only sees the sign-in page appear a little later.
- Loading picks up where it stopped. A document that a stopped function left half-processed is processed again.
- When several functions cold-start at once, Postgres locks make sure only one of them creates the tables and only one loads the data. The others answer "loading" in the meantime.
- Once loading is done, a marker in the database stops it from ever running again.

## 4. What the error messages mean

| The sign-in page says | Fix |
|---|---|
| `DATABASE_URL is not set …` | Add `DATABASE_URL` (step 2) and redeploy. A Vercel function cannot keep SQLite data. |
| `SESSION_SECRET is not set …` | Add a `SESSION_SECRET` of 32+ characters and redeploy. Without it, sessions could be forged. |
| `DATABASE_URL points at a database whose tables belong to another application …` | Use a new, empty database. |
| `Echo could not start (OperationalError) …` | Postgres refused the connection: check the password, the host and `?sslmode=require`. The full error is in Vercel → Deployments → Functions → Logs. |
| `Echo could not start: … in the environment variable(s) X` | The value of X has the wrong format, for example `AUTO_SEED_DEMO=maybe`. |

Messages name settings only, never their values.

**A quick throw-away demo without Postgres:** set `ALLOW_EPHEMERAL_DB=true`. Echo then uses SQLite in `/tmp`. Each function instance has its own copy, which resets on every cold start, so sign-ins and uploads come and go. The sign-in page warns about this. Do not use it for anything real.

## 5. After deploying

1. **Change the demo password.** In **Admin → Users & Access**, add real accounts. For a real cohort, set `SHOW_DEMO_LOGINS=false` and `AUTO_SEED_DEMO=false` *before* the first start against an empty database.
2. **Remove the sample data.** It is labelled SAMPLE throughout. To start empty, use a fresh database with `AUTO_SEED_DEMO=false`.
3. **Run an evaluation** in **Admin → Evaluation**. It runs against the *current* database and its questions expect the SAMPLE documents. Run it while the SAMPLE set is loaded; once you replace the sample data, use `make eval`, which builds its own fresh SAMPLE database.
4. **After adding an embedding key**, use **Admin → Engines → Re-embed all chunks**. Vectors from different encoders are never mixed: until re-embedding finishes, Echo uses keyword + graph retrieval only.
5. **With model keys**, ingesting makes a model call per chunk. Keep uploads small, because each request must finish within Vercel's 60-second limit.

## Build log hygiene

`vercel.json` unsets `npm_config_cache_dir`, an environment variable Vercel sets that npm 11+ warns about. `frontend/package.json` approves esbuild's install script in `allowScripts`. `backend/tests/test_deploy_config.py` fails if either guard is removed, or if a new dependency with an install script is not approved.

## Verified, and not yet verified

**Verified in this repository's container:**
- `api/index.py` was loaded the way Vercel loads it, with `VERCEL=1` and `VERCEL_ENV=production`, against **PostgreSQL 16**. Three functions started at the same moment against an empty database:
  - the tables were created once;
  - the 29 SAMPLE documents were loaded once (29 rows, 29 distinct, all *Ready*);
  - the other functions answered 503 with `Retry-After: 3` until loading was done;
  - then sign-in (with a `Secure` cookie) and Ask Echo worked in all three.

  This was repeated 3 times. Before the table-creation lock was added, the same test failed with a duplicate-type error.
- Loading one document per slice resumes correctly, without duplicates, and finishes a document left half-processed (`backend/tests/test_vercel.py`).
- Without `DATABASE_URL`, or without `SESSION_SECRET`, the function answers 503 naming the missing setting.
- The full test suite (50 tests) passes on SQLite and on PostgreSQL 16. The regression check is unchanged. The evaluation still reports 0 leaks (774 + 204 checks).

**Not verified:**
- A real Vercel deployment from this container (no Vercel credentials were used), and real Supabase or Neon latency.
- Live Gemma, Gemini-embedding and Sarvam calls. These code paths are covered by stubbed tests only.
