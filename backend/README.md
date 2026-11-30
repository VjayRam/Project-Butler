# Butler backend

FastAPI service for Butler: NGO onboarding, discovery pipeline (Grants.gov / SAM.gov ingestion,
AI research agent, matching), Supabase JWT auth, and encrypted Google connection storage.

- Setup, environment variables and migrations: [../docs/SETUP.md](../docs/SETUP.md)
- Conventions and the privacy invariant: [../CLAUDE.md](../CLAUDE.md)
- What's built / planned: [../docs/STATUS.md](../docs/STATUS.md)

```bash
uv sync
uv run uvicorn app.main:app --reload --port 8001   # API
uv run pytest -v                                    # tests
uv run python trigger_jobs.py                       # run scheduled jobs once
```

Layout: `app/api` (routers) · `app/services` (pipeline logic) · `app/providers` (LLM + search
abstractions) · `app/models` / `app/schemas` · `db/migrations` (hand-applied SQL) · `tests`.
