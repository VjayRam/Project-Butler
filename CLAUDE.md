# Butler — Developer & AI-Agent Guide

Butler is a multi-tenant platform that helps NGOs find grants/sponsors, then (planned) compile
and submit applications and monitor replies. **Start with [docs/STATUS.md](docs/STATUS.md)** for
what is built vs. planned, and [docs/SETUP.md](docs/SETUP.md) to get running.

## Stack

- **Backend** (`backend/`): Python 3.11, FastAPI, async SQLAlchemy + asyncpg, APScheduler,
  `uv` for deps. Supabase Postgres + pgvector (384-dim embeddings).
- **Frontend** (`frontend/`): Vite + React 18 + TypeScript + react-router 6, Supabase JS for auth.
  Plain CSS variables in `src/index.css` (no CSS framework); design tokens in `DESIGN.md`.
- **Auth:** Supabase Auth (email/password + Google). Backend verifies Supabase JWTs
  (`app/auth.py`); every NGO route resolves the caller via `get_current_user_id` →
  `get_ngo_id_for_auth_user`. Routes are scoped to `/ngos/me/...`: never accept an `ngo_id` from
  the client.
- **LLM / search:** swappable providers behind `app/providers/{llm,search}/` (Protocol +
  factory, selected by `LLM_PROVIDER` / `SEARCH_PROVIDER`). New call sites must go through the
  factory, never call a vendor SDK/URL directly.

## Commands

```powershell
cd backend;  uv sync; uv run pytest -v                      # tests (no DB/network needed)
cd backend;  uv run uvicorn app.main:app --reload --port 8001
cd backend;  uv run python trigger_jobs.py                  # run scheduled jobs once
cd frontend; npm install; npm run dev                       # http://localhost:5173
cd frontend; npm test                                       # vitest
cd frontend; npm run build                                  # tsc + vite build (typecheck)
```

## The privacy invariant (do not break this)

NGO data is deliberately split:

- **`ngo_identity`** — encrypted at rest (`encrypt_field`): legal name, address, contact info,
  exact budget; EIN as a one-way `ein_hash`. **Never** sent to an LLM, a search API, a Drive
  search query, a log line, or returned to the frontend (Settings exposes `has_ein: bool` only).
- **`ngo_matching_profile`** — bucketed/public fields (mission, cause area, geography bucket,
  budget *range*, …). The only NGO data LLM/search calls may see, referenced by anonymous `ngo_id`.

Rules that follow:

1. Code on the LLM/search path must take `NgoMatchingProfile` (structurally has no identity
   fields), never `NgoIdentity`.
2. When generated content needs an identity fact (Phase 2+), the LLM emits a **`{{token}}`
   placeholder** (e.g. `{{legal_name}}`); a separate deterministic, non-AI step decrypts and does
   literal substitution. That is the only place decrypted identity and LLM-influenced text meet.
3. If an identity fact must indirectly inform an LLM call (e.g. scrubbing funder replies in
   Phase 3), use the hashed form (`hash_field`), never the raw value.
4. Every new LLM/search/Drive call site gets a test in the style of
   `backend/tests/test_security_no_identity_leak.py`. That file must stay green.
5. `ENCRYPTION_KEY` decrypts everything and cannot be rotated. Never log it, commit it, or change
   it for an existing database.

## Backend conventions

- Layout: `app/api/` (routers) → `app/services/` (logic) → `app/models/` (SQLAlchemy) with
  `app/schemas/` (pydantic). Keep routers thin.
- **Failure isolation:** each NGO/cluster/application is processed independently. One failure is
  logged and skipped, never aborts the run. Individual steps use bounded retry (max 2 attempts,
  see `_with_retry` in `services/research_agent.py`). Never swallow exceptions silently: log
  them, and in Phase 2 surface them via status `needs_attention` (a past bug was masked by a
  swallowed exception).
- **LLM calls** are JSON-in / JSON-out prompts parsed defensively.
- **Upserts** are atomic; opportunities dedupe on normalised `source_url`.
- **Schema changes:** add the next numbered file in `backend/db/migrations/` (hand-applied SQL,
  no runner) *and* update the SQLAlchemy model. Never edit an already-applied migration.
- **Settings** come from `app/config.py` (pydantic-settings, `.env`). Add new vars there *and* to
  `backend/.env.example` with a comment on how to obtain them.
- **Tests:** pytest-asyncio + `respx` for HTTP, `AsyncMock`/`MagicMock` for DB sessions; API tests
  override auth with `app.dependency_overrides[...get_current_user_id]` and clear it afterwards.
  `tests/conftest.py` injects dummy env vars, so tests need no real keys.
- Follow TDD where practical: failing test → minimal implementation → commit.

## Frontend conventions

- API access only through `src/lib/api.ts` (adds the Supabase bearer token, throws `ApiError`).
  Set `VITE_API_URL`; the code fallback (`:8000`) differs from the documented backend port
  (`:8001`).
- Routes are declared in `src/App.tsx`; authenticated pages are wrapped in `RequireAuth`.
- Styling: use the CSS variables in `src/index.css` rather than hard-coded colors; orange
  (`--color-primary`) is reserved for primary CTAs and the wordmark. Reuse existing components in
  `src/components/` before adding new ones.
- Google scopes live in one place: `src/lib/googleScopes.ts`.

## Where the design lives

- Specs: `docs/superpowers/specs/` — the source of truth for *what* and *why* per phase.
- Plans: `docs/superpowers/plans/` — task-by-task TDD implementation plans. Execute plans
  task by task; a plan's task list is the checklist.
- When a spec and the code disagree, check `docs/STATUS.md` ("Plan/spec drift") before assuming
  the code is wrong. Update the spec/plan/status in the same change when you deviate.

## Git & housekeeping

- Small, conventional commits (`feat:`, `fix:`, `docs:`, `test:`, `chore:`, `style:`).
- `.env` files are git-ignored; never commit secrets.
- `.claude/`, `.superpowers/`, `.agents/`, `skills-lock.json` are AI-tooling state, not app code.
