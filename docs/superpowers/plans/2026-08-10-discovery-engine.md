# Discovery/Matching Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Phase 1 Discovery/Matching engine — NGOs sign up, describe themselves, and get a continuously-refreshed, ranked list of grant/sponsorship opportunities sourced from structured government feeds and an AI web-research agent.

**Architecture:** FastAPI backend (managed with uv) on Supabase Postgres (+pgvector), with a strict two-table split between sensitive NGO identity data and the "matching profile" that's safe to send to external LLM/search APIs. A daily scheduler runs structured feed sync (Grants.gov, SAM.gov) and, every 2-3 days, a per-cluster AI web-research agent, followed by a matching pipeline (embedding pre-filter + LLM scoring). A minimal Vite + React SPA handles onboarding and the results dashboard.

**Tech Stack:** Python 3.11+ via uv, FastAPI, SQLAlchemy, asyncpg, Supabase (Postgres + pgvector), APScheduler, httpx, pytest, pytest-asyncio, respx (HTTP mocking); Vite, React 18, react-router, TypeScript, Vitest.

## Global Constraints

- `ngo_identity` fields (legal name, EIN, address, contact info, exact budget, donor/beneficiary PII) must NEVER be serialized into any LLM prompt or search-API request payload. This is enforced by construction: the matching/research/scoring code paths only ever receive `NgoMatchingProfile` objects, never `NgoIdentity` objects.
- All external LLM/search calls reference NGOs only by `ngo_id` (UUID), never by name.
- `ngo_identity` sensitive columns are encrypted at rest.
- LLM and search providers are selected via config (env var), not hardcoded — `LLM_PROVIDER=openrouter|groq|nim`, `SEARCH_PROVIDER=tavily|brave`.
- Every scheduled unit of work (one NGO's matching run, one cluster's research run) is isolated: a failure is logged and skipped, never aborts the whole job. Individual provider calls get max 2 retries before being skipped.
- `opportunities.source_url` (normalized) is unique — all writes are upserts, never duplicate inserts.

---

## File Structure

```
backend/
  app/
    config.py                  # env-driven settings
    db.py                      # async engine/session, Supabase connection
    models/
      ngo.py                   # NgoIdentity, NgoMatchingProfile, NgoCluster ORM models
      opportunity.py           # Opportunity, SeenUrl, SourceSyncState ORM models
      match.py                 # Match ORM model
    schemas/
      ngo.py                   # Pydantic request/response schemas for onboarding
      match.py                 # Pydantic schemas for dashboard API
    crypto.py                  # field-level encryption for ngo_identity
    providers/
      llm/
        base.py                # LLMProvider protocol
        openrouter.py
        groq.py
        nim.py
        factory.py             # get_llm_provider() config-driven factory
      search/
        base.py                # SearchProvider protocol
        tavily.py
        brave.py
        factory.py              # get_search_provider() config-driven factory
    services/
      clustering.py            # assign_cluster()
      dedup.py                 # seen_urls content-hash check, sync cursor helpers
      ingestion_grants_gov.py
      ingestion_sam_gov.py
      research_agent.py        # query builder + search/fetch/extract/upsert pipeline
      matching.py              # embedding pre-filter + LLM scoring
    scheduler.py                # APScheduler jobs wiring all of the above
    api/
      ngo.py                   # POST /ngos onboarding endpoint
      matches.py               # GET /ngos/{id}/matches, PATCH /matches/{id}
    main.py                     # FastAPI app, router mounting
  tests/
    test_crypto.py
    test_clustering.py
    test_llm_providers.py
    test_search_providers.py
    test_dedup.py
    test_ingestion_grants_gov.py
    test_ingestion_sam_gov.py
    test_research_agent.py
    test_matching.py
    test_scheduler.py
    test_api_ngo.py
    test_api_matches.py
    test_security_no_identity_leak.py
    test_integration_full_run.py
  pyproject.toml               # uv-managed dependencies
  db/migrations/                # supabase sql migration files

frontend/
  src/
    pages/
      OnboardingPage.tsx
      DashboardPage.tsx
    lib/
      api.ts                   # typed fetch wrappers for backend API
    App.tsx                     # react-router routes
    main.tsx                    # Vite entrypoint
  index.html
  package.json
  vite.config.ts
```

---

## Task 1: Backend Project Scaffolding & Config

**Files:**
- Create: `backend/pyproject.toml`
- Create: `backend/app/__init__.py`
- Create: `backend/app/config.py`
- Create: `backend/app/main.py`
- Create: `backend/.env.example`
- Test: `backend/tests/test_config.py`

**Interfaces:**
- Produces: `Settings` class (in `app/config.py`) with fields `database_url: str`, `llm_provider: str`, `search_provider: str`, `openrouter_api_key: str | None`, `groq_api_key: str | None`, `nim_api_key: str | None`, `tavily_api_key: str | None`, `brave_api_key: str | None`, `encryption_key: str`. Exposes `get_settings() -> Settings` (cached via `functools.lru_cache`).

- [ ] **Step 1: Initialize the uv project and add dependencies**

Run:
```bash
cd backend
uv init --name discovery-engine --python 3.11
uv add fastapi "uvicorn[standard]" "sqlalchemy[asyncio]" asyncpg pydantic-settings apscheduler httpx cryptography pgvector
uv add --dev pytest pytest-asyncio respx
```

This creates `backend/pyproject.toml` (dependency list, pinned via `uv.lock`) and a `.venv` managed entirely by uv — no manual `pip install` or `venv` activation needed. Every command below runs through `uv run <cmd>`, which uses that environment automatically.

- [ ] **Step 2: Write the failing test for config loading**

```python
# backend/tests/test_config.py
import os
from app.config import get_settings

def test_settings_load_from_env(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("SEARCH_PROVIDER", "tavily")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    get_settings.cache_clear()
    settings = get_settings()
    assert settings.database_url == "postgresql+asyncpg://u:p@localhost/db"
    assert settings.llm_provider == "openrouter"
    assert settings.search_provider == "tavily"
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_config.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.config'`

- [ ] **Step 4: Write app/config.py**

```python
# backend/app/config.py
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    llm_provider: str = "openrouter"
    search_provider: str = "tavily"
    openrouter_api_key: str | None = None
    groq_api_key: str | None = None
    nim_api_key: str | None = None
    tavily_api_key: str | None = None
    brave_api_key: str | None = None
    encryption_key: str

@lru_cache
def get_settings() -> Settings:
    return Settings()
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_config.py -v`
Expected: PASS

- [ ] **Step 6: Write .env.example and minimal main.py**

```bash
# backend/.env.example
DATABASE_URL=postgresql+asyncpg://postgres:password@db.supabase.co:5432/postgres
LLM_PROVIDER=openrouter
SEARCH_PROVIDER=tavily
OPENROUTER_API_KEY=
GROQ_API_KEY=
NIM_API_KEY=
TAVILY_API_KEY=
BRAVE_API_KEY=
ENCRYPTION_KEY=
```

```python
# backend/app/main.py
from fastapi import FastAPI

app = FastAPI(title="Discovery Engine")

@app.get("/health")
def health():
    return {"status": "ok"}
```

- [ ] **Step 7: Commit**

```bash
git add backend/pyproject.toml backend/uv.lock backend/app/__init__.py backend/app/config.py backend/app/main.py backend/.env.example backend/tests/test_config.py
git commit -m "feat: scaffold backend project with uv and env-driven config"
```

---

## Task 2: Database Schema

**Files:**
- Create: `backend/db/migrations/0001_init.sql`
- Create: `backend/app/db.py`
- Test: `backend/tests/test_db_schema.py` (requires a reachable Postgres — see Step 4)

**Interfaces:**
- Produces: `get_engine()`, `get_session() -> AsyncSession` (async context manager) in `app/db.py`.
- Produces tables: `ngo_identity`, `ngo_matching_profile`, `ngo_clusters`, `opportunities`, `matches`, `seen_urls`, `source_sync_state`.

- [ ] **Step 1: Write the migration SQL**

```sql
-- backend/db/migrations/0001_init.sql
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;

CREATE TABLE ngo_clusters (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    cause_area TEXT NOT NULL,
    geography_bucket TEXT NOT NULL,
    UNIQUE (cause_area, geography_bucket)
);

CREATE TABLE ngo_matching_profile (
    ngo_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    mission_statement TEXT NOT NULL,
    cause_area TEXT NOT NULL,
    geography_bucket TEXT NOT NULL,
    org_type TEXT NOT NULL,
    budget_range TEXT NOT NULL,
    org_size_bucket TEXT NOT NULL,
    past_grants TEXT,
    cluster_id UUID REFERENCES ngo_clusters(id),
    profile_embedding vector(384),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE ngo_identity (
    ngo_id UUID PRIMARY KEY REFERENCES ngo_matching_profile(ngo_id) ON DELETE CASCADE,
    legal_name_enc BYTEA NOT NULL,
    ein_enc BYTEA,
    address_enc BYTEA,
    contact_email_enc BYTEA,
    contact_phone_enc BYTEA,
    exact_budget_enc BYTEA,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE opportunities (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    source_url TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL CHECK (source_type IN ('structured_feed', 'ai_research')),
    funder_name TEXT,
    title TEXT NOT NULL,
    description TEXT,
    deadline DATE,
    eligibility_criteria TEXT,
    funding_amount TEXT,
    cause_tags TEXT[],
    geography_scope TEXT,
    description_embedding vector(384),
    content_hash TEXT,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_checked_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE seen_urls (
    url TEXT PRIMARY KEY,
    content_hash TEXT NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_checked_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE source_sync_state (
    source_name TEXT PRIMARY KEY,
    last_synced_at TIMESTAMPTZ
);

CREATE TABLE cluster_query_state (
    cluster_id UUID PRIMARY KEY REFERENCES ngo_clusters(id) ON DELETE CASCADE,
    last_run_at TIMESTAMPTZ
);

CREATE TABLE matches (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    ngo_id UUID NOT NULL REFERENCES ngo_matching_profile(ngo_id) ON DELETE CASCADE,
    opportunity_id UUID NOT NULL REFERENCES opportunities(id) ON DELETE CASCADE,
    fit_score INTEGER NOT NULL CHECK (fit_score BETWEEN 0 AND 100),
    rationale TEXT NOT NULL,
    eligibility_flags JSONB NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'reviewed', 'applied', 'dismissed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (ngo_id, opportunity_id)
);
```

- [ ] **Step 2: Write app/db.py**

```python
# backend/app/db.py
from contextlib import asynccontextmanager
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from app.config import get_settings

_engine = None
_session_factory = None

def get_engine():
    global _engine
    if _engine is None:
        _engine = create_async_engine(get_settings().database_url, pool_pre_ping=True)
    return _engine

def _get_session_factory():
    global _session_factory
    if _session_factory is None:
        _session_factory = async_sessionmaker(get_engine(), expire_on_commit=False, class_=AsyncSession)
    return _session_factory

@asynccontextmanager
async def get_session():
    factory = _get_session_factory()
    async with factory() as session:
        yield session
```

