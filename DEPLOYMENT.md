# Deploying Echo

**Target layout:**
- The API runs as a **Databricks App**.
- Data lives in **Postgres** (Supabase or Databricks Lakebase).
- The web app is on **Vercel**, whose `/api/*` function proxies to the Databricks App.

```
browser ──► Vercel: web app + /api proxy ──(service-principal token + X-Echo-Session)──► Databricks App ──► Postgres
```

> **Secrets never go in the repository.**
> - Databricks: a secret scope.
> - Vercel: Project → Settings → Environment Variables.
> - Local runs: a `.env` file (git-ignored, see `.env.example`).
>
> If a key was ever pasted into a chat, an issue or a commit, **rotate it** at the provider first.

---

## 1. Database (Postgres)

Choose one.

**Supabase (simplest).**
1. Open Project → **Connect** → *Session pooler* and copy the URI. It looks like this:
   `postgresql://postgres.<project-ref>:<db-password>@aws-0-<region>.pooler.supabase.com:5432/postgres`
2. Add `?sslmode=require`.

Notes:
- The Supabase *project URL* and the *anon* / *service-role* keys are **not** needed. Echo talks to Postgres directly.
- Echo creates its tables on first start.
- With `AUTO_SEED_DEMO=true`, Echo also loads the SAMPLE dataset into an empty database.

**Databricks Lakebase.**
1. Create a database instance.
2. Use a Postgres role with a **password** (native login).
3. Use the connection string from the instance's *Connection details*.

Lakebase OAuth tokens expire after an hour, so they are not suitable as a static `DATABASE_URL`.

## 2. The Databricks App (the API)

Prerequisite: the Databricks CLI v0.229 or later, signed in with `databricks auth login --host https://<workspace>`.

### 2a. Secrets

```bash
databricks secrets create-scope echo
```

```bash
databricks secrets put-secret echo session-secret      # 32+ random characters
```

```bash
databricks secrets put-secret echo database-url        # the Postgres URI from step 1
```

Optional:

```bash
databricks secrets put-secret echo gemma-key
```

```bash
databricks secrets put-secret echo embedding-key
```

```bash
databricks secrets put-secret echo translator-key
```

### 2b. Create, build and deploy

```bash
databricks apps create echo
```

```bash
make databricks-deploy
```

`make databricks-deploy` runs `scripts/build_databricks_app.sh deploy echo`, which does three things:
1. Assembles `build/echo-databricks/`. It contains `backend/app`, the SAMPLE data, the evaluation sets, the built web app, `requirements.txt` and `app.yaml` (from `deploy/databricks/app.yaml`).
2. Syncs that folder to `/Workspace/Users/<you>/apps/echo`.
3. Runs `databricks apps deploy` and prints the app URL.

### 2c. Connect the secrets

1. In **Compute → Apps → echo → Edit → App resources**, add one *Secret* resource per key, with exactly these resource keys:

   | Resource key (used by `app.yaml`) | Secret |
   |---|---|
   | `echo-session-secret` | `echo / session-secret` |
   | `echo-database-url` | `echo / database-url` |
   | `echo-gemma-key` | `echo / gemma-key` (optional) |
   | `echo-embedding-key` | `echo / embedding-key` (optional) |
   | `echo-translator-key` | `echo / translator-key` (optional) |

2. Only the first two are required. The optional engines are **commented out** in `deploy/databricks/app.yaml`; after adding one of their resources, uncomment its lines. (A `valueFrom` naming a resource the app does not have makes the deployment fail.)
3. Redeploy (`make databricks-deploy`).

### 2d. Check the app

1. Open the app URL. Databricks asks you to sign in to the workspace.
2. The built web app is bundled too (`ECHO_BUNDLE_UI=true`, the default), so you can sign in to Echo straight away with a demo account.
3. In **Admin → Engines**, check that the database says *connected* and *persistent*, and that MLflow says *databricks*.

Start-up:
- On start, Echo creates its tables and loads the SAMPLE data **in the background**. `GET /api/health` answers at once and shows `"ready": false` until loading is done.
- Until then, API calls wait up to 20 seconds, then return *503 "still loading"*. Without model keys loading takes a few seconds; with Gemma configured it makes a model call per chunk and can take several minutes.
- If `DATABASE_URL` is wrong, API calls return *503 "could not start"*, and the full error is in the app's **Logs** tab.
- In production Echo refuses to start without a `SESSION_SECRET` of at least 32 characters, so sessions can't be forged.

