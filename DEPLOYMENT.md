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
2. Open Project → **Connect** → *Transaction pooler* and copy the URI (port **6543**):
   `postgresql://postgres.<project-ref>:<db-password>@aws-0-us-east-1.pooler.supabase.com:6543/postgres`
3. Add `?sslmode=require` to the end.

Use the Transaction pooler, not the Session pooler (port 5432). On Vercel every function instance has its own
connections, and idle instances keep them. The Session pooler admits only a few clients in total. Once they
are used up, every request fails with "the database refused new connections". Echo works with the Transaction
pooler as it is: it does not use server-side prepared statements. Each instance also keeps at most 5
connections (`DB_POOL_SIZE` 2 + `DB_MAX_OVERFLOW` 3), and gives up on a connection after
`DB_CONNECT_TIMEOUT` (10 s).

Large uploads: on Vercel a request spends at most `INGEST_BUDGET_S` (30 s by default there) reading and
embedding a document, saves its progress, and the web app asks the next request to continue, so a big file never
reaches the 60-second limit. A tested 1,008-chunk SAMPLE PDF finished in 3 requests with a 3-second budget.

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
   | `GEMMA_API_KEY`, `EMBEDDING_API_KEY`, `TRANSLATOR_API_KEY` | model keys (the translator key enables English translation of documents in the 22 Indian languages, see docs/I18N.md) | optional |
   | `MLFLOW_TRACKING_URI` + `MLFLOW_TRACKING_TOKEN` (or `_USERNAME` / `_PASSWORD`) | mirror runs to DagsHub, Databricks or an MLflow server; **Admin → Experiments → Test connection** checks it | optional |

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
| `Echo could not reach its database: the database refused new connections …` | The pooler's connection limit is used up. Switch `DATABASE_URL` to the Transaction pooler (port 6543) and redeploy; redeploying also closes the connections the old instances held. |
| `Echo could not reach its database: … user name or password …` | Copy the password again from Supabase → Database settings, or reset it there. |
| `Echo could not reach its database: … host name … cannot be found` / `… refused the connection` | The host or port in `DATABASE_URL` is wrong. |
| `Echo could not reach its database: … did not answer in time` | The Supabase project may be paused (free projects pause after a week without use): restore it in Supabase. |
| `Echo could not start (OperationalError) …` | Another connection error. The full error is in Vercel → Deployments → Functions → Logs. |
| `Echo could not start: … in the environment variable(s) X` | The value of X has the wrong format, for example `AUTO_SEED_DEMO=maybe`. |

Messages name settings only, never their values.

**A quick throw-away demo without Postgres:** set `ALLOW_EPHEMERAL_DB=true`. Echo then uses SQLite in `/tmp`. Each function instance has its own copy, which resets on every cold start, so sign-ins and uploads come and go. The sign-in page warns about this. Do not use it for anything real.

## 5. Speed: put the function next to the database

Every page makes several database queries, and each one waits for the network round trip between the Vercel function and Postgres. That distance decides how fast Echo feels. **Admin → Engines → Database** shows the measured round trip and the Vercel region.

| Round trip | What it usually means |
|---|---|
| under 5 ms | same region: fast |
| 70–90 ms | US East vs. US West, or Europe vs. US East |
| 180–250 ms | India vs. US East (e.g. Supabase in Mumbai, Vercel in Washington `iad1`) |

**Fix a large round trip** in one of two ways:
- **Move the function.** In `vercel.json`, add `"regions": ["bom1"]` (Mumbai) or the region nearest your database, then redeploy. Vercel's Hobby plan allows one region. The region codes are listed in Vercel's documentation.
- **Move the database.** Create the Supabase project in `us-east-1`, next to the default `iad1`.

Measured in this repository, with a proxy adding the latency to every packet (SAMPLE data, no model keys):

| Request | Queries | Before, 80 ms | After, 80 ms | Before, 200 ms | After, 200 ms |
|---|---|---|---|---|---|
| Cold start (first request of a new function) | 53 → 2 | 6.0 s | 1.2 s | 14.2 s | 2.8 s |
| Ask Echo | 44 → 29 | 14.6 s | 2.5 s | 35.7 s | 6.0 s |
| Dashboard | 9 | 3.0 s | 0.8 s | 7.3 s | 1.8 s |
| Review inbox | 9 | 3.0 s | 0.8 s | 7.3 s | 1.8 s |

Changes behind these numbers:
- **Autocommit reads.** A query used to cost 4 round trips: a connection check, `BEGIN`, the query and `COMMIT`. It now costs 1. A connection that went stale while the function was paused is retried once on a fresh one.
- **Cold-start schema check.** One `information_schema` query replaces about 50 per-table checks.
- **Settings.** Cached for 15 seconds per function instance. A change made on the settings page applies at once in that instance, and within 15 seconds in the others.
- **Retrieval.** The "has the data changed?" check is one query instead of five.

With the database in the same region, the same pages take tens of milliseconds.

## 6. After deploying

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
- The full test suite (150 tests) passes on SQLite and on PostgreSQL 16. The regression check is unchanged. The evaluation still reports 0 leaks (774 + 204 checks).
- The browser test `scripts/e2e_crawl.mjs` (94 checks) opens every tab as a founder, a mentor, a manager and an admin, and checks kept tab state and scroll, the hideable sidebar, the language cookie, the cached sign-in on reload, sync between browser tabs, chat fork and rewind, the wiki, FAQ, task queue, an upload with a named language and the Experiments page.
- An existing database from an earlier Echo version gains the three new tables (`wiki_notes`, `faqs`, `conversation_forks`) on start; no existing table is changed.

**Not verified:**
- A real Vercel deployment from this container (no Vercel credentials were used), and real Supabase or Neon latency.
- Live Gemma, Gemini-embedding, Sarvam and Google Translate calls, and a live MLflow mirror. These code paths are covered by stubbed tests only.
- The interface translations by native speakers (see docs/I18N.md).