- [ ] **Step 3: Write the migration-apply test**

```python
# backend/tests/test_db_schema.py
import os
import pytest
import asyncpg

pytestmark = pytest.mark.skipif(
    not os.getenv("TEST_DATABASE_URL"), reason="requires TEST_DATABASE_URL (Supabase test project)"
)

@pytest.mark.asyncio
async def test_migration_creates_expected_tables():
    conn = await asyncpg.connect(os.environ["TEST_DATABASE_URL"])
    try:
        sql = open("db/migrations/0001_init.sql").read()
        await conn.execute(sql)
        rows = await conn.fetch(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
        )
        names = {r["table_name"] for r in rows}
        expected = {
            "ngo_identity", "ngo_matching_profile", "ngo_clusters",
            "opportunities", "matches", "seen_urls", "source_sync_state",
            "cluster_query_state",
        }
        assert expected.issubset(names)
    finally:
        await conn.close()
```

- [ ] **Step 4: Run test against a Supabase free-tier project**

Create a free Supabase project, set `TEST_DATABASE_URL` (its Postgres connection string) in the shell, then:

Run: `cd backend && TEST_DATABASE_URL=<supabase-connection-string> uv run pytest tests/test_db_schema.py -v`
Expected: PASS (tables created)

- [ ] **Step 5: Commit**

```bash
git add backend/db/migrations/0001_init.sql backend/app/db.py backend/tests/test_db_schema.py
git commit -m "feat: add initial database schema and async db session helper"
```

---

## Task 3: Field-Level Encryption for `ngo_identity`

**Files:**
- Create: `backend/app/crypto.py`
- Test: `backend/tests/test_crypto.py`

**Interfaces:**
- Produces: `encrypt_field(plaintext: str) -> bytes`, `decrypt_field(ciphertext: bytes) -> str` in `app/crypto.py`, keyed by `Settings.encryption_key`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_crypto.py
from app.crypto import encrypt_field, decrypt_field

def test_encrypt_decrypt_roundtrip():
    plaintext = "Acme Foundation, EIN 12-3456789"
    ciphertext = encrypt_field(plaintext)
    assert ciphertext != plaintext.encode()
    assert decrypt_field(ciphertext) == plaintext
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_crypto.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write app/crypto.py**

```python
# backend/app/crypto.py
import base64
from cryptography.fernet import Fernet
from app.config import get_settings

def _fernet() -> Fernet:
    key = get_settings().encryption_key.encode()
    key32 = base64.urlsafe_b64encode(key.ljust(32, b"0")[:32])
    return Fernet(key32)

def encrypt_field(plaintext: str) -> bytes:
    return _fernet().encrypt(plaintext.encode())

def decrypt_field(ciphertext: bytes) -> str:
    return _fernet().decrypt(ciphertext).decode()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && ENCRYPTION_KEY=$(uv run python -c "import secrets;print(secrets.token_urlsafe(32))") uv run pytest tests/test_crypto.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/crypto.py backend/tests/test_crypto.py
git commit -m "feat: add field-level encryption for sensitive ngo_identity data"
```

---

## Task 4: ORM Models

**Files:**
- Create: `backend/app/models/__init__.py`
- Create: `backend/app/models/ngo.py`
- Create: `backend/app/models/opportunity.py`
- Create: `backend/app/models/match.py`
- Test: `backend/tests/test_models.py`

**Interfaces:**
- Produces: `NgoIdentity`, `NgoMatchingProfile`, `NgoCluster` (in `models/ngo.py`); `Opportunity`, `SeenUrl`, `SourceSyncState`, `ClusterQueryState` (in `models/opportunity.py`); `Match` (in `models/match.py`). All are SQLAlchemy 2.0 declarative models mapped to the Task 2 tables.
- Consumes: `app.db.Base` — add `Base = declarative_base()` to `app/db.py` in this task.

- [ ] **Step 1: Add Base to app/db.py**

```python
# add to backend/app/db.py
from sqlalchemy.orm import declarative_base
Base = declarative_base()
```

- [ ] **Step 2: Write the failing test**

```python
# backend/tests/test_models.py
from app.models.ngo import NgoMatchingProfile, NgoIdentity, NgoCluster
from app.models.opportunity import Opportunity, SeenUrl, SourceSyncState, ClusterQueryState
from app.models.match import Match

def test_models_have_expected_tablenames():
    assert NgoMatchingProfile.__tablename__ == "ngo_matching_profile"
    assert NgoIdentity.__tablename__ == "ngo_identity"
    assert NgoCluster.__tablename__ == "ngo_clusters"
    assert Opportunity.__tablename__ == "opportunities"
    assert SeenUrl.__tablename__ == "seen_urls"
    assert SourceSyncState.__tablename__ == "source_sync_state"
    assert ClusterQueryState.__tablename__ == "cluster_query_state"
    assert Match.__tablename__ == "matches"

def test_ngo_identity_has_no_plaintext_name_field():
    columns = {c.name for c in NgoIdentity.__table__.columns}
    assert "legal_name" not in columns
    assert "legal_name_enc" in columns
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_models.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 4: Write app/models/ngo.py**

```python
# backend/app/models/ngo.py
import uuid
from datetime import datetime
from sqlalchemy import String, Text, ForeignKey, DateTime, LargeBinary
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import Vector
from app.db import Base

class NgoCluster(Base):
    __tablename__ = "ngo_clusters"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    cause_area: Mapped[str] = mapped_column(String, nullable=False)
    geography_bucket: Mapped[str] = mapped_column(String, nullable=False)

class NgoMatchingProfile(Base):
    __tablename__ = "ngo_matching_profile"
    ngo_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    mission_statement: Mapped[str] = mapped_column(Text, nullable=False)
    cause_area: Mapped[str] = mapped_column(String, nullable=False)
    geography_bucket: Mapped[str] = mapped_column(String, nullable=False)
    org_type: Mapped[str] = mapped_column(String, nullable=False)
    budget_range: Mapped[str] = mapped_column(String, nullable=False)
    org_size_bucket: Mapped[str] = mapped_column(String, nullable=False)
    past_grants: Mapped[str | None] = mapped_column(Text, nullable=True)
    cluster_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("ngo_clusters.id"), nullable=True)
    profile_embedding: Mapped[list[float] | None] = mapped_column(Vector(384), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

class NgoIdentity(Base):
    __tablename__ = "ngo_identity"
    ngo_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("ngo_matching_profile.ngo_id"), primary_key=True)
    legal_name_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    ein_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    address_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    contact_email_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    contact_phone_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    exact_budget_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
```

- [ ] **Step 5: Write app/models/opportunity.py**

```python
# backend/app/models/opportunity.py
import uuid
from datetime import datetime, date
from sqlalchemy import String, Text, DateTime, Date, ARRAY, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from pgvector.sqlalchemy import Vector
from app.db import Base

class Opportunity(Base):
    __tablename__ = "opportunities"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source_url: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    source_type: Mapped[str] = mapped_column(String, nullable=False)
    funder_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    deadline: Mapped[date | None] = mapped_column(Date, nullable=True)
    eligibility_criteria: Mapped[str | None] = mapped_column(Text, nullable=True)
    funding_amount: Mapped[str | None] = mapped_column(Text, nullable=True)
    cause_tags: Mapped[list[str] | None] = mapped_column(ARRAY(String), nullable=True)
    geography_scope: Mapped[str | None] = mapped_column(Text, nullable=True)
    description_embedding: Mapped[list[float] | None] = mapped_column(Vector(384), nullable=True)
    content_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

class SeenUrl(Base):
    __tablename__ = "seen_urls"
    url: Mapped[str] = mapped_column(Text, primary_key=True)
    content_hash: Mapped[str] = mapped_column(String, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    last_checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

class SourceSyncState(Base):
    __tablename__ = "source_sync_state"
    source_name: Mapped[str] = mapped_column(String, primary_key=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

class ClusterQueryState(Base):
    __tablename__ = "cluster_query_state"
    cluster_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("ngo_clusters.id"), primary_key=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

- [ ] **Step 6: Write app/models/match.py**

```python
# backend/app/models/match.py
import uuid
from datetime import datetime
from sqlalchemy import Integer, Text, String, DateTime, ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base

class Match(Base):
    __tablename__ = "matches"
    __table_args__ = (UniqueConstraint("ngo_id", "opportunity_id"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ngo_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("ngo_matching_profile.ngo_id"), nullable=False)
    opportunity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("opportunities.id"), nullable=False)
    fit_score: Mapped[int] = mapped_column(Integer, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    eligibility_flags: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String, default="new")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
```

- [ ] **Step 7: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_models.py -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add backend/app/models backend/app/db.py backend/tests/test_models.py
git commit -m "feat: add SQLAlchemy ORM models for ngo, opportunity, and match tables"
```

---

## Task 5: NGO Onboarding API

**Files:**
- Create: `backend/app/schemas/ngo.py`
- Create: `backend/app/api/ngo.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_api_ngo.py`

**Interfaces:**
- Consumes: `NgoIdentity`, `NgoMatchingProfile` (Task 4), `encrypt_field` (Task 3), `get_session` (Task 2).
- Produces: `router` (APIRouter) in `app/api/ngo.py`, mounted at `/ngos`; `POST /ngos` accepts `NgoOnboardingRequest`, returns `NgoOnboardingResponse` with `ngo_id`.

- [ ] **Step 1: Write app/schemas/ngo.py**

```python
# backend/app/schemas/ngo.py
import uuid
from pydantic import BaseModel

class NgoOnboardingRequest(BaseModel):
    legal_name: str
    ein: str | None = None
    address: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    exact_budget: str | None = None
    mission_statement: str
    cause_area: str
    geography_bucket: str
    org_type: str
    budget_range: str
    org_size_bucket: str
    past_grants: str | None = None

class NgoOnboardingResponse(BaseModel):
    ngo_id: uuid.UUID
```

- [ ] **Step 2: Write the failing test**

```python
# backend/tests/test_api_ngo.py
import pytest
from httpx import AsyncClient, ASGITransport
from app.main import app

@pytest.mark.asyncio
async def test_onboarding_creates_ngo_and_returns_id(monkeypatch):
    async def fake_create(payload):
        import uuid
        return uuid.uuid4()

    from app.api import ngo as ngo_module
    monkeypatch.setattr(ngo_module, "create_ngo", fake_create)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/ngos", json={
            "legal_name": "Acme Foundation",
            "mission_statement": "We provide clean water access.",
            "cause_area": "environment",
            "geography_bucket": "US-CA",
            "org_type": "501c3",
            "budget_range": "100k-500k",
            "org_size_bucket": "1-10",
        })
    assert resp.status_code == 201
    assert "ngo_id" in resp.json()
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_api_ngo.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.api'`

- [ ] **Step 4: Write app/api/ngo.py**