What runs where:
- **Port.** The app listens on `DATABRICKS_APP_PORT` (`backend/run_app.py`).
- **MLflow.** Runs are mirrored to the workspace's managed MLflow under `/Shared/echo-*`, using the app's own service principal (`DATABRICKS_CLIENT_ID` and `DATABRICKS_CLIENT_SECRET`, which Databricks injects). Mirroring happens in a background worker, so a slow MLflow never delays a user; after a failure it pauses for 5 minutes. Each run's mirror status is shown in **Admin → Flow Track**.
- **Postgres poolers.** Server-side prepared statements are turned off, so Supabase's pooled ports (session 5432 or transaction 6543) both work.

## 3. A service principal for Vercel

Vercel calls the app server-to-server, so it needs its own identity.

1. In **Settings → Identity and access → Service principals**, add one, for example `echo-vercel`.
2. Generate an **OAuth secret**. Copy the *client ID* and the *secret*.
3. In **Compute → Apps → echo → Permissions**, give `echo-vercel` **CAN USE**.

## 4. The web app on Vercel

1. **Add New → Project**, then import this repository. Leave the root directory as the repository root: `vercel.json` sets the build.
2. Add these environment variables (Production):

   | Name | Value |
   |---|---|
   | `ECHO_BACKEND_URL` | the app URL, e.g. `https://echo-1234567890123456.aws.databricksapps.com` |
   | `DATABRICKS_HOST` | `https://<workspace>.cloud.databricks.com` (or `.azuredatabricks.net`) |
   | `DATABRICKS_CLIENT_ID` | the service principal's client ID |
   | `DATABRICKS_CLIENT_SECRET` | the service principal's OAuth secret |

3. Deploy, open the Vercel URL, and sign in.

How the proxy works (`api/index.py`):
- **Databricks token.** It exchanges the client ID and secret at `https://<workspace>/oidc/v1/token` for a short-lived token, caches it, and sends it as `Authorization: Bearer …`.
- **User session.** It copies the user's `echo_session` cookie, which is HttpOnly and set on the Vercel domain by the proxy itself, into the `X-Echo-Session` header.

### All-in-one on Vercel (demo only)

If `ECHO_BACKEND_URL` is **not** set, the Vercel function runs the whole API itself.
- Set `SESSION_SECRET` and `DATABASE_URL` (Postgres) in Vercel.
- Without `DATABASE_URL`, data lives in `/tmp` and resets on every cold start. The sign-in page warns about this.

## 5. After deploying

1. **Change the demo password.** In **Admin → Users & Access**, add real accounts. For a real cohort, set `SHOW_DEMO_LOGINS=false` and `AUTO_SEED_DEMO=false` *before* the first start against an empty database.
2. **Remove the sample data.** It is labelled SAMPLE throughout. To start empty, use a fresh database with `AUTO_SEED_DEMO=false`.
3. **Run an evaluation** in **Admin → Evaluation**. It runs against the *current* database and its questions expect the SAMPLE documents. Run it while the SAMPLE set is loaded; once you replace the sample data, use `make eval`, which builds its own fresh SAMPLE database.
4. **After adding an embedding key**, use **Admin → Engines → Re-embed all chunks**. Vectors from different encoders are never mixed: until re-embedding finishes, Echo uses keyword + graph retrieval only.

## Verified, and not yet verified

**Verified locally:**
- The Databricks bundle (`build/echo-databricks`) starts with `DATABRICKS_APP_PORT` and the `app.yaml` settings on **Python 3.11** with the pinned `requirements.txt`, against **PostgreSQL 16**, and serves the API and the web app. A smoke test of 25 endpoints (sign-in, Ask, search, F1–F5, upload, delete, admin) passed.
- Background start-up was checked with a fake model server that answers in 1.5 s: health answers at once, API calls return 503 after 20 s while loading, then everything works.
- The full test suite (36 tests) passes on SQLite, on PostgreSQL 16 (`ECHO_TEST_DATABASE_URL=...`), and on Python 3.11.
- The Vercel proxy (`api/index.py` in proxy mode, pointed at a local API) handles sign-in, cookie, ask and sign-out end-to-end.
- The evaluation runs on a fresh SAMPLE database.

**Not verified** (no workspace credentials were available while building):
- A real Databricks workspace.
- Whether the Databricks Apps front proxy forwards the custom `X-Echo-Session` header. It is a plain custom header, and Databricks documents only that it *adds* `X-Forwarded-*` headers. If it is stripped, sign-in will succeed but the next request will return 401, and Admin → Engines will not load. Report this and the proxy can fall back to sending the session in a query parameter.
- Live Gemma, Gemini-embedding and Sarvam calls. The code paths are covered by stubbed tests only.
