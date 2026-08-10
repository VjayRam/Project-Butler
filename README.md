# Butler — NGO Sponsor & Grant Discovery Platform

An AI-powered platform that helps NGOs and nonprofits find qualifying corporate sponsors,
government grants, and funding opportunities.

## Phase 1: Discovery/Matching Engine (current)

NGOs sign up, describe themselves, and receive a continuously-refreshed, ranked list of
grant/sponsorship opportunities they qualify for — sourced from structured government data
feeds (Grants.gov, SAM.gov) and an AI-driven web research agent.

Design: [`docs/superpowers/specs/2026-08-10-discovery-engine-design.md`](docs/superpowers/specs/2026-08-10-discovery-engine-design.md)
Implementation plan: [`docs/superpowers/plans/2026-08-10-discovery-engine.md`](docs/superpowers/plans/2026-08-10-discovery-engine.md)

## Future Phases

- Automated application generation and submission
- Monitoring for responses to submitted applications

## Tech Stack

- **Backend:** Python 3.11+, FastAPI, SQLAlchemy, managed with [uv](https://docs.astral.sh/uv/)
- **Database:** Supabase (Postgres + pgvector)
- **Frontend:** Vite + React + react-router
- **LLM providers:** OpenRouter, Groq, NVIDIA NIM (free-tier, swappable via config)
- **Search providers:** Tavily, Brave (free-tier, swappable via config)

## Project Structure

```
backend/    FastAPI app, services, providers, tests (see backend/README.md once scaffolded)
frontend/   Vite + React app (see frontend/README.md once scaffolded)
docs/       Design specs and implementation plans
```

## Getting Started

Backend and frontend setup instructions will be added here as each is scaffolded
(see the implementation plan linked above for current status).