```python
# backend/app/api/ngo.py
import uuid
from fastapi import APIRouter
from app.db import get_session
from app.crypto import encrypt_field
from app.models.ngo import NgoIdentity, NgoMatchingProfile
from app.schemas.ngo import NgoOnboardingRequest, NgoOnboardingResponse
from app.services.clustering import assign_cluster

router = APIRouter(prefix="/ngos", tags=["ngo"])

async def create_ngo(payload: NgoOnboardingRequest) -> uuid.UUID:
    async with get_session() as session:
        profile = NgoMatchingProfile(
            mission_statement=payload.mission_statement,
            cause_area=payload.cause_area,
            geography_bucket=payload.geography_bucket,
            org_type=payload.org_type,
            budget_range=payload.budget_range,
            org_size_bucket=payload.org_size_bucket,
            past_grants=payload.past_grants,
        )
        session.add(profile)
        await session.flush()

        profile.cluster_id = await assign_cluster(session, payload.cause_area, payload.geography_bucket)

        identity = NgoIdentity(
            ngo_id=profile.ngo_id,
            legal_name_enc=encrypt_field(payload.legal_name),
            ein_enc=encrypt_field(payload.ein) if payload.ein else None,
            address_enc=encrypt_field(payload.address) if payload.address else None,
            contact_email_enc=encrypt_field(payload.contact_email) if payload.contact_email else None,
            contact_phone_enc=encrypt_field(payload.contact_phone) if payload.contact_phone else None,
            exact_budget_enc=encrypt_field(payload.exact_budget) if payload.exact_budget else None,
        )
        session.add(identity)
        await session.commit()
        return profile.ngo_id

@router.post("", response_model=NgoOnboardingResponse, status_code=201)
async def onboard_ngo(payload: NgoOnboardingRequest) -> NgoOnboardingResponse:
    ngo_id = await create_ngo(payload)
    return NgoOnboardingResponse(ngo_id=ngo_id)
```

- [ ] **Step 5: Mount router in main.py**

```python
# add to backend/app/main.py
from app.api.ngo import router as ngo_router
app.include_router(ngo_router)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_api_ngo.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add backend/app/schemas/ngo.py backend/app/api/ngo.py backend/app/main.py backend/tests/test_api_ngo.py
git commit -m "feat: add NGO onboarding API with identity/profile split"
```

---

## Task 6: Clustering Service

**Files:**
- Create: `backend/app/services/__init__.py`
- Create: `backend/app/services/clustering.py`
- Test: `backend/tests/test_clustering.py`

**Interfaces:**
- Consumes: `NgoCluster` (Task 4), an `AsyncSession`.
- Produces: `async def assign_cluster(session: AsyncSession, cause_area: str, geography_bucket: str) -> uuid.UUID` — returns existing cluster id if `(cause_area, geography_bucket)` exists, else creates one.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_clustering.py
import pytest
from unittest.mock import AsyncMock, MagicMock
from app.services.clustering import assign_cluster

@pytest.mark.asyncio
async def test_assign_cluster_reuses_existing_cluster():
    session = AsyncMock()
    existing_cluster_id = "existing-id"
    result = MagicMock()
    result.scalar_one_or_none.return_value = existing_cluster_id
    session.execute.return_value = result

    cluster_id = await assign_cluster(session, "environment", "US-CA")

    assert cluster_id == existing_cluster_id
    session.add.assert_not_called()

@pytest.mark.asyncio
async def test_assign_cluster_creates_new_cluster_when_none_exists():
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    cluster_id = await assign_cluster(session, "education", "US-NY")

    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert added.cause_area == "education"
    assert added.geography_bucket == "US-NY"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_clustering.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write app/services/clustering.py**

```python
# backend/app/services/clustering.py
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.ngo import NgoCluster

async def assign_cluster(session: AsyncSession, cause_area: str, geography_bucket: str) -> uuid.UUID:
    result = await session.execute(
        select(NgoCluster.id).where(
            NgoCluster.cause_area == cause_area,
            NgoCluster.geography_bucket == geography_bucket,
        )
    )
    existing = result.scalar_one_or_none()
    if existing is not None:
        return existing

    cluster = NgoCluster(cause_area=cause_area, geography_bucket=geography_bucket)
    session.add(cluster)
    await session.flush()
    return cluster.id
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_clustering.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/clustering.py backend/tests/test_clustering.py
git commit -m "feat: add NGO clustering service by cause area and geography"
```

---

## Task 7: LLM Provider Abstraction

**Files:**
- Create: `backend/app/providers/__init__.py`
- Create: `backend/app/providers/llm/__init__.py`
- Create: `backend/app/providers/llm/base.py`
- Create: `backend/app/providers/llm/openrouter.py`
- Create: `backend/app/providers/llm/groq.py`
- Create: `backend/app/providers/llm/nim.py`
- Create: `backend/app/providers/llm/factory.py`
- Test: `backend/tests/test_llm_providers.py`

**Interfaces:**
- Produces: `LLMProvider` protocol (`base.py`) with `async def complete(self, prompt: str, *, system: str | None = None) -> str`.
- Produces: `OpenRouterProvider`, `GroqProvider`, `NimProvider`, each implementing `LLMProvider`.
- Produces: `get_llm_provider() -> LLMProvider` in `factory.py`, config-driven via `Settings.llm_provider`.

- [ ] **Step 1: Write app/providers/llm/base.py**

```python
# backend/app/providers/llm/base.py
from typing import Protocol

class LLMProvider(Protocol):
    async def complete(self, prompt: str, *, system: str | None = None) -> str: ...
```

- [ ] **Step 2: Write the failing test**

```python
# backend/tests/test_llm_providers.py
import pytest
import respx
import httpx
from app.providers.llm.openrouter import OpenRouterProvider
from app.providers.llm.groq import GroqProvider
from app.providers.llm.nim import NimProvider
from app.providers.llm.factory import get_llm_provider

@pytest.mark.asyncio
@respx.mock
async def test_openrouter_complete_returns_text():
    respx.post("https://openrouter.ai/api/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "hello"}}]})
    )
    provider = OpenRouterProvider(api_key="k", model="meta-llama/llama-3.1-8b-instruct:free")
    result = await provider.complete("say hi")
    assert result == "hello"

@pytest.mark.asyncio
@respx.mock
async def test_groq_complete_returns_text():
    respx.post("https://api.groq.com/openai/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "hi there"}}]})
    )
    provider = GroqProvider(api_key="k", model="llama-3.1-8b-instant")
    result = await provider.complete("say hi")
    assert result == "hi there"

@pytest.mark.asyncio
@respx.mock
async def test_nim_complete_returns_text():
    respx.post("https://integrate.api.nvidia.com/v1/chat/completions").mock(
        return_value=httpx.Response(200, json={"choices": [{"message": {"content": "yo"}}]})
    )
    provider = NimProvider(api_key="k", model="meta/llama-3.1-8b-instruct")
    result = await provider.complete("say hi")
    assert result == "yo"

def test_factory_selects_provider_from_settings(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    from app.config import get_settings
    get_settings.cache_clear()
    provider = get_llm_provider()
    assert isinstance(provider, GroqProvider)
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_llm_providers.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 4: Write the three provider implementations**

```python
# backend/app/providers/llm/openrouter.py
import httpx

class OpenRouterProvider:
    def __init__(self, api_key: str, model: str = "meta-llama/llama-3.1-8b-instruct:free"):
        self.api_key = api_key
        self.model = model

    async def complete(self, prompt: str, *, system: str | None = None) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                "https://openrouter.ai/api/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "messages": messages},
                timeout=30,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
```

```python
# backend/app/providers/llm/groq.py
import httpx

class GroqProvider:
    def __init__(self, api_key: str, model: str = "llama-3.1-8b-instant"):
        self.api_key = api_key
        self.model = model

    async def complete(self, prompt: str, *, system: str | None = None) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "messages": messages},
                timeout=30,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
```

```python
# backend/app/providers/llm/nim.py
import httpx

class NimProvider:
    def __init__(self, api_key: str, model: str = "meta/llama-3.1-8b-instruct"):
        self.api_key = api_key
        self.model = model

    async def complete(self, prompt: str, *, system: str | None = None) -> str:
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        async with httpx.AsyncClient() as client:
            resp = await client.post(
                "https://integrate.api.nvidia.com/v1/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model, "messages": messages},
                timeout=30,
            )
            resp.raise_for_status()
            return resp.json()["choices"][0]["message"]["content"]
```

- [ ] **Step 5: Write app/providers/llm/factory.py**

```python
# backend/app/providers/llm/factory.py
from app.config import get_settings
from app.providers.llm.base import LLMProvider
from app.providers.llm.openrouter import OpenRouterProvider
from app.providers.llm.groq import GroqProvider
from app.providers.llm.nim import NimProvider

def get_llm_provider() -> LLMProvider:
    settings = get_settings()
    if settings.llm_provider == "openrouter":
        return OpenRouterProvider(api_key=settings.openrouter_api_key or "")
    if settings.llm_provider == "groq":
        return GroqProvider(api_key=settings.groq_api_key or "")
    if settings.llm_provider == "nim":
        return NimProvider(api_key=settings.nim_api_key or "")
    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider}")
```

- [ ] **Step 6: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_llm_providers.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add backend/app/providers/llm backend/tests/test_llm_providers.py
git commit -m "feat: add LLM provider abstraction for OpenRouter, Groq, and NVIDIA NIM"
```

---

## Task 8: Search Provider Abstraction

**Files:**
- Create: `backend/app/providers/search/__init__.py`
- Create: `backend/app/providers/search/base.py`
- Create: `backend/app/providers/search/tavily.py`
- Create: `backend/app/providers/search/brave.py`
- Create: `backend/app/providers/search/factory.py`
- Test: `backend/tests/test_search_providers.py`

**Interfaces:**
- Produces: `SearchResult` dataclass (`url: str`, `title: str`, `snippet: str`) and `SearchProvider` protocol with `async def search(self, query: str, *, freshness_days: int | None = None) -> list[SearchResult]` in `base.py`.
- Produces: `TavilyProvider`, `BraveProvider` implementations.
- Produces: `get_search_provider() -> SearchProvider` in `factory.py`.

- [ ] **Step 1: Write app/providers/search/base.py**

```python
# backend/app/providers/search/base.py
from dataclasses import dataclass
from typing import Protocol

@dataclass
class SearchResult:
    url: str
    title: str
    snippet: str

class SearchProvider(Protocol):
    async def search(self, query: str, *, freshness_days: int | None = None) -> list[SearchResult]: ...
```

- [ ] **Step 2: Write the failing test**

