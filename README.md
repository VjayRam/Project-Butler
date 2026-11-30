# Butler — NGO Sponsor & Grant Platform

An AI-powered platform that helps NGOs and nonprofits find qualifying corporate sponsors,
government grants and other funding, and (planned) compile applications, submit them, and monitor
for replies.

**Docs map**

| If you want to… | Read |
|---|---|
| Understand what Butler is for, the principles behind it, and where it could expand | [docs/VISION.md](docs/VISION.md) |
| Know what's built vs. planned, known gaps, decisions made | [docs/STATUS.md](docs/STATUS.md) |
| Get a working local environment (Supabase, migrations, keys, Google OAuth) | [docs/SETUP.md](docs/SETUP.md) |
| Learn the conventions and the privacy rules before changing code | [CLAUDE.md](CLAUDE.md) |
| Understand *why* a phase works the way it does | [docs/superpowers/specs/](docs/superpowers/specs/) |
| See the task-by-task implementation plans | [docs/superpowers/plans/](docs/superpowers/plans/) |
| Design tokens / look and feel | [DESIGN.md](DESIGN.md) |
| See which Claude skills and agent workflows built this, and how to reuse them | [docs/SKILLS.md](docs/SKILLS.md) |

## Roadmap

| Phase | Scope | State |
|---|---|---|
| 1 | **Discovery & matching** — NGOs sign up, describe themselves, get a continuously refreshed, ranked list of grants/sponsors from Grants.gov, SAM.gov and an AI web-research agent | **Built** |
| — | **Auth & Google connection** — Supabase Auth (email/password + Google), encrypted Drive/Gmail tokens | **Built** |
| 2 | **Application compilation & submission** — Apply trigger → Gathering (requirements, Drive validation, missing-info flow) → Compiling (AI drafting, DOCX, placeholder substitution) → Applying (review, email/portal submission) | Specified; Gathering plan written, **not started** |
| 3 | **Response monitoring** — scoped Gmail watch on submitted applications, LLM-suggested next steps | Specified |
| 4 | **Enhancements** — Drive semantic search, ZIP upload, email notifications, NGO preference memory, portal automation | Specified, deferred |

Detail and per-phase links are in [docs/STATUS.md](docs/STATUS.md).

## Tech stack

- **Backend:** Python 3.11+, FastAPI, async SQLAlchemy, APScheduler, managed with [uv](https://docs.astral.sh/uv/)
- **Database & auth:** Supabase (Postgres + pgvector + Auth)
- **Frontend:** Vite + React 18 + TypeScript + react-router
- **LLM providers:** OpenRouter, Groq, NVIDIA NIM (free tier, swappable via config)
- **Search providers:** Tavily, Brave (free tier, swappable via config)
- **Data sources:** Grants.gov, SAM.gov, AI web research

## Core design principle

NGO identity data (legal name, EIN, address, contacts, exact finances) is encrypted, stored in a
separate table, and **never sent to any LLM or external API**. LLMs only see an anonymised,
bucketed matching profile. Where generated documents need identity facts, the LLM emits
`{{placeholders}}` that a deterministic non-AI step fills in. Details in
[CLAUDE.md](CLAUDE.md#the-privacy-invariant-do-not-break-this).

## Project structure

```
backend/    FastAPI app (app/api, services, providers, models), SQL migrations (db/migrations), tests
frontend/   Vite + React SPA (src/pages, components, lib)
docs/       SETUP.md, STATUS.md, design specs and implementation plans (superpowers/)
DESIGN.md   Frontend design tokens
CLAUDE.md   Conventions and privacy rules for developers and AI agents
```

## Quick start

Full instructions, including the Supabase and Google setup this depends on, are in
[docs/SETUP.md](docs/SETUP.md). Once you have a Supabase project with the migrations applied:

```bash
# Backend  (http://localhost:8001)
cd backend
uv sync
cp .env.example .env     # fill in DATABASE_URL, ENCRYPTION_KEY, SUPABASE_JWT_SECRET/SUPABASE_URL,
                         # one LLM key and one search key
uv run uvicorn app.main:app --reload --port 8001

# Frontend (http://localhost:5173) — second terminal
cd frontend
npm install
cp .env.example .env     # set VITE_API_URL=http://localhost:8001, VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY
npm run dev
```

Run the discovery jobs once instead of waiting for the 2/3/4 am scheduler:

```bash
cd backend && uv run python trigger_jobs.py
```

Tests:

```bash
cd backend && uv run pytest -v     # 93 pass, 2 skipped (need TEST_DATABASE_URL)
cd frontend && npm test            # vitest
```

The backend's `CORS_ALLOWED_ORIGINS` must include `http://localhost:5173`.
