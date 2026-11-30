# Butler — Project Status & Roadmap

_Snapshot as of 2026-11-29. Update this file whenever a plan starts or finishes._

Butler helps NGOs find qualifying grants/sponsors, then (planned) compile and submit
applications and monitor for replies. The platform is split into four phases. Each phase has a
**design spec** (`docs/superpowers/specs/`) and, once work starts, an **implementation plan**
(`docs/superpowers/plans/`).

For the purpose, principles and long-term possibilities behind these phases, see
[VISION.md](VISION.md).

## Where we are

**Phase 1 and the auth/Google foundation are built and working. Phase 2 is designed, and its first
stage (Gathering) has a written implementation plan that has not been started. Nothing for Phases
3–4 exists beyond specs.** The next piece of work is executing the Gathering plan.

| Phase | Spec | Plan | Code |
|---|---|---|---|
| 1 — Discovery & matching | [discovery-engine-design](superpowers/specs/2026-08-10-discovery-engine-design.md) | [discovery-engine](superpowers/plans/2026-08-10-discovery-engine.md) | **Built** |
| Foundation — Auth & Google connection | (in Phase 2 spec, "Google Integration") | [auth-and-google-connection](superpowers/plans/2026-08-27-auth-and-google-connection.md) | **Built** |
| 2a — Apply trigger + Gathering | [application-compilation-design](superpowers/specs/2026-08-24-application-compilation-design.md) | [fund-application-gathering](superpowers/plans/2026-08-30-fund-application-gathering.md) (14 tasks) | **Not started** |
| 2b — Compiling (drafting, DOCX, placeholder substitution, batch review gate) | same spec | **Not written** | Not started |
| 2c — Applying (review UI, email/portal submission, tracker) | same spec | **Not written** | Not started |
| 3 — Response monitoring | [response-monitoring-design](superpowers/specs/2026-08-24-response-monitoring-design.md) | Not written | Not started |
| 4 — Enhancements (five independent features) | see below | Not written | Not started |

Phase 4 specs: [drive-semantic-search](superpowers/specs/2026-08-24-drive-semantic-search-design.md),
[zip-upload](superpowers/specs/2026-08-24-zip-upload-design.md),
[email-notifications](superpowers/specs/2026-08-24-email-notifications-design.md),
[ngo-preference-memory](superpowers/specs/2026-08-24-ngo-preference-memory-design.md),
[portal-automation](superpowers/specs/2026-08-24-portal-automation-design.md).
They depend on Phase 2 internals that don't exist yet, so they're written against the design,
not code — expect to revise them after Phase 2 is built.

**Recommended order:** execute the Gathering plan → write + execute a Compiling plan → write +
execute an Applying plan → Phase 3 → Phase 4 items (semantic search + ZIP upload share an
embedding pipeline; do them together).

## What exists today (verified in code)

### Backend (`backend/`, FastAPI + SQLAlchemy async + Supabase Postgres/pgvector)

- **Auth:** Supabase JWT verification (legacy HS256 secret *or* JWKS) in `app/auth.py`.
- **API:**
  - `POST /ngos` — onboarding (requires auth)
  - `GET/PATCH /ngos/me/profile` — read / edit profile
  - `GET /ngos/me/matches`, `PATCH /matches/{id}` — ranked matches, mark reviewed/dismissed
  - `POST/GET /ngos/me/google-connection` — store / check encrypted Google tokens
  - `GET /health`
- **Discovery pipeline** (`app/services/`): clustering, Grants.gov and SAM.gov ingestion, AI research
  agent (Tavily/Brave search + LLM extraction), dedup (URL normalisation, content hash, query
  cooldown), pgvector matching + LLM scoring.
- **Scheduler** (`app/scheduler.py`, APScheduler, in-process): 02:00 feed sync, 03:00 cluster
  research, 04:00 matching. `trigger_jobs.py` runs them once on demand.
- **Providers** (`app/providers/`): LLM — OpenRouter, Groq, NIM; search — Tavily, Brave. Both
  switched by env var, with quota tracking.
- **Crypto** (`app/crypto.py`): Fernet field encryption for identity data and tokens; keyed
  HMAC for the EIN hash.