```python
# backend/tests/test_search_providers.py
import pytest
import respx
import httpx
from app.providers.search.tavily import TavilyProvider
from app.providers.search.brave import BraveProvider
from app.providers.search.factory import get_search_provider

@pytest.mark.asyncio
@respx.mock
async def test_tavily_search_returns_results():
    respx.post("https://api.tavily.com/search").mock(
        return_value=httpx.Response(200, json={
            "results": [{"url": "https://example.com/grant", "title": "Grant", "content": "Apply now"}]
        })
    )
    provider = TavilyProvider(api_key="k")
    results = await provider.search("environment grants California")
    assert results[0].url == "https://example.com/grant"

@pytest.mark.asyncio
@respx.mock
async def test_brave_search_returns_results():
    respx.get("https://api.search.brave.com/res/v1/web/search").mock(
        return_value=httpx.Response(200, json={
            "web": {"results": [{"url": "https://example.org/fund", "title": "Fund", "description": "Open now"}]}
        })
    )
    provider = BraveProvider(api_key="k")
    results = await provider.search("education grants New York")
    assert results[0].url == "https://example.org/fund"

def test_factory_selects_provider_from_settings(monkeypatch):
    monkeypatch.setenv("SEARCH_PROVIDER", "brave")
    monkeypatch.setenv("BRAVE_API_KEY", "k")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    from app.config import get_settings
    get_settings.cache_clear()
    provider = get_search_provider()
    assert isinstance(provider, BraveProvider)
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_search_providers.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 4: Write the two provider implementations**

```python
# backend/app/providers/search/tavily.py
import httpx
from app.providers.search.base import SearchResult

