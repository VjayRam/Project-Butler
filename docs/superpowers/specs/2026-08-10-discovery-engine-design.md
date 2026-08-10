# Discovery/Matching Engine — Design Spec

**Phase 1 of a larger platform.** Full platform vision: help NGOs/nonprofits find qualifying
corporate/government sponsors and grants (this phase), then automate the application process
(future phase), then monitor for responses (future phase). This spec covers Phase 1 only.

## Purpose

A multi-tenant web product where NGOs sign up, describe themselves, and receive a
continuously-refreshed, ranked list of grant/sponsorship opportunities they qualify for —
sourced from both structured government data feeds and an AI-driven web research agent.

## Users

Multi-tenant: any NGO can sign up and get its own profile, matches, and dashboard.

## Tech Stack

- Backend: Python + FastAPI, managed with uv (dependency resolution, virtualenv, and script
  running — replaces pip/venv/requirements.txt)
- Database: Supabase free tier (managed Postgres + pgvector, includes built-in auth if useful
  later); connection is standard Postgres so migrating to a self-hosted or other cloud provider
  later is a connection-string change, not a data-model change
- Frontend: Vite + React (client-side SPA with react-router), not Next.js — no SSR/server
  complexity needed for a form + dashboard, faster dev startup and smaller build
- Scheduler: APScheduler (local dev), running daily/periodic jobs
- LLM provider abstraction: OpenRouter, Groq, NVIDIA NIM (free-tier to start; interface designed
  so paid providers — Anthropic, OpenAI — can be added later without touching call sites)
- Web search provider abstraction: Tavily, Brave (free-tier to start, configurable)
- Hosting: backend/frontend run locally for initial development, pointed at Supabase for the
  database; full cloud deployment of the app itself deferred

## Data Model & Privacy

NGO data is split into two tables to enforce a hard boundary between what may leave the system
(sent to an LLM or search API) and what may not:

**`ngo_identity`** (sensitive — encrypted at rest, DB-only, never sent to any external API):
- Legal org name, EIN/registration number
- Exact street address, contact email/phone
- Precise budget figures, financial details
- Any donor/beneficiary PII

**`ngo_matching_profile`** (safe — usable as plaintext by LLM/search calls):
- Anonymous internal `ngo_id` (never real name)
- Mission statement (public-facing text)
- Cause area tags (structured, multi-select)
- Geography served (state/country-level bucket, not exact address)
- Org type (e.g. 501c3 status)
- Budget range (bucketed, e.g. "$100k-$500k", not exact figure)
- Org size (staff count bucket)
- Past grants received (optional, free text)

All external LLM/search calls reference NGOs only by `ngo_id`. The matching pipeline's code path
never has access to `ngo_identity` data — that table is only read by onboarding, the dashboard,
and (in a future phase) application autofill.

**`opportunities`** (shared across all NGOs, not per-tenant):
- `source_url` (unique/normalized — upsert target for dedup)
- funder name, title, description, deadline, eligibility criteria, funding amount, cause tags,
  geography scope
- `source_type` (structured_feed | ai_research)
- `content_hash`, `last_seen_at`, `last_checked_at`

**`matches`** (per NGO, per opportunity):
- `ngo_id`, `opportunity_id`, `fit_score` (0-100), `rationale` (LLM-generated explanation),
  `eligibility_flags`, `status` (new | reviewed | applied | dismissed)

**`ngo_clusters`**: NGOs are grouped by `(cause_area, geography_bucket)`. The AI research agent
runs per cluster, not per NGO, so one search serves every NGO in that cluster.

## Data Flow

1. **Onboarding**: NGO signs up, fills `ngo_identity` + `ngo_matching_profile` forms.
2. **Clustering**: NGO is assigned/updated into a cluster based on cause area + geography.
3. **Structured feed ingestion** (daily): pulls Grants.gov + SAM.gov Assistance Listings.
   Each source has a `last_synced_at` cursor; only records posted/modified since that cursor are
   fetched — not a full re-pull every day.
4. **AI web-research agent** (per cluster, every 2-3 days; on-demand extra run if a cluster's
   membership just changed):
   a. Build search queries from the cluster's shared profile traits (cause area, geography),
      biased toward recent postings via the search API's date filters.
   b. Skip the cluster's queries entirely if they were already run within the cooldown window
      (query fingerprint + timestamp tracked).
   c. Call search provider (Tavily/Brave) → candidate URLs.
   d. For each URL: check `seen_urls` (content hash / `If-Modified-Since`). If unchanged since
      last check, skip full extraction — just bump `last_seen_at`.
   e. For new/changed pages: fetch, LLM-extract structured opportunity fields.
   f. Upsert into `opportunities` by normalized `source_url` (no duplicate rows for the same
      opportunity re-found later).
5. **Matching pipeline** (runs after ingestion, per NGO):
   a. Embedding similarity (pgvector) between NGO's `ngo_matching_profile` and all open
      `opportunities` → top-N candidates.
   b. LLM scores + explains fit for the top-N candidates only (not the full opportunity set) →
      writes/updates `matches`.
6. **Dashboard**: NGO logs in, sees ranked matches with rationale, can mark reviewed/dismissed.

## Error Handling

- Each NGO's/cluster's run is isolated: a failure (bad profile, API timeout) is logged and
  skipped, never blocks other NGOs/clusters.
- Individual step failures (one search query, one page fetch, one LLM call) get a bounded retry
  (max 2) then are skipped, not fatal to the whole run.
- Opportunity upserts are atomic — no partial writes.
- Provider quota tracking: each provider abstraction tracks calls made against its known free-tier
  cap and pauses/backs off automatically as it nears the limit, rather than failing loudly
  mid-run.
- Run summary logged per scheduled job: clusters/NGOs processed, opportunities found/updated,
  errors count.

## Testing

- Unit tests for the identity/matching-profile split (verify `ngo_identity` fields never appear
  in any LLM/search request payload — this is a security-critical invariant, not just a feature).
- Unit tests for dedup logic (content-hash skip, cursor-based incremental sync, query cooldown).
- Unit tests for matching/scoring logic.
- Integration test for one full agent run (cluster search → extraction → matching) against
  mocked search/LLM providers.
- Manual smoke test of onboarding → dashboard flow.

## Out of Scope (Future Phases)

- Automated application generation/submission, including document storage integration (e.g.
  Google Drive and/or direct upload) to source the NGO's own materials for filling applications —
  to be scoped in its own design spec when Phase 2 starts.
- Monitoring for responses to submitted applications.
- Paid LLM/search provider integration (Anthropic, OpenAI, Candid, etc.) — abstraction layer is
  built to support this later, but no paid provider is wired up in Phase 1.
- Cloud deployment/hosting.