- **Migrations:** `backend/db/migrations/0001`–`0005` (hand-applied; see [SETUP.md](SETUP.md)).

### Frontend (`frontend/`, Vite + React 18 + react-router 6 + Supabase JS)

Routes: `/` landing, `/login`, `/signup` (email/password + Google), `/onboarding`, `/dashboard`
(ranked matches, filters, source badges), `/settings` (profile editing with review-before-save,
Google connection status / Connect Google). Guarded by `RequireAuth`.

Design system: dark warm theme with orange accent, defined as CSS variables in
`frontend/src/index.css` and documented in [`DESIGN.md`](../DESIGN.md).

### Tests

- Backend: 93 passed, 2 skipped (`pytest`, ~3 s). Skipped tests need `TEST_DATABASE_URL`.
- Frontend: 3 passed (`vitest`) — only `api.ts` and `useSession` are covered; pages/components are
  untested.
- Last verified: 2026-11-29.

## Known gaps and risks

Things a new developer should know before building on this:

1. **No Google token refresh.** Access tokens expire in ~1 hour; only the encrypted tokens are
   stored and the backend has no Google OAuth client ID/secret setting. Phase 2 Gathering will
   therefore route Drive failures to "missing info" instead of crashing (documented as an
   accepted limitation in the Gathering plan), but Drive search will silently stop working for
   most users after an hour. Needs `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` settings and a
   refresh step before Phase 2 is usable. **Highest-priority gap.**
2. **No migration runner / applied-migration tracking.** Migrations are hand-applied SQL. A
   runner (Alembic or a simple script with a `schema_migrations` table) would be worthwhile
   before more tables arrive in Phase 2.
3. **Google restricted scopes** (`drive.readonly`, `gmail.modify`) need OAuth app verification
   before production use by non-test users. See [SETUP.md §5](SETUP.md#5-google-oauth-optional).
4. **Scheduler runs inside the web process.** Running more than one backend instance would run
   every job once per instance. Fine for local/single-instance; revisit at deployment.
5. **Jobs use server-local time** (02:00/03:00/04:00) and are not exposed through any API.
6. **`ENCRYPTION_KEY` is load-bearing and unrotatable** — there is no rotation or re-encryption
   tooling. Back it up with the database.
7. **Test hygiene:** the backend suite emits 14 `RuntimeWarning: coroutine ... was never
   awaited` warnings from mocked `session.add` (an `AsyncMock` used where a sync call is
   expected). Harmless today but should be cleaned up so real warnings stay visible. Frontend
   test coverage is thin.
8. **No CI** (no GitHub Actions or equivalent) and **no deployment** — everything runs locally
   against a hosted Supabase project. Cloud deployment of the app itself is explicitly deferred
   in the Phase 1 spec.
9. **Plan/spec drift:** the Phase 2 spec is more detailed than the code that exists. The Gathering
   plan re-adds `ngo_identity.ein_enc` (migration `0006`) even though `0003` renamed it to
   `ein_hash`; this is intentional (reversible EIN only for placeholder substitution) — see the
   spec's "EIN becomes reversible" section.
10. **Port mismatch trap:** docs use backend port `8001`; the frontend's code fallback is `8000`.
    Always set `VITE_API_URL`.

## Decisions already made (don't relitigate without reading the specs)

- Multi-tenant, one NGO profile per Supabase auth user.
- Identity data and LLM-facing data are split into separate tables; LLMs never see identity data
  (see [CLAUDE.md](../CLAUDE.md#the-privacy-invariant-do-not-break-this)).
- Free-tier LLM/search providers first, behind swappable abstractions; paid providers later.
- Vite + React SPA, not Next.js.
- Phase 2 is event-driven (user clicks), not scheduled; applications in a batch progress
  independently, and failures move one application to `needs_attention` without stalling others.
- Portal submission is manual in Phase 2; automation is a Phase 4 enhancement, always with a human
  confirming the final submit.
- Gmail scope is `gmail.modify` (not `send`) so the app can create drafts before the user sends.

## Housekeeping notes

- `.claude/`, `.superpowers/`, `.agents/` and `skills-lock.json` are AI-agent tooling state
  (Claude Code, the Superpowers plugin, an installed UI-component skill). They are not part of
  the application and can be ignored.