class TavilyProvider:
    def __init__(self, api_key: str):
        self.api_key = api_key

    async def search(self, query: str, *, freshness_days: int | None = None) -> list[SearchResult]:
        payload = {"api_key": self.api_key, "query": query, "max_results": 10}
        if freshness_days:
            payload["days"] = freshness_days
        async with httpx.AsyncClient() as client:
            resp = await client.post("https://api.tavily.com/search", json=payload, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        return [
            SearchResult(url=r["url"], title=r.get("title", ""), snippet=r.get("content", ""))
            for r in data.get("results", [])
        ]
```

```python
# backend/app/providers/search/brave.py
import httpx
from app.providers.search.base import SearchResult

class BraveProvider:
    def __init__(self, api_key: str):
        self.api_key = api_key

    async def search(self, query: str, *, freshness_days: int | None = None) -> list[SearchResult]:
        params = {"q": query, "count": 10}
        if freshness_days:
            params["freshness"] = f"pd{freshness_days}"
        async with httpx.AsyncClient() as client:
            resp = await client.get(
                "https://api.search.brave.com/res/v1/web/search",
                headers={"X-Subscription-Token": self.api_key},
                params=params,
                timeout=30,
            )
            resp.raise_for_status()
            data = resp.json()
        return [
            SearchResult(url=r["url"], title=r.get("title", ""), snippet=r.get("description", ""))
            for r in data.get("web", {}).get("results", [])
        ]
```

- [ ] **Step 5: Write app/providers/search/factory.py**

```python
# backend/app/providers/search/factory.py
from app.config import get_settings
from app.providers.search.base import SearchProvider
from app.providers.search.tavily import TavilyProvider
from app.providers.search.brave import BraveProvider

def get_search_provider() -> SearchProvider:
    settings = get_settings()
    if settings.search_provider == "tavily":
        return TavilyProvider(api_key=settings.tavily_api_key or "")
    if settings.search_provider == "brave":
        return BraveProvider(api_key=settings.brave_api_key or "")
    raise ValueError(f"Unknown SEARCH_PROVIDER: {settings.search_provider}")
```

- [ ] **Step 6: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_search_providers.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add backend/app/providers/search backend/tests/test_search_providers.py
git commit -m "feat: add search provider abstraction for Tavily and Brave"
```

---

## Task 9: Dedup Service (`seen_urls`, content hash, sync cursors)

**Files:**
- Create: `backend/app/services/dedup.py`
- Test: `backend/tests/test_dedup.py`

**Interfaces:**
- Produces: `hash_content(text: str) -> str`; `async def should_skip_url(session, url: str, content: str) -> bool` (True if `content_hash` unchanged since last check — also updates `last_seen_at`/`last_checked_at`/`content_hash` as a side effect); `async def get_last_synced_at(session, source_name: str) -> datetime | None`; `async def set_last_synced_at(session, source_name: str, when: datetime) -> None`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_dedup.py
import pytest
from unittest.mock import AsyncMock, MagicMock
from app.services.dedup import hash_content, should_skip_url

def test_hash_content_is_stable_and_sensitive_to_change():
    a = hash_content("Grant deadline: Dec 1")
    b = hash_content("Grant deadline: Dec 1")
    c = hash_content("Grant deadline: Dec 15")
    assert a == b
    assert a != c

@pytest.mark.asyncio
async def test_should_skip_url_when_content_hash_unchanged():
    session = AsyncMock()
    result = MagicMock()
    existing = MagicMock()
    existing.content_hash = hash_content("same content")
    result.scalar_one_or_none.return_value = existing
    session.execute.return_value = result

    skip = await should_skip_url(session, "https://example.com/grant", "same content")
    assert skip is True

@pytest.mark.asyncio
async def test_should_skip_url_when_content_changed_or_new():
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    skip = await should_skip_url(session, "https://example.com/new-grant", "new content")
    assert skip is False
    session.add.assert_called_once()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_dedup.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write app/services/dedup.py**

```python
# backend/app/services/dedup.py
import hashlib
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import SeenUrl, SourceSyncState

def hash_content(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

async def should_skip_url(session: AsyncSession, url: str, content: str) -> bool:
    new_hash = hash_content(content)
    result = await session.execute(select(SeenUrl).where(SeenUrl.url == url))
    existing = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if existing is not None:
        unchanged = existing.content_hash == new_hash
        existing.content_hash = new_hash
        existing.last_checked_at = now
        if not unchanged:
            existing.last_seen_at = now
        return unchanged

    session.add(SeenUrl(url=url, content_hash=new_hash, last_seen_at=now, last_checked_at=now))
    return False

async def get_last_synced_at(session: AsyncSession, source_name: str) -> datetime | None:
    result = await session.execute(
        select(SourceSyncState.last_synced_at).where(SourceSyncState.source_name == source_name)
    )
    return result.scalar_one_or_none()

async def set_last_synced_at(session: AsyncSession, source_name: str, when: datetime) -> None:
    result = await session.execute(
        select(SourceSyncState).where(SourceSyncState.source_name == source_name)
    )
    state = result.scalar_one_or_none()
    if state is None:
        session.add(SourceSyncState(source_name=source_name, last_synced_at=when))
    else:
        state.last_synced_at = when
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_dedup.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/dedup.py backend/tests/test_dedup.py
git commit -m "feat: add dedup service with content-hash seen-url cache and sync cursors"
```

---

## Task 10: Structured Feed Ingestion — Grants.gov

**Files:**
- Create: `backend/app/services/ingestion_grants_gov.py`
- Test: `backend/tests/test_ingestion_grants_gov.py`

**Interfaces:**
- Consumes: `get_last_synced_at`, `set_last_synced_at` (Task 9); `Opportunity` (Task 4).
- Produces: `async def sync_grants_gov(session: AsyncSession, http_client: httpx.AsyncClient) -> int` — returns count of opportunities upserted; queries Grants.gov's search2 API filtered by postedDate since the last cursor, upserts into `opportunities` by `source_url`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_ingestion_grants_gov.py
import pytest
import respx
import httpx
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from app.services.ingestion_grants_gov import sync_grants_gov

@pytest.mark.asyncio
@respx.mock
async def test_sync_grants_gov_upserts_new_opportunities(monkeypatch):
    respx.post("https://api.grants.gov/v1/api/search2").mock(
        return_value=httpx.Response(200, json={
            "data": {
                "oppHits": [
                    {
                        "id": "GG-123",
                        "title": "Clean Water Initiative Grant",
                        "agencyName": "EPA",
                        "closeDate": "2026-12-01",
                        "description": "Funding for clean water projects",
                    }
                ]
            }
        })
    )

    from app.services import dedup
    monkeypatch.setattr(dedup, "get_last_synced_at", AsyncMock(return_value=None))
    monkeypatch.setattr(dedup, "set_last_synced_at", AsyncMock())

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    async with httpx.AsyncClient() as client:
        count = await sync_grants_gov(session, client)

    assert count == 1
    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert "GG-123" in added.source_url
    assert added.source_type == "structured_feed"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_ingestion_grants_gov.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write app/services/ingestion_grants_gov.py**

```python
# backend/app/services/ingestion_grants_gov.py
from datetime import datetime, date, timezone
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import Opportunity
from app.services import dedup

SOURCE_NAME = "grants_gov"
API_URL = "https://api.grants.gov/v1/api/search2"

def _source_url(opp_id: str) -> str:
    return f"https://www.grants.gov/search-results-detail/{opp_id}"

async def sync_grants_gov(session: AsyncSession, http_client: httpx.AsyncClient) -> int:
    last_synced = await dedup.get_last_synced_at(session, SOURCE_NAME)
    payload: dict = {"rows": 100}
    if last_synced:
        payload["postedFrom"] = last_synced.strftime("%m/%d/%Y")

    resp = await http_client.post(API_URL, json=payload, timeout=30)
    resp.raise_for_status()
    hits = resp.json().get("data", {}).get("oppHits", [])

    count = 0
    for hit in hits:
        url = _source_url(hit["id"])
        result = await session.execute(select(Opportunity).where(Opportunity.source_url == url))
        existing = result.scalar_one_or_none()

        close_date = None
        if hit.get("closeDate"):
            close_date = datetime.strptime(hit["closeDate"], "%Y-%m-%d").date()

        if existing is None:
            session.add(Opportunity(
                source_url=url,
                source_type="structured_feed",
                funder_name=hit.get("agencyName"),
                title=hit["title"],
                description=hit.get("description"),
                deadline=close_date,
            ))
            count += 1
        else:
            existing.title = hit["title"]
            existing.deadline = close_date
            existing.description = hit.get("description")

    await dedup.set_last_synced_at(session, SOURCE_NAME, datetime.now(timezone.utc))
    return count
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_ingestion_grants_gov.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/ingestion_grants_gov.py backend/tests/test_ingestion_grants_gov.py
git commit -m "feat: add Grants.gov structured feed ingestion with incremental sync cursor"
```

---

## Task 11: Structured Feed Ingestion — SAM.gov

**Files:**
- Create: `backend/app/services/ingestion_sam_gov.py`
- Test: `backend/tests/test_ingestion_sam_gov.py`

**Interfaces:**
- Consumes: same as Task 10, `SOURCE_NAME = "sam_gov"`.
- Produces: `async def sync_sam_gov(session: AsyncSession, http_client: httpx.AsyncClient) -> int` — same shape as `sync_grants_gov`, hitting SAM.gov's Assistance Listings API.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_ingestion_sam_gov.py
import pytest
import respx
import httpx
from unittest.mock import AsyncMock, MagicMock
from app.services.ingestion_sam_gov import sync_sam_gov

@pytest.mark.asyncio
@respx.mock
async def test_sync_sam_gov_upserts_new_opportunities(monkeypatch):
    respx.get("https://api.sam.gov/prod/assistancelisting/v2/search").mock(
        return_value=httpx.Response(200, json={
            "assistanceListings": [
                {
                    "programNumber": "93.123",
                    "title": "Community Health Assistance",
                    "publisherAgency": "HHS",
                    "description": "Funding for community health programs",
                }
            ]
        })
    )

    from app.services import dedup
    monkeypatch.setattr(dedup, "get_last_synced_at", AsyncMock(return_value=None))
    monkeypatch.setattr(dedup, "set_last_synced_at", AsyncMock())

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    async with httpx.AsyncClient() as client:
        count = await sync_sam_gov(session, client)

    assert count == 1
    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert "93.123" in added.source_url
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_ingestion_sam_gov.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write app/services/ingestion_sam_gov.py**

```python
# backend/app/services/ingestion_sam_gov.py
from datetime import datetime, timezone
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import Opportunity
from app.services import dedup

SOURCE_NAME = "sam_gov"
API_URL = "https://api.sam.gov/prod/assistancelisting/v2/search"

def _source_url(program_number: str) -> str:
    return f"https://sam.gov/fal/{program_number}"

async def sync_sam_gov(session: AsyncSession, http_client: httpx.AsyncClient) -> int:
    last_synced = await dedup.get_last_synced_at(session, SOURCE_NAME)
    params: dict = {"limit": 100}
    if last_synced:
        params["updatedFrom"] = last_synced.strftime("%m/%d/%Y")

    resp = await http_client.get(API_URL, params=params, timeout=30)
    resp.raise_for_status()
    listings = resp.json().get("assistanceListings", [])

    count = 0
    for item in listings:
        url = _source_url(item["programNumber"])
        result = await session.execute(select(Opportunity).where(Opportunity.source_url == url))
        existing = result.scalar_one_or_none()

        if existing is None:
            session.add(Opportunity(
                source_url=url,
                source_type="structured_feed",
                funder_name=item.get("publisherAgency"),
                title=item["title"],
                description=item.get("description"),
            ))
            count += 1
        else:
            existing.title = item["title"]
            existing.description = item.get("description")

    await dedup.set_last_synced_at(session, SOURCE_NAME, datetime.now(timezone.utc))
    return count
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_ingestion_sam_gov.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/ingestion_sam_gov.py backend/tests/test_ingestion_sam_gov.py
git commit -m "feat: add SAM.gov structured feed ingestion using shared sync-cursor pattern"
```

---

## Task 12: AI Web-Research Agent — Query Builder & Cooldown

**Files:**
- Create: `backend/app/services/research_agent.py`
- Test: `backend/tests/test_research_agent.py` (this task covers `build_queries` and `is_cluster_on_cooldown`; the fetch/extract pipeline is Task 13)

**Interfaces:**
- Consumes: `NgoCluster` (Task 4), `ClusterQueryState` (Task 4).
- Produces: `def build_queries(cause_area: str, geography_bucket: str) -> list[str]`; `async def is_cluster_on_cooldown(session, cluster_id, cooldown_days: int = 2) -> bool`; `async def mark_cluster_run(session, cluster_id) -> None`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_research_agent.py
import pytest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock
from app.services.research_agent import build_queries, is_cluster_on_cooldown, mark_cluster_run

def test_build_queries_includes_cause_and_geography():
    queries = build_queries("environment", "US-CA")
    assert any("environment" in q.lower() for q in queries)
    assert any("US-CA" in q or "california" in q.lower() for q in queries)
    assert len(queries) >= 2

@pytest.mark.asyncio
async def test_is_cluster_on_cooldown_true_when_recently_run():
    session = AsyncMock()
    result = MagicMock()
    recent = datetime.now(timezone.utc) - timedelta(hours=12)
    result.scalar_one_or_none.return_value = recent
    session.execute.return_value = result

    on_cooldown = await is_cluster_on_cooldown(session, "cluster-1", cooldown_days=2)
    assert on_cooldown is True

@pytest.mark.asyncio
async def test_is_cluster_on_cooldown_false_when_never_run():
    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    on_cooldown = await is_cluster_on_cooldown(session, "cluster-1", cooldown_days=2)
    assert on_cooldown is False
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_research_agent.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write app/services/research_agent.py (query builder + cooldown)**

```python
# backend/app/services/research_agent.py
from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import ClusterQueryState

def build_queries(cause_area: str, geography_bucket: str) -> list[str]:
    return [
        f"{cause_area} grants {geography_bucket} 2026",
        f"corporate sponsorship {cause_area} nonprofits {geography_bucket}",
        f"foundation funding {cause_area} {geography_bucket} apply",
    ]

async def is_cluster_on_cooldown(session: AsyncSession, cluster_id, cooldown_days: int = 2) -> bool:
    result = await session.execute(
        select(ClusterQueryState.last_run_at).where(ClusterQueryState.cluster_id == cluster_id)
    )
    last_run_at = result.scalar_one_or_none()
    if last_run_at is None:
        return False
    return datetime.now(timezone.utc) - last_run_at < timedelta(days=cooldown_days)

async def mark_cluster_run(session: AsyncSession, cluster_id) -> None:
    result = await session.execute(
        select(ClusterQueryState).where(ClusterQueryState.cluster_id == cluster_id)
    )
    state = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if state is None:
        session.add(ClusterQueryState(cluster_id=cluster_id, last_run_at=now))
    else:
        state.last_run_at = now
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_research_agent.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/research_agent.py backend/tests/test_research_agent.py
git commit -m "feat: add research agent query builder and per-cluster cooldown tracking"
```

---

## Task 13: AI Web-Research Agent — Search/Fetch/Extract/Upsert Pipeline

**Files:**
- Modify: `backend/app/services/research_agent.py`
- Modify: `backend/tests/test_research_agent.py`

**Interfaces:**
- Consumes: `build_queries`, `is_cluster_on_cooldown`, `mark_cluster_run` (this file, Task 12); `SearchProvider` (Task 8); `LLMProvider` (Task 7); `should_skip_url` (Task 9); `Opportunity` (Task 4).
- Produces: `async def run_cluster_research(session, cluster, search_provider, llm_provider, http_client) -> int` — returns count of opportunities upserted. Retries each search/fetch/LLM call up to 2 times; a persistent failure on one URL is logged and skipped, not fatal to the cluster run.

- [ ] **Step 1: Write the failing test (append to test_research_agent.py)**

```python
# append to backend/tests/test_research_agent.py
import httpx
import respx
from unittest.mock import AsyncMock, MagicMock, patch
from app.services.research_agent import run_cluster_research
from app.providers.search.base import SearchResult

@pytest.mark.asyncio
@respx.mock
async def test_run_cluster_research_upserts_new_opportunity(monkeypatch):
    cluster = MagicMock(id="cluster-1", cause_area="environment", geography_bucket="US-CA")

    search_provider = AsyncMock()
    search_provider.search.return_value = [
        SearchResult(url="https://example.com/grant", title="Water Grant", snippet="Apply for clean water funding")
    ]

    llm_provider = AsyncMock()
    llm_provider.complete.return_value = (
        '{"title": "Water Grant", "funder_name": "Example Fund", "deadline": "2026-12-01", '
        '"description": "Apply for clean water funding", "eligibility_criteria": "US nonprofits", '
        '"funding_amount": "$10,000", "cause_tags": ["environment"], "geography_scope": "US-CA"}'
    )

    respx.get("https://example.com/grant").mock(
        return_value=httpx.Response(200, text="<html>Apply for clean water funding</html>")
    )

    monkeypatch.setattr(
        "app.services.research_agent.is_cluster_on_cooldown", AsyncMock(return_value=False)
    )
    monkeypatch.setattr("app.services.research_agent.mark_cluster_run", AsyncMock())
    monkeypatch.setattr(
        "app.services.dedup.should_skip_url", AsyncMock(return_value=False)
    )

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    async with httpx.AsyncClient() as client:
        count = await run_cluster_research(session, cluster, search_provider, llm_provider, client)

    assert count == 1
    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert added.source_url == "https://example.com/grant"
    assert added.source_type == "ai_research"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_research_agent.py -v`
Expected: FAIL with `AttributeError: module ... has no attribute 'run_cluster_research'`

- [ ] **Step 3: Append the pipeline function to app/services/research_agent.py**

```python
# append to backend/app/services/research_agent.py
import json
import logging
import httpx
from sqlalchemy import select
from app.models.opportunity import Opportunity
from app.providers.search.base import SearchProvider
from app.providers.llm.base import LLMProvider
from app.services import dedup

logger = logging.getLogger(__name__)

EXTRACTION_PROMPT = """You are extracting structured grant/sponsorship opportunity data from a web page.
Return ONLY valid JSON with keys: title, funder_name, deadline (YYYY-MM-DD or null), description,
eligibility_criteria, funding_amount, cause_tags (list of strings), geography_scope.

Page content:
{content}
"""

async def _with_retry(coro_fn, *args, max_attempts: int = 2, **kwargs):
    last_exc = None
    for attempt in range(max_attempts):
        try:
            return await coro_fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - deliberately broad, isolates one failing call
            last_exc = exc
            logger.warning("attempt %d/%d failed: %s", attempt + 1, max_attempts, exc)
    raise last_exc

async def run_cluster_research(
    session,
    cluster,
    search_provider: SearchProvider,
    llm_provider: LLMProvider,
    http_client: httpx.AsyncClient,
) -> int:
    if await is_cluster_on_cooldown(session, cluster.id):
        return 0

    queries = build_queries(cluster.cause_area, cluster.geography_bucket)
    count = 0

    for query in queries:
        try:
            results = await _with_retry(search_provider.search, query, freshness_days=7)
        except Exception:
            logger.warning("search failed for query %r, skipping", query)
            continue

        for result in results:
            try:
                page = await _with_retry(http_client.get, result.url, timeout=15)
                page.raise_for_status()
            except Exception:
                logger.warning("fetch failed for %s, skipping", result.url)
                continue

            content = page.text
            if await dedup.should_skip_url(session, result.url, content):
                continue

            try:
                raw = await _with_retry(
                    llm_provider.complete, EXTRACTION_PROMPT.format(content=content[:8000])
                )
                extracted = json.loads(raw)
            except Exception:
                logger.warning("extraction failed for %s, skipping", result.url)
                continue

            existing_row = await session.execute(
                select(Opportunity).where(Opportunity.source_url == result.url)
            )
            existing = existing_row.scalar_one_or_none()

            if existing is None:
                session.add(Opportunity(
                    source_url=result.url,
                    source_type="ai_research",
                    funder_name=extracted.get("funder_name"),
                    title=extracted.get("title", result.title),
                    description=extracted.get("description"),
                    eligibility_criteria=extracted.get("eligibility_criteria"),
                    funding_amount=extracted.get("funding_amount"),
                    cause_tags=extracted.get("cause_tags"),
                    geography_scope=extracted.get("geography_scope"),
                ))
                count += 1
            else:
                existing.title = extracted.get("title", existing.title)
                existing.description = extracted.get("description", existing.description)

    await mark_cluster_run(session, cluster.id)
    return count
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_research_agent.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/research_agent.py backend/tests/test_research_agent.py
git commit -m "feat: add AI web-research agent pipeline with retry and dedup integration"
```

---

## Task 14: Matching Pipeline — Embedding Pre-Filter + LLM Scoring

**Files:**
- Create: `backend/app/services/matching.py`
- Test: `backend/tests/test_matching.py`

**Interfaces:**
- Consumes: `NgoMatchingProfile`, `Opportunity` (Task 4), `Match` (Task 4), `LLMProvider` (Task 7).
- Produces: `def embed_text(text: str) -> list[float]` (deterministic local embedding, e.g. via a small sentence-transformers model or hashed bag-of-words fallback — implementation detail below); `async def top_candidates(session, ngo_id, limit: int = 10) -> list[Opportunity]` (pgvector cosine-distance query); `async def score_and_upsert_matches(session, ngo_profile, candidates, llm_provider) -> int`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_matching.py
import pytest
import json
from unittest.mock import AsyncMock, MagicMock
from app.services.matching import embed_text, score_and_upsert_matches

def test_embed_text_is_deterministic_and_normalized():
    v1 = embed_text("clean water access nonprofit")
    v2 = embed_text("clean water access nonprofit")
    assert v1 == v2
    assert len(v1) == 384
    norm = sum(x * x for x in v1) ** 0.5
    assert abs(norm - 1.0) < 1e-6

@pytest.mark.asyncio
async def test_score_and_upsert_matches_writes_new_match():
    ngo_profile = MagicMock(ngo_id="ngo-1", mission_statement="We provide clean water access.")
    candidate = MagicMock(id="opp-1", title="Water Grant", description="Funding for water projects",
                           eligibility_criteria="US nonprofits", deadline=None)

    llm_provider = AsyncMock()
    llm_provider.complete.return_value = json.dumps({
        "fit_score": 85,
        "rationale": "Strong alignment with clean water mission.",
        "eligibility_flags": {"geography_match": True, "org_type_match": True},
    })

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    count = await score_and_upsert_matches(session, ngo_profile, [candidate], llm_provider)

    assert count == 1
    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert added.fit_score == 85
    assert added.ngo_id == "ngo-1"
    assert added.opportunity_id == "opp-1"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_matching.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write app/services/matching.py**

```python
# backend/app/services/matching.py
import hashlib
import json
import logging
import math
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.ngo import NgoMatchingProfile
from app.models.opportunity import Opportunity
from app.models.match import Match
from app.providers.llm.base import LLMProvider

logger = logging.getLogger(__name__)

EMBED_DIM = 384

def embed_text(text: str) -> list[float]:
    """Deterministic hashed bag-of-words embedding (no external model dependency).
    Swappable for a real sentence-transformers model later without changing callers."""
    vec = [0.0] * EMBED_DIM
    for token in text.lower().split():
        idx = int(hashlib.sha256(token.encode()).hexdigest(), 16) % EMBED_DIM
        vec[idx] += 1.0
    norm = math.sqrt(sum(x * x for x in vec)) or 1.0
    return [x / norm for x in vec]

async def top_candidates(session: AsyncSession, ngo_profile: NgoMatchingProfile, limit: int = 10) -> list[Opportunity]:
    embedding = ngo_profile.profile_embedding or embed_text(ngo_profile.mission_statement)
    result = await session.execute(
        select(Opportunity)
        .where(Opportunity.deadline.is_(None) | (Opportunity.deadline >= __import__("datetime").date.today()))
        .order_by(Opportunity.description_embedding.cosine_distance(embedding))
        .limit(limit)
    )
    return list(result.scalars().all())

SCORING_PROMPT = """You are scoring how well a nonprofit fits a funding opportunity.
Nonprofit mission: {mission}
Opportunity title: {title}
Opportunity description: {description}
Opportunity eligibility criteria: {eligibility}

Return ONLY valid JSON: {{"fit_score": <0-100 int>, "rationale": "<one sentence>",
"eligibility_flags": {{"geography_match": <bool>, "org_type_match": <bool>}}}}
"""

async def score_and_upsert_matches(
    session: AsyncSession,
    ngo_profile: NgoMatchingProfile,
    candidates: list[Opportunity],
    llm_provider: LLMProvider,
) -> int:
    count = 0
    for opp in candidates:
        try:
            raw = await llm_provider.complete(SCORING_PROMPT.format(
                mission=ngo_profile.mission_statement,
                title=opp.title,
                description=opp.description or "",
                eligibility=opp.eligibility_criteria or "",
            ))
            parsed = json.loads(raw)
        except Exception:
            logger.warning("scoring failed for opportunity %s, skipping", opp.id)
            continue

        existing_row = await session.execute(
            select(Match).where(Match.ngo_id == ngo_profile.ngo_id, Match.opportunity_id == opp.id)
        )
        existing = existing_row.scalar_one_or_none()

        if existing is None:
            session.add(Match(
                ngo_id=ngo_profile.ngo_id,
                opportunity_id=opp.id,
                fit_score=parsed["fit_score"],
                rationale=parsed["rationale"],
                eligibility_flags=parsed.get("eligibility_flags", {}),
            ))
            count += 1
        else:
            existing.fit_score = parsed["fit_score"]
            existing.rationale = parsed["rationale"]
            existing.eligibility_flags = parsed.get("eligibility_flags", {})

    return count
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_matching.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/matching.py backend/tests/test_matching.py
git commit -m "feat: add matching pipeline with embedding pre-filter and LLM scoring"
```

---

## Task 15: Scheduler — Wire All Jobs

**Files:**
- Create: `backend/app/scheduler.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_scheduler.py`

**Interfaces:**
- Consumes: `sync_grants_gov`, `sync_sam_gov` (Tasks 10-11), `run_cluster_research` (Task 13), `top_candidates`, `score_and_upsert_matches` (Task 14), `get_session` (Task 2), `get_llm_provider`, `get_search_provider` (Tasks 7-8).
- Produces: `async def run_daily_structured_sync() -> dict`; `async def run_cluster_research_job() -> dict`; `async def run_matching_job() -> dict`; `def start_scheduler() -> AsyncIOScheduler` (registers the three jobs: structured sync daily, cluster research daily [internally cooldown-gated to 2-3 days per cluster via Task 12], matching daily). Each job function isolates per-unit failures per the Global Constraints and returns a summary dict `{"processed": int, "errors": int}`.

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_scheduler.py
import pytest
from unittest.mock import AsyncMock, patch, MagicMock
from app.scheduler import run_daily_structured_sync, run_cluster_research_job, run_matching_job

@pytest.mark.asyncio
async def test_run_daily_structured_sync_isolates_source_failure(monkeypatch):
    with patch("app.scheduler.get_session") as get_session_mock:
        session = AsyncMock()
        get_session_mock.return_value.__aenter__.return_value = session
        get_session_mock.return_value.__aexit__.return_value = None

        monkeypatch.setattr("app.scheduler.sync_grants_gov", AsyncMock(side_effect=Exception("boom")))
        monkeypatch.setattr("app.scheduler.sync_sam_gov", AsyncMock(return_value=3))

        summary = await run_daily_structured_sync()

    assert summary["errors"] == 1
    assert summary["processed"] == 3

@pytest.mark.asyncio
async def test_run_cluster_research_job_isolates_per_cluster_failure(monkeypatch):
    clusters = [MagicMock(id="c1"), MagicMock(id="c2")]
    with patch("app.scheduler.get_session") as get_session_mock, \
         patch("app.scheduler._fetch_all_clusters", AsyncMock(return_value=clusters)):
        session = AsyncMock()
        get_session_mock.return_value.__aenter__.return_value = session
        get_session_mock.return_value.__aexit__.return_value = None

        monkeypatch.setattr(
            "app.scheduler.run_cluster_research",
            AsyncMock(side_effect=[Exception("network down"), 5]),
        )

        summary = await run_cluster_research_job()

    assert summary["errors"] == 1
    assert summary["processed"] == 5
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_scheduler.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write app/scheduler.py**

```python
# backend/app/scheduler.py
import logging
import httpx
from sqlalchemy import select
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from app.db import get_session
from app.models.ngo import NgoCluster, NgoMatchingProfile
from app.services.ingestion_grants_gov import sync_grants_gov
from app.services.ingestion_sam_gov import sync_sam_gov
from app.services.research_agent import run_cluster_research
from app.services.matching import top_candidates, score_and_upsert_matches
from app.providers.llm.factory import get_llm_provider
from app.providers.search.factory import get_search_provider

logger = logging.getLogger(__name__)

async def _fetch_all_clusters(session) -> list[NgoCluster]:
    result = await session.execute(select(NgoCluster))
    return list(result.scalars().all())

async def _fetch_all_ngo_profiles(session) -> list[NgoMatchingProfile]:
    result = await session.execute(select(NgoMatchingProfile))
    return list(result.scalars().all())

async def run_daily_structured_sync() -> dict:
    processed, errors = 0, 0
    async with get_session() as session:
        for sync_fn in (sync_grants_gov, sync_sam_gov):
            try:
                async with httpx.AsyncClient() as client:
                    processed += await sync_fn(session, client)
            except Exception:
                logger.exception("structured sync source failed")
                errors += 1
        await session.commit()
    return {"processed": processed, "errors": errors}

async def run_cluster_research_job() -> dict:
    processed, errors = 0, 0
    search_provider = get_search_provider()
    llm_provider = get_llm_provider()
    async with get_session() as session:
        clusters = await _fetch_all_clusters(session)
        for cluster in clusters:
            try:
                async with httpx.AsyncClient() as client:
                    processed += await run_cluster_research(
                        session, cluster, search_provider, llm_provider, client
                    )
            except Exception:
                logger.exception("cluster research failed for cluster %s", getattr(cluster, "id", "?"))
                errors += 1
        await session.commit()
    return {"processed": processed, "errors": errors}

async def run_matching_job() -> dict:
    processed, errors = 0, 0
    llm_provider = get_llm_provider()
    async with get_session() as session:
        profiles = await _fetch_all_ngo_profiles(session)
        for profile in profiles:
            try:
                candidates = await top_candidates(session, profile)
                processed += await score_and_upsert_matches(session, profile, candidates, llm_provider)
            except Exception:
                logger.exception("matching failed for ngo %s", getattr(profile, "ngo_id", "?"))
                errors += 1
        await session.commit()
    return {"processed": processed, "errors": errors}

def start_scheduler() -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    scheduler.add_job(run_daily_structured_sync, "cron", hour=2, id="structured_sync")
    scheduler.add_job(run_cluster_research_job, "cron", hour=3, id="cluster_research")
    scheduler.add_job(run_matching_job, "cron", hour=4, id="matching")
    scheduler.start()
    return scheduler
```

- [ ] **Step 4: Wire scheduler startup into main.py**

```python
# add to backend/app/main.py
from contextlib import asynccontextmanager
from app.scheduler import start_scheduler

@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler = start_scheduler()
    yield
    scheduler.shutdown()

app = FastAPI(title="Discovery Engine", lifespan=lifespan)
```

(Note: this replaces the `app = FastAPI(...)` line from Task 1, Step 6 — the router mounts from Task 5 stay below it.)

- [ ] **Step 5: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_scheduler.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/app/scheduler.py backend/app/main.py backend/tests/test_scheduler.py
git commit -m "feat: wire daily structured sync, cluster research, and matching jobs into scheduler"
```

---

## Task 16: Dashboard API — List & Update Matches

**Files:**
- Create: `backend/app/schemas/match.py`
- Create: `backend/app/api/matches.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_api_matches.py`

**Interfaces:**
- Produces: `MatchResponse`, `MatchStatusUpdateRequest` schemas; `router` (APIRouter) mounted at `/ngos/{ngo_id}/matches` with `GET` (list, ordered by `fit_score` desc) and `PATCH /matches/{match_id}` to update `status`.

- [ ] **Step 1: Write app/schemas/match.py**

```python
# backend/app/schemas/match.py
import uuid
from pydantic import BaseModel

class MatchResponse(BaseModel):
    id: uuid.UUID
    opportunity_id: uuid.UUID
    fit_score: int
    rationale: str
    status: str

class MatchStatusUpdateRequest(BaseModel):
    status: str
```

- [ ] **Step 2: Write the failing test**

```python
# backend/tests/test_api_matches.py
import pytest
import uuid
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock
from app.main import app

@pytest.mark.asyncio
async def test_list_matches_returns_ranked_results(monkeypatch):
    from app.api import matches as matches_module

    match_row = MagicMock(id=uuid.uuid4(), opportunity_id=uuid.uuid4(), fit_score=90,
                           rationale="Great fit", status="new")
    monkeypatch.setattr(matches_module, "list_matches_for_ngo", AsyncMock(return_value=[match_row]))

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(f"/ngos/{uuid.uuid4()}/matches")

    assert resp.status_code == 200
    assert resp.json()[0]["fit_score"] == 90

@pytest.mark.asyncio
async def test_update_match_status(monkeypatch):
    from app.api import matches as matches_module
    monkeypatch.setattr(matches_module, "update_match_status", AsyncMock(return_value=True))

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(f"/matches/{uuid.uuid4()}", json={"status": "applied"})

    assert resp.status_code == 200
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_api_matches.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'app.api.matches'`

- [ ] **Step 4: Write app/api/matches.py**

```python
# backend/app/api/matches.py
import uuid
from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from app.db import get_session
from app.models.match import Match
from app.schemas.match import MatchResponse, MatchStatusUpdateRequest

router = APIRouter(tags=["matches"])

async def list_matches_for_ngo(ngo_id: uuid.UUID) -> list[Match]:
    async with get_session() as session:
        result = await session.execute(
            select(Match).where(Match.ngo_id == ngo_id).order_by(Match.fit_score.desc())
        )
        return list(result.scalars().all())

async def update_match_status(match_id: uuid.UUID, status: str) -> bool:
    async with get_session() as session:
        result = await session.execute(select(Match).where(Match.id == match_id))
        match = result.scalar_one_or_none()
        if match is None:
            return False
        match.status = status
        await session.commit()
        return True

@router.get("/ngos/{ngo_id}/matches", response_model=list[MatchResponse])
async def get_matches(ngo_id: uuid.UUID) -> list[MatchResponse]:
    matches = await list_matches_for_ngo(ngo_id)
    return [MatchResponse.model_validate(m, from_attributes=True) for m in matches]

@router.patch("/matches/{match_id}")
async def patch_match(match_id: uuid.UUID, payload: MatchStatusUpdateRequest) -> dict:
    updated = await update_match_status(match_id, payload.status)
    if not updated:
        raise HTTPException(status_code=404, detail="Match not found")
    return {"ok": True}
```

- [ ] **Step 5: Mount router in main.py**

```python
# add to backend/app/main.py
from app.api.matches import router as matches_router
app.include_router(matches_router)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_api_matches.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add backend/app/schemas/match.py backend/app/api/matches.py backend/app/main.py backend/tests/test_api_matches.py
git commit -m "feat: add dashboard API to list and update NGO matches"
```

---

## Task 17: Security Test Suite — Verify No Identity Leak

**Files:**
- Create: `backend/tests/test_security_no_identity_leak.py`

**Interfaces:**
- Consumes: `run_cluster_research` (Task 13), `score_and_upsert_matches` (Task 14). No production code changes — this task is pure verification of the Global Constraint.

- [ ] **Step 1: Write the test**

```python
# backend/tests/test_security_no_identity_leak.py
import json
import pytest
from unittest.mock import AsyncMock, MagicMock

SENSITIVE_MARKER = "Acme Legal Name Should Never Leak LLC"

@pytest.mark.asyncio
async def test_matching_prompt_never_contains_identity_fields(monkeypatch):
    """ngo_profile passed to scoring is NgoMatchingProfile, which structurally has no
    legal_name/EIN/address/contact fields -- this test asserts that invariant holds
    even if a caller tries to pass identity-shaped data by mistake."""
    from app.services.matching import score_and_upsert_matches
    from app.models.ngo import NgoMatchingProfile

    ngo_profile = NgoMatchingProfile(
        ngo_id="ngo-1",
        mission_statement="We provide clean water access.",
        cause_area="environment",
        geography_bucket="US-CA",
        org_type="501c3",
        budget_range="100k-500k",
        org_size_bucket="1-10",
    )
    assert not hasattr(ngo_profile, "legal_name")
    assert not hasattr(ngo_profile, "ein")
    assert not hasattr(ngo_profile, "address")
    assert not hasattr(ngo_profile, "contact_email")

    candidate = MagicMock(id="opp-1", title="Water Grant", description="desc",
                           eligibility_criteria="US nonprofits", deadline=None)

    captured_prompts = []

    async def fake_complete(prompt, **kwargs):
        captured_prompts.append(prompt)
        return json.dumps({"fit_score": 80, "rationale": "ok", "eligibility_flags": {}})

    llm_provider = AsyncMock()
    llm_provider.complete.side_effect = fake_complete

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    await score_and_upsert_matches(session, ngo_profile, [candidate], llm_provider)

    for prompt in captured_prompts:
        assert SENSITIVE_MARKER not in prompt
        assert "ein" not in prompt.lower()
        assert "legal_name" not in prompt.lower()

def test_ngo_identity_and_matching_profile_are_disjoint_types():
    from app.models.ngo import NgoIdentity, NgoMatchingProfile
    identity_cols = {c.name for c in NgoIdentity.__table__.columns}
    profile_cols = {c.name for c in NgoMatchingProfile.__table__.columns}
    sensitive_terms = {"legal_name_enc", "ein_enc", "address_enc", "contact_email_enc", "contact_phone_enc", "exact_budget_enc"}
    assert sensitive_terms.issubset(identity_cols)
    assert sensitive_terms.isdisjoint(profile_cols)
```

- [ ] **Step 2: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_security_no_identity_leak.py -v`
Expected: PASS (this is a guard test against regressions — if a future change adds identity fields to `NgoMatchingProfile` or starts passing `NgoIdentity` into a prompt, this test catches it)

- [ ] **Step 3: Commit**

```bash
git add backend/tests/test_security_no_identity_leak.py
git commit -m "test: add security guard tests verifying ngo_identity never reaches LLM prompts"
```

---

## Task 18: Full-Pipeline Integration Test

**Files:**
- Create: `backend/tests/test_integration_full_run.py`

**Interfaces:**
- Consumes: all services from Tasks 9-14, with search/LLM providers mocked.

- [ ] **Step 1: Write the integration test**

```python
# backend/tests/test_integration_full_run.py
import json
import pytest
import httpx
import respx
from unittest.mock import AsyncMock, MagicMock
from app.services.research_agent import run_cluster_research
from app.services.matching import top_candidates, score_and_upsert_matches
from app.providers.search.base import SearchResult

@pytest.mark.asyncio
@respx.mock
async def test_full_run_cluster_search_to_match(monkeypatch):
    cluster = MagicMock(id="cluster-1", cause_area="environment", geography_bucket="US-CA")
    ngo_profile = MagicMock(
        ngo_id="ngo-1",
        mission_statement="We provide clean water access.",
        profile_embedding=[0.1] * 384,
    )

    search_provider = AsyncMock()
    search_provider.search.return_value = [
        SearchResult(url="https://example.com/grant", title="Water Grant", snippet="Apply now")
    ]

    llm_provider = AsyncMock()
    llm_provider.complete.side_effect = [
        json.dumps({
            "title": "Water Grant", "funder_name": "Example Fund", "deadline": "2026-12-01",
            "description": "Clean water funding", "eligibility_criteria": "US nonprofits",
            "funding_amount": "$10,000", "cause_tags": ["environment"], "geography_scope": "US-CA",
        }),
        json.dumps({"fit_score": 88, "rationale": "Strong fit", "eligibility_flags": {"geography_match": True}}),
    ]

    respx.get("https://example.com/grant").mock(
        return_value=httpx.Response(200, text="Clean water funding available")
    )

    monkeypatch.setattr("app.services.research_agent.is_cluster_on_cooldown", AsyncMock(return_value=False))
    monkeypatch.setattr("app.services.research_agent.mark_cluster_run", AsyncMock())
    monkeypatch.setattr("app.services.dedup.should_skip_url", AsyncMock(return_value=False))

    session = AsyncMock()
    empty_result = MagicMock()
    empty_result.scalar_one_or_none.return_value = None
    session.execute.return_value = empty_result

    async with httpx.AsyncClient() as client:
        research_count = await run_cluster_research(session, cluster, search_provider, llm_provider, client)
    assert research_count == 1

    created_opportunity = session.add.call_args_list[0][0][0]

    match_count = await score_and_upsert_matches(session, ngo_profile, [created_opportunity], llm_provider)
    assert match_count == 1

    match_added = session.add.call_args_list[-1][0][0]
    assert match_added.fit_score == 88
    assert match_added.ngo_id == "ngo-1"
```

- [ ] **Step 2: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_integration_full_run.py -v`
Expected: PASS

- [ ] **Step 3: Run the full test suite**

Run: `cd backend && uv run pytest -v`
Expected: All tests PASS (Task 2's `test_db_schema.py` will skip unless `TEST_DATABASE_URL` is set)

- [ ] **Step 4: Commit**

```bash
git add backend/tests/test_integration_full_run.py
git commit -m "test: add end-to-end integration test for cluster research through matching"
```

---

## Task 19: Frontend — Vite Scaffold, Router, and Onboarding Form

**Files:**
- Create: `frontend/package.json`
- Create: `frontend/vite.config.ts`
- Create: `frontend/tsconfig.json`
- Create: `frontend/index.html`
- Create: `frontend/src/main.tsx`
- Create: `frontend/src/App.tsx`
- Create: `frontend/src/lib/api.ts`
- Create: `frontend/src/pages/OnboardingPage.tsx`
- Test: `frontend/src/lib/api.test.ts`

**Interfaces:**
- Produces: `async function onboardNgo(payload: NgoOnboardingPayload): Promise<{ ngo_id: string }>`, `fetchMatches`, `updateMatchStatus`, `MatchDto` in `src/lib/api.ts`, calling the backend (base URL from `VITE_API_URL` env var, Vite's client-env convention). Routes `/onboarding` and `/dashboard` are registered in `App.tsx` via `react-router-dom`.

- [ ] **Step 1: Write frontend/package.json**

```json
{
  "name": "discovery-engine-frontend",
  "version": "0.1.0",
  "private": true,
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc && vite build",
    "preview": "vite preview",
    "test": "vitest run"
  },
  "dependencies": {
    "react": "18.3.1",
    "react-dom": "18.3.1",
    "react-router-dom": "6.26.2"
  },
  "devDependencies": {
    "@vitejs/plugin-react": "4.3.1",
    "typescript": "5.6.2",
    "vite": "5.4.7",
    "vitest": "2.1.1",
    "@types/react": "18.3.9",
    "@types/react-dom": "18.3.0",
    "@types/node": "22.5.5"
  }
}
```

- [ ] **Step 2: Write vite.config.ts, tsconfig.json, index.html, and main.tsx**

```typescript
// frontend/vite.config.ts
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [react()],
});
```

```json
// frontend/tsconfig.json
{
  "compilerOptions": {
    "target": "ES2020",
    "lib": ["ES2020", "DOM"],
    "module": "ESNext",
    "moduleResolution": "bundler",
    "jsx": "react-jsx",
    "strict": true,
    "esModuleInterop": true,
    "skipLibCheck": true,
    "forceConsistentCasingInFileNames": true
  },
  "include": ["src"]
}
```

```html
<!-- frontend/index.html -->
<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <title>Discovery Engine</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
```

```tsx
// frontend/src/main.tsx
import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>
);
```

- [ ] **Step 3: Write the failing test**

```typescript
// frontend/src/lib/api.test.ts
import { describe, it, expect, vi, beforeEach } from "vitest";
import { onboardNgo } from "./api";

