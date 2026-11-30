# Butler — Setup Guide

Everything needed to get a working local environment from a fresh clone. Butler needs **a
Supabase project** (database + auth), **at least one LLM key and one search key**, and
optionally a **Google Cloud OAuth client** (for "Continue with Google" / Drive / Gmail).

## 1. Prerequisites

| Tool | Version | Notes |
|---|---|---|
| Python | 3.11+ (`backend/.python-version` pins 3.11) | uv installs it for you if missing |
| [uv](https://docs.astral.sh/uv/) | any recent (0.9.x used) | replaces pip/venv/requirements.txt |
| Node.js | 18+ (22 used in development) | frontend (Vite 5) |
| A Supabase project | free tier is fine | Postgres + pgvector + Auth |

## 2. Supabase project

1. Create a project at <https://supabase.com>. Note the **database password** you choose.
2. **Database connection string:** Dashboard → Connect → *Session pooler* (or Direct). Convert it
   to the async driver scheme the app expects:

   ```
   postgresql+asyncpg://postgres.<ref>:<password>@<host>:5432/postgres
   ```

   (The scheme must be `postgresql+asyncpg://`, not `postgresql://`.)
3. **Apply the migrations** (see [section 3](#3-database-migrations)). pgvector and pgcrypto are
   enabled by `0001_init.sql` itself (`CREATE EXTENSION IF NOT EXISTS vector/pgcrypto`).
4. **Auth settings** (Dashboard → Authentication):
   - *Providers → Email*: enabled (default). Decide whether to require email confirmation.
   - *URL Configuration*: set **Site URL** to `http://localhost:5173` and add these to
     **Redirect URLs**: `http://localhost:5173/dashboard`, `http://localhost:5173/onboarding`,
     `http://localhost:5173/settings`. These are the `redirectTo` targets used by the login,
     signup and settings pages.
   - *Providers → Google*: only if you want Google login (see [section 5](#5-google-oauth-optional)).
5. **Keys** (Dashboard → Settings → API):
   - Project URL → `SUPABASE_URL` (backend) and `VITE_SUPABASE_URL` (frontend)
   - `anon` public key → `VITE_SUPABASE_ANON_KEY` (frontend)
   - **JWT verification** — pick whichever your project uses:
     - *Legacy HS256 secret* (Settings → API → JWT Settings → "Legacy JWT Secret") →
       `SUPABASE_JWT_SECRET`.
     - *Newer asymmetric JWT Signing Keys* → leave the secret as any placeholder string and set
       `SUPABASE_URL`; the backend then verifies tokens against
       `<SUPABASE_URL>/auth/v1/.well-known/jwks.json`. See `backend/app/auth.py`.
     - `SUPABASE_JWT_SECRET` is a **required** setting either way (the app won't boot without
       it), so always set something.

## 3. Database migrations

There is **no migration runner** (no Alembic). Migrations are plain, ordered SQL files in
[`backend/db/migrations/`](../backend/db/migrations/) and must be applied **in numeric order,
once each**, to a fresh database:

| File | What it does |
|---|---|
| `0001_init.sql` | Extensions (`vector`, `pgcrypto`); `ngo_clusters`, `ngo_matching_profile`, `ngo_identity`, `opportunities`, `seen_urls`, `source_sync_state`, `cluster_query_state`, `matches` |
| `0002_add_ngo_website.sql` | `ngo_matching_profile.website` |
| `0003_hash_ngo_ein.sql` | Renames `ngo_identity.ein_enc` → `ein_hash` (EIN becomes a one-way HMAC) |
| `0004_add_opportunity_funder_type.sql` | `opportunities.funder_type` |
| `0005_add_auth_and_google_connection.sql` | `ngo_matching_profile.auth_user_id` (FK to `auth.users`, `NOT NULL`); `ngo_google_connection` |

Easiest way: Supabase Dashboard → **SQL Editor** → paste each file in order → Run. Or with `psql`
using the **plain** connection string (no `+asyncpg`):

```powershell
psql "postgresql://postgres.<ref>:<password>@<host>:5432/postgres" -f backend/db/migrations/0001_init.sql
# ...then 0002, 0003, 0004, 0005 in order
```

Gotchas:
- `0005` adds a `NOT NULL` column with no default. It **fails if `ngo_matching_profile` already
  has rows** (pre-auth dev data). Delete those rows first; those NGOs must re-onboard.
- `0005` references `auth.users`, which only exists on Supabase (or a Postgres with Supabase's
  `auth` schema). A vanilla Postgres will not work without a stub.
- There is no record of which migrations have been applied — track this yourself. Keep new
  migrations numbered sequentially (the next is `0006`; the Gathering plan already specifies
  `0006_add_fund_applications.sql`).

## 4. Environment variables

Copy the templates and fill them in:

```powershell
Copy-Item backend/.env.example backend/.env
Copy-Item frontend/.env.example frontend/.env
```

### Backend (`backend/.env`)

| Variable | Required | How to get it |
|---|---|---|
| `DATABASE_URL` | **Yes** | Supabase connection string, `postgresql+asyncpg://` scheme (section 2) |
| `ENCRYPTION_KEY` | **Yes** | Any random string of **32+ characters** (shorter is zero-padded, longer is truncated to 32 bytes — see `backend/app/crypto.py`). Generate: `python -c "import secrets; print(secrets.token_urlsafe(32))"`. **Never change it after storing data**: it decrypts `ngo_identity` and Google tokens and keys the EIN hash. Losing or rotating it makes existing encrypted data unreadable. |
| `SUPABASE_JWT_SECRET` | **Yes** | Legacy JWT secret, or any placeholder if you use JWT Signing Keys (section 2) |
| `SUPABASE_URL` | If using asymmetric JWT keys | `https://<ref>.supabase.co` |
| `LLM_PROVIDER` | No (default `openrouter`) | `openrouter` \| `groq` \| `nim` |
| `SEARCH_PROVIDER` | No (default `tavily`) | `tavily` \| `brave` |
| `OPENROUTER_API_KEY` / `GROQ_API_KEY` / `NIM_API_KEY` | The one matching `LLM_PROVIDER` | <https://openrouter.ai/keys>, <https://console.groq.com/keys>, <https://build.nvidia.com> (NVIDIA NIM). All have free tiers. |
| `TAVILY_API_KEY` / `BRAVE_API_KEY` | The one matching `SEARCH_PROVIDER` | <https://app.tavily.com>, <https://brave.com/search/api/> (free tiers) |
| `SAM_GOV_API_KEY` | No — SAM.gov sync silently no-ops without it | SAM.gov → Account Details → Request Public API Key |
| `CORS_ALLOWED_ORIGINS` | No (default `http://localhost:5173`) | Comma-separated browser origins allowed to call the API |

Grants.gov ingestion needs no key.

### Frontend (`frontend/.env`)

| Variable | Required | Value |
|---|---|---|
| `VITE_API_URL` | Yes in practice | `http://localhost:8001` (the README's backend port). If unset the client falls back to `http://localhost:8000`, which does **not** match the documented backend port. |
| `VITE_SUPABASE_URL` | **Yes** | Project URL |
| `VITE_SUPABASE_ANON_KEY` | **Yes** | `anon` public key |

`.env` files are git-ignored. Never commit them.

## 5. Google OAuth (optional)

Only needed for "Continue with Google" and the Drive/Gmail features of Phase 2. Email/password
works without it, and the app never blocks on a missing Google connection until Phase 2's
Gathering/email-submission steps.

1. [Google Cloud Console](https://console.cloud.google.com) → create/select a project.
2. **APIs & Services → Library**: enable **Google Drive API** and **Gmail API**.
3. **OAuth consent screen**: configure it (External). While in *Testing* status, add every
   Google account that will sign in under **Test users**.
4. **Credentials → Create credentials → OAuth client ID** → *Web application*. Add the
   **Authorized redirect URI** shown in Supabase (Dashboard → Authentication → Providers →
   Google): `https://<ref>.supabase.co/auth/v1/callback`.
5. Paste the Client ID and Client Secret into Supabase → Authentication → Providers → Google, and
   enable it.
6. Scopes requested by the app (see `frontend/src/lib/googleScopes.ts`):
   - `https://www.googleapis.com/auth/drive.readonly`
   - `https://www.googleapis.com/auth/gmail.modify`

   Both are Google "restricted" scopes. In *Testing* mode, test users can use them (users see an
   "unverified app" warning). Going to production for arbitrary users requires Google's OAuth app
   verification (and for restricted scopes, a security assessment) — plan for this before launch.

How it works today: the frontend captures `provider_token` / `provider_refresh_token` from the
Supabase session after a Google login/connect and POSTs them to `POST /ngos/me/google-connection`,
which stores them **encrypted** in `ngo_google_connection`. **There is no token-refresh flow yet**:
Google access tokens last ~1 hour. The backend has no Google client ID/secret setting, so it
cannot refresh them. See [STATUS.md](STATUS.md#known-gaps-and-risks).

## 6. Run it

```powershell
# Backend (http://localhost:8001)
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8001

# Frontend (http://localhost:5173) — in a second terminal
cd frontend
npm install
npm run dev
```

Health check: `GET http://localhost:8001/health` → `{"status":"ok"}`.

The backend starts an APScheduler with three daily cron jobs (02:00 structured feed sync, 03:00
AI cluster research, 04:00 matching), server local time. To run them once on demand instead of
waiting:

```powershell
cd backend
uv run python trigger_jobs.py
```

To see matches in the dashboard end-to-end: sign up → complete onboarding → run
`trigger_jobs.py` → open the dashboard.

## 7. Tests

```powershell
cd backend;  uv run pytest -v      # 93 pass, 2 skipped (no DB needed)
cd frontend; npm test              # 3 tests (vitest)
```

- Backend tests mock the DB, LLM and search providers; they need no network or real keys
  (`tests/conftest.py` sets dummy env vars).
- Two tests are skipped unless `TEST_DATABASE_URL` points at a **real Supabase test project** with
  migrations applied: `tests/test_db_schema.py` and `tests/test_scheduler_active_clusters.py`.
  Use a throwaway project/schema; do not point this at real data.
- `tests/test_security_no_identity_leak.py` guards the project's core privacy invariant
  (see [CLAUDE.md](../CLAUDE.md#the-privacy-invariant-do-not-break-this)). It must stay green.

## 8. Troubleshooting

| Symptom | Likely cause |
|---|---|
| Backend fails on startup with a validation error | A required setting is missing: `DATABASE_URL`, `ENCRYPTION_KEY` or `SUPABASE_JWT_SECRET` |
| Every API call returns 401 | Wrong JWT setup. If your Supabase project uses JWT Signing Keys, `SUPABASE_URL` must be set; if legacy, `SUPABASE_JWT_SECRET` must be the real secret |
| Browser shows CORS errors | Frontend origin missing from `CORS_ALLOWED_ORIGINS` |
| Frontend calls hit port 8000 | `VITE_API_URL` unset in `frontend/.env` |
| `0005` migration fails on `auth_user_id` | Existing rows in `ngo_matching_profile`; delete them first |
| No SAM.gov opportunities appear | `SAM_GOV_API_KEY` unset (sync no-ops silently) |
| Matches stay empty | Run `trigger_jobs.py`; check the LLM/search key matches `LLM_PROVIDER`/`SEARCH_PROVIDER` |
| Google sign-in works but Drive/Gmail calls fail later | Access token expired (no refresh flow yet), or user not in OAuth consent screen *Test users* |