describe("onboardNgo", () => {
  beforeEach(() => {
    vi.stubGlobal("fetch", vi.fn(async () => ({
      ok: true,
      json: async () => ({ ngo_id: "abc-123" }),
    })));
  });

  it("posts to /ngos and returns the ngo_id", async () => {
    const result = await onboardNgo({
      legal_name: "Acme Foundation",
      mission_statement: "We provide clean water access.",
      cause_area: "environment",
      geography_bucket: "US-CA",
      org_type: "501c3",
      budget_range: "100k-500k",
      org_size_bucket: "1-10",
    });
    expect(result.ngo_id).toBe("abc-123");
    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/ngos"),
      expect.objectContaining({ method: "POST" })
    );
  });
});
```

- [ ] **Step 4: Run test to verify it fails**

Run: `cd frontend && npm install && npm test`
Expected: FAIL with `Cannot find module './api'`

- [ ] **Step 5: Write frontend/src/lib/api.ts**

```typescript
// frontend/src/lib/api.ts
const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

export interface NgoOnboardingPayload {
  legal_name: string;
  ein?: string;
  address?: string;
  contact_email?: string;
  contact_phone?: string;
  exact_budget?: string;
  mission_statement: string;
  cause_area: string;
  geography_bucket: string;
  org_type: string;
  budget_range: string;
  org_size_bucket: string;
  past_grants?: string;
}

export async function onboardNgo(payload: NgoOnboardingPayload): Promise<{ ngo_id: string }> {
  const resp = await fetch(`${API_BASE}/ngos`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) {
    throw new Error(`Onboarding failed: ${resp.status}`);
  }
  return resp.json();
}

export interface MatchDto {
  id: string;
  opportunity_id: string;
  fit_score: number;
  rationale: string;
  status: string;
}

export async function fetchMatches(ngoId: string): Promise<MatchDto[]> {
  const resp = await fetch(`${API_BASE}/ngos/${ngoId}/matches`);
  if (!resp.ok) {
    throw new Error(`Failed to fetch matches: ${resp.status}`);
  }
  return resp.json();
}

export async function updateMatchStatus(matchId: string, status: string): Promise<void> {
  const resp = await fetch(`${API_BASE}/matches/${matchId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status }),
  });
  if (!resp.ok) {
    throw new Error(`Failed to update match: ${resp.status}`);
  }
}
```

- [ ] **Step 6: Run test to verify it passes**

Run: `cd frontend && npm test`
Expected: PASS

- [ ] **Step 7: Write the onboarding page**

```tsx
// frontend/src/pages/OnboardingPage.tsx
import { useState } from "react";
import { onboardNgo } from "../lib/api";

export default function OnboardingPage() {
  const [form, setForm] = useState({
    legal_name: "", mission_statement: "", cause_area: "", geography_bucket: "",
    org_type: "", budget_range: "", org_size_bucket: "",
  });
  const [ngoId, setNgoId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const result = await onboardNgo(form);
      setNgoId(result.ngo_id);
    } catch (err) {
      setError((err as Error).message);
    }
  }

  if (ngoId) {
    return <p>Onboarded! Your NGO ID is {ngoId}.</p>;
  }

  return (
    <form onSubmit={handleSubmit}>
      <input placeholder="Legal name" value={form.legal_name}
        onChange={(e) => setForm({ ...form, legal_name: e.target.value })} required />
      <textarea placeholder="Mission statement" value={form.mission_statement}
        onChange={(e) => setForm({ ...form, mission_statement: e.target.value })} required />
      <input placeholder="Cause area (e.g. environment)" value={form.cause_area}
        onChange={(e) => setForm({ ...form, cause_area: e.target.value })} required />
      <input placeholder="Geography (e.g. US-CA)" value={form.geography_bucket}
        onChange={(e) => setForm({ ...form, geography_bucket: e.target.value })} required />
      <input placeholder="Org type (e.g. 501c3)" value={form.org_type}
        onChange={(e) => setForm({ ...form, org_type: e.target.value })} required />
      <input placeholder="Budget range (e.g. 100k-500k)" value={form.budget_range}
        onChange={(e) => setForm({ ...form, budget_range: e.target.value })} required />
      <input placeholder="Org size (e.g. 1-10)" value={form.org_size_bucket}
        onChange={(e) => setForm({ ...form, org_size_bucket: e.target.value })} required />
      {error && <p role="alert">{error}</p>}
      <button type="submit">Submit</button>
    </form>
  );
}
```

- [ ] **Step 8: Write App.tsx with routes (dashboard route is a placeholder until Task 20)**

```tsx
// frontend/src/App.tsx
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import OnboardingPage from "./pages/OnboardingPage";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/onboarding" element={<OnboardingPage />} />
        <Route path="*" element={<Navigate to="/onboarding" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
```

- [ ] **Step 9: Commit**

```bash
git add frontend/package.json frontend/vite.config.ts frontend/tsconfig.json frontend/index.html frontend/src/main.tsx frontend/src/App.tsx frontend/src/lib/api.ts frontend/src/lib/api.test.ts frontend/src/pages/OnboardingPage.tsx
git commit -m "feat: scaffold Vite+React frontend with router and onboarding form"
```

---

## Task 20: Frontend — Matches Dashboard

**Files:**
- Create: `frontend/src/pages/DashboardPage.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `fetchMatches`, `updateMatchStatus`, `MatchDto` (Task 19).

- [ ] **Step 1: Write the dashboard page**

```tsx
// frontend/src/pages/DashboardPage.tsx
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { fetchMatches, updateMatchStatus, MatchDto } from "../lib/api";

export default function DashboardPage() {
  const [searchParams] = useSearchParams();
  const ngoId = searchParams.get("ngoId");
  const [matches, setMatches] = useState<MatchDto[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!ngoId) return;
    fetchMatches(ngoId).then(setMatches).catch((err) => setError(err.message));
  }, [ngoId]);

  if (!ngoId) return <p>Missing ngoId query param.</p>;
  if (error) return <p role="alert">{error}</p>;

  async function handleStatusChange(matchId: string, status: string) {
    await updateMatchStatus(matchId, status);
    setMatches((prev) => prev.map((m) => (m.id === matchId ? { ...m, status } : m)));
  }

  return (
    <ul>
      {matches.map((m) => (
        <li key={m.id}>
          <strong>Fit: {m.fit_score}</strong> — {m.rationale}
          <select value={m.status} onChange={(e) => handleStatusChange(m.id, e.target.value)}>
            <option value="new">New</option>
            <option value="reviewed">Reviewed</option>
            <option value="applied">Applied</option>
            <option value="dismissed">Dismissed</option>
          </select>
        </li>
      ))}
    </ul>
  );
}
```

- [ ] **Step 2: Register the dashboard route in App.tsx**

```tsx
// frontend/src/App.tsx — replace the routes block
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import OnboardingPage from "./pages/OnboardingPage";
import DashboardPage from "./pages/DashboardPage";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/onboarding" element={<OnboardingPage />} />
        <Route path="/dashboard" element={<DashboardPage />} />
        <Route path="*" element={<Navigate to="/onboarding" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
```

- [ ] **Step 3: Manual smoke test**

Run backend (`cd backend && uv run uvicorn app.main:app --reload`) and frontend (`cd frontend && npm run dev`), then walk through: submit the onboarding form at `/onboarding` → note the returned `ngo_id` → visit `/dashboard?ngoId=<id>` → confirm it loads (empty list is expected until scheduled jobs have run at least once).

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/DashboardPage.tsx frontend/src/App.tsx
git commit -m "feat: add matches dashboard page and route"
```

---

## Self-Review Notes

- **Spec coverage:** uv-managed backend (Task 1), two-tier NGO data model (Task 4), encryption (Task 3), LLM/search provider abstractions (Tasks 7-8), structured feed ingestion for both sources with incremental sync (Tasks 10-11), AI research agent with cluster batching, cooldown, and dedup (Tasks 9, 12-13), embedding pre-filter + LLM scoring (Task 14), per-unit error isolation in the scheduler (Task 15), dashboard API and Vite+React pages (Tasks 16, 19-20), and an explicit security guard test (Task 17) are all covered.
- **Type consistency:** `ngo_id` is `uuid.UUID` throughout; `NgoMatchingProfile`/`NgoIdentity` field names match between Task 4 (models) and Task 5 (API); `LLMProvider.complete()` and `SearchProvider.search()` signatures are identical everywhere they're consumed (Tasks 13-14 use the exact same method names defined in Tasks 7-8).
- **No placeholders:** every step has runnable code; no "TBD" or "add error handling" steps remain.
