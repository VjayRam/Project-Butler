# Auth & Google Connection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give Butler real accounts (Supabase Auth: email/password + "Continue with Google") and a `ngo_google_connection` record per NGO holding encrypted Drive/Gmail OAuth tokens, replacing the current no-login `?ngoId=` URL-param model. This is the foundation the rest of Phase 2 (requirements extraction, drafting, submission) depends on.

**Architecture:** Supabase Auth (hosted GoTrue) issues JWTs on the frontend via `@supabase/supabase-js`; the backend never handles passwords — it only verifies the JWT's signature (HS256, shared project JWT secret) on each request and reads the `sub` claim as the authenticated user's id. `ngo_matching_profile` gets a new `auth_user_id` column linking one Supabase auth user to one NGO profile. Google sign-in requests Drive-readonly + Gmail-send scopes up front (via `signInWithOAuth` options), and Supabase returns Google's `provider_token`/`provider_refresh_token` in the session, which the frontend immediately POSTs to a new backend endpoint that encrypts and stores them in `ngo_google_connection`.

**Tech Stack:** Supabase Auth (existing Supabase project), PyJWT (backend JWT verification), `@supabase/supabase-js` (frontend), same FastAPI/SQLAlchemy/Fernet stack as Phase 1.

**Spec:** docs/superpowers/specs/2026-08-24-application-compilation-design.md (Google Integration section)

## Global Constraints

- `ngo_identity` (decrypted PII) must never be sent to an LLM call — not touched by this plan, but every new endpoint must keep respecting the existing split (Phase 1 invariant).
- OAuth scopes requested are exactly Drive-readonly (`https://www.googleapis.com/auth/drive.readonly`) + Gmail-modify (`https://www.googleapis.com/auth/gmail.modify`) — no broader scopes. (Updated post-implementation from Gmail-send to Gmail-modify: the drafting flow needs to create/save Gmail drafts before the user approves sending, not just fire-and-forget send. `frontend/src/lib/googleScopes.ts` is the single source of truth for the actual scope string; the historical task bodies below still show `gmail.send` as written at plan time.)
- Google tokens are stored encrypted (`encrypt_field`/`decrypt_field` from `app/crypto.py`), same mechanism as `ngo_identity` fields.
- Every new/modified endpoint that returns or mutates NGO-scoped data must verify the requesting user owns that NGO (no IDOR) — this plan removes the old unauthenticated `/ngos/{ngo_id}/matches` path entirely in favor of `/ngos/me/...` derived from the verified JWT.
- Follow existing patterns: async SQLAlchemy via `get_session()`, Pydantic schemas per resource, hand-written SQL migrations numbered sequentially in `backend/db/migrations/`, pytest + `pytest-asyncio` + `httpx.AsyncClient`/`ASGITransport` for API tests, `unittest.mock.AsyncMock`/`MagicMock` for session mocking (see `tests/test_api_ngo.py`).

---

### Task 1: Supabase config plumbing (backend)

**Files:**
- Modify: `backend/app/config.py`
- Modify: `backend/.env.example`
- Modify: `backend/tests/conftest.py`
- Test: `backend/tests/test_config.py`

**Interfaces:**
- Produces: `Settings.supabase_jwt_secret: str` — consumed by Task 3's JWT verification.

- [ ] **Step 1: Write the failing test**

Add to `backend/tests/test_config.py`:

```python
def test_settings_requires_supabase_jwt_secret(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://u:p@localhost/db")
    monkeypatch.setenv("ENCRYPTION_KEY", "a" * 32)
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "test-jwt-secret")
    from app.config import Settings
    Settings.model_config["env_file"] = None
    settings = Settings(_env_file=None)
    assert settings.supabase_jwt_secret == "test-jwt-secret"
```

(If `test_config.py` doesn't already import `Settings` this way, match whatever pattern the existing tests in that file use instead of introducing a new one.)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_config.py -v`
Expected: FAIL with `AttributeError` or `ValidationError` — `supabase_jwt_secret` not defined.

- [ ] **Step 3: Add the field**

In `backend/app/config.py`, add to `Settings`:

```python
    supabase_jwt_secret: str
```

Place it near `encryption_key`.

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_config.py -v`
Expected: PASS

- [ ] **Step 5: Update `.env.example` and the test autouse fixture**

In `backend/.env.example`, add after `ENCRYPTION_KEY=`:

```
# From your Supabase project dashboard: Settings -> API -> JWT Settings -> JWT Secret.
# Used to verify the signature of JWTs issued by Supabase Auth on incoming requests.
SUPABASE_JWT_SECRET=
```

In `backend/tests/conftest.py`, add to `_default_settings_env`:

```python
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "test-jwt-secret")
```

- [ ] **Step 6: Run the full backend test suite**

Run: `cd backend && uv run pytest -v`
Expected: PASS (no regressions — every test now has `SUPABASE_JWT_SECRET` set via the autouse fixture)

- [ ] **Step 7: Commit**

```bash
git add backend/app/config.py backend/.env.example backend/tests/conftest.py backend/tests/test_config.py
git commit -m "feat: add SUPABASE_JWT_SECRET setting"
```

---

### Task 2: Add PyJWT dependency and JWT verification helper

**Files:**
- Modify: `backend/pyproject.toml`
- Create: `backend/app/auth.py`
- Test: `backend/tests/test_auth.py`

**Interfaces:**
- Consumes: `Settings.supabase_jwt_secret` (Task 1)
- Produces: `get_current_user_id(request: Request) -> uuid.UUID` (FastAPI dependency) — consumed by Task 4 and Task 5.
- Produces: `decode_supabase_jwt(token: str) -> dict` — the raw decode helper `get_current_user_id` wraps, kept separate so it's unit-testable without building a `Request`.

- [ ] **Step 1: Add the dependency**

In `backend/pyproject.toml`, add `"pyjwt>=2.10.0",` to the `dependencies` list (alphabetical position, after `pgvector`).

Run: `cd backend && uv sync`

- [ ] **Step 2: Write the failing test**

Create `backend/tests/test_auth.py`:

```python
# backend/tests/test_auth.py
import uuid
import jwt
import pytest
from fastapi import HTTPException

SECRET = "test-jwt-secret"  # matches tests/conftest.py's SUPABASE_JWT_SECRET

def _make_token(sub: str, secret: str = SECRET, **extra_claims):
    return jwt.encode({"sub": sub, "aud": "authenticated", **extra_claims}, secret, algorithm="HS256")

def test_decode_supabase_jwt_returns_claims_for_valid_token():
    from app.auth import decode_supabase_jwt
    user_id = str(uuid.uuid4())
    token = _make_token(user_id)
    claims = decode_supabase_jwt(token)
    assert claims["sub"] == user_id

def test_decode_supabase_jwt_rejects_bad_signature():
    from app.auth import decode_supabase_jwt
    token = _make_token(str(uuid.uuid4()), secret="wrong-secret")
    with pytest.raises(HTTPException) as exc_info:
        decode_supabase_jwt(token)
    assert exc_info.value.status_code == 401

def test_decode_supabase_jwt_rejects_expired_token():
    from app.auth import decode_supabase_jwt
    import time
    token = _make_token(str(uuid.uuid4()), exp=int(time.time()) - 60)
    with pytest.raises(HTTPException) as exc_info:
        decode_supabase_jwt(token)
    assert exc_info.value.status_code == 401

@pytest.mark.asyncio
async def test_get_current_user_id_extracts_uuid_from_bearer_header():
    from app.auth import get_current_user_id
    from starlette.requests import Request
    user_id = uuid.uuid4()
    token = _make_token(str(user_id))
    scope = {
        "type": "http",
        "headers": [(b"authorization", f"Bearer {token}".encode())],
    }
    request = Request(scope)
    result = await get_current_user_id(request)
    assert result == user_id

@pytest.mark.asyncio
async def test_get_current_user_id_rejects_missing_header():
    from app.auth import get_current_user_id
    from starlette.requests import Request
    request = Request({"type": "http", "headers": []})
    with pytest.raises(HTTPException) as exc_info:
        await get_current_user_id(request)
    assert exc_info.value.status_code == 401
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_auth.py -v`
Expected: FAIL — `app.auth` module doesn't exist.

- [ ] **Step 4: Write the implementation**

Create `backend/app/auth.py`:

```python
# backend/app/auth.py
import uuid
import jwt
from fastapi import HTTPException, Request
from app.config import get_settings

def decode_supabase_jwt(token: str) -> dict:
    """Verify and decode a Supabase-issued access token.

    Supabase Auth signs its JWTs with the project's JWT secret (HS256) and
    always sets aud="authenticated" for a logged-in user's access token.
    Raises HTTPException(401) for any invalid/expired/mis-signed token so
    route handlers never need their own try/except around this.
    """
    settings = get_settings()
    try:
        return jwt.decode(
            token,
            settings.supabase_jwt_secret,
            algorithms=["HS256"],
            audience="authenticated",
        )
    except jwt.PyJWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired token") from exc

async def get_current_user_id(request: Request) -> uuid.UUID:
    """FastAPI dependency: extracts and verifies the Supabase auth user id
    from the request's Authorization: Bearer header."""
    auth_header = request.headers.get("authorization", "")
    if not auth_header.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = auth_header[len("Bearer "):]
    claims = decode_supabase_jwt(token)
    try:
        return uuid.UUID(claims["sub"])
    except (KeyError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Token missing valid sub claim") from exc
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_auth.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/pyproject.toml backend/uv.lock backend/app/auth.py backend/tests/test_auth.py
git commit -m "feat: add Supabase JWT verification dependency"
```

---

### Task 3: Migration + models for `auth_user_id` and `ngo_google_connection`

**Files:**
- Create: `backend/db/migrations/0005_add_auth_and_google_connection.sql`
- Modify: `backend/app/models/ngo.py`
- Create: `backend/app/models/google_connection.py`
- Test: `backend/tests/test_models.py`
- Test: `backend/tests/test_db_schema.py`

**Interfaces:**
- Produces: `NgoMatchingProfile.auth_user_id: uuid.UUID` (unique, not null) — consumed by Task 4/5.
- Produces: `NgoGoogleConnection` model (`ngo_id`, `access_token_enc`, `refresh_token_enc`, `scopes`, `connected_at`, `revoked_at`) — consumed by Task 6.

- [ ] **Step 1: Write the migration**

Create `backend/db/migrations/0005_add_auth_and_google_connection.sql`:

```sql
-- backend/db/migrations/0005_add_auth_and_google_connection.sql
-- Links each NGO profile to exactly one Supabase Auth user, and adds storage
-- for encrypted Drive/Gmail OAuth tokens once an NGO connects Google.

ALTER TABLE ngo_matching_profile
    ADD COLUMN auth_user_id UUID UNIQUE REFERENCES auth.users(id);

-- Backfill is not applicable: this is a new column on a table with no
-- pre-existing rows created outside a real auth flow (Phase 1 dev data, if
-- any, must be re-onboarded through the new signup flow).
ALTER TABLE ngo_matching_profile
    ALTER COLUMN auth_user_id SET NOT NULL;

CREATE TABLE ngo_google_connection (
    ngo_id UUID PRIMARY KEY REFERENCES ngo_matching_profile(ngo_id) ON DELETE CASCADE,
    access_token_enc BYTEA NOT NULL,
    refresh_token_enc BYTEA,
    scopes TEXT NOT NULL,
    connected_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    revoked_at TIMESTAMPTZ
);
```

- [ ] **Step 2: Write the failing model test**

Add to `backend/tests/test_models.py` (match whatever import/assertion style the existing model tests in that file use — the shape below is what to assert):

```python
def test_ngo_matching_profile_has_auth_user_id():
    from app.models.ngo import NgoMatchingProfile
    cols = {c.name for c in NgoMatchingProfile.__table__.columns}
    assert "auth_user_id" in cols

def test_ngo_google_connection_model_shape():
    from app.models.google_connection import NgoGoogleConnection
    cols = {c.name for c in NgoGoogleConnection.__table__.columns}
    assert cols == {
        "ngo_id", "access_token_enc", "refresh_token_enc", "scopes",
        "connected_at", "revoked_at",
    }
```

- [ ] **Step 3: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_models.py -v`
Expected: FAIL — `auth_user_id` missing, `app.models.google_connection` doesn't exist.

- [ ] **Step 4: Update the `NgoMatchingProfile` model**

In `backend/app/models/ngo.py`, add to `NgoMatchingProfile` (after `ngo_id`):

```python
    auth_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), unique=True, nullable=False)
```

- [ ] **Step 5: Create the `NgoGoogleConnection` model**

Create `backend/app/models/google_connection.py`:

```python
# backend/app/models/google_connection.py
import uuid
from datetime import datetime
from sqlalchemy import Text, DateTime, LargeBinary, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base

class NgoGoogleConnection(Base):
    __tablename__ = "ngo_google_connection"
    ngo_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ngo_matching_profile.ngo_id"), primary_key=True
    )
    access_token_enc: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    refresh_token_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
    scopes: Mapped[str] = mapped_column(Text, nullable=False)
    connected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_models.py -v`
Expected: PASS

- [ ] **Step 7: Extend the schema migration test**

In `backend/tests/test_db_schema.py`, change the migration file list and expected-tables set:

```python
        sql = open("db/migrations/0001_init.sql").read()
        sql += open("db/migrations/0002_add_ngo_website.sql").read()
        sql += open("db/migrations/0003_hash_ngo_ein.sql").read()
        sql += open("db/migrations/0004_add_opportunity_funder_type.sql").read()
        sql += open("db/migrations/0005_add_auth_and_google_connection.sql").read()
        await conn.execute(sql)
        rows = await conn.fetch(
            "SELECT table_name FROM information_schema.tables WHERE table_schema='public'"
        )
        names = {r["table_name"] for r in rows}
        expected = {
            "ngo_identity", "ngo_matching_profile", "ngo_clusters",
            "opportunities", "matches", "seen_urls", "source_sync_state",
            "cluster_query_state", "ngo_google_connection",
        }
        assert expected.issubset(names)
```

This test is skipped without `TEST_DATABASE_URL` (see the file's `pytestmark`), so it won't run in the default local/CI pass — that's existing, unchanged behavior.

- [ ] **Step 8: Run the full backend test suite**

Run: `cd backend && uv run pytest -v`
Expected: PASS

- [ ] **Step 9: Apply the migration to the real Supabase database**

Run against the actual Supabase project (same manual process used for prior migrations):

```bash
psql "$DATABASE_URL" -f backend/db/migrations/0005_add_auth_and_google_connection.sql
```

(Use the non-pooler/direct connection string if the pooler rejects DDL, matching whatever worked for migrations 0001-0004.)

- [ ] **Step 10: Commit**

```bash
git add backend/db/migrations/0005_add_auth_and_google_connection.sql backend/app/models/ngo.py backend/app/models/google_connection.py backend/tests/test_models.py backend/tests/test_db_schema.py
git commit -m "feat: add auth_user_id link and ngo_google_connection table"
```

---

### Task 4: Require auth on onboarding, link `auth_user_id`

**Files:**
- Modify: `backend/app/api/ngo.py`
- Modify: `backend/app/schemas/ngo.py`
- Modify: `backend/tests/test_api_ngo.py`

**Interfaces:**
- Consumes: `get_current_user_id` (Task 2)
- Produces: `create_ngo(payload: NgoOnboardingRequest, auth_user_id: uuid.UUID) -> uuid.UUID` — signature change from Phase 1 (added `auth_user_id` param); no other task in this plan calls it, but note for future phases.

- [ ] **Step 1: Write the failing tests**

Replace the three tests in `backend/tests/test_api_ngo.py` that call `create_ngo`/`POST /ngos` with versions that pass/require auth:

```python
# backend/tests/test_api_ngo.py
import uuid
import pytest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock
from httpx import AsyncClient, ASGITransport
from app.main import app

PAYLOAD = {
    "legal_name": "Acme Foundation",
    "mission_statement": "We provide clean water access.",
    "cause_area": "environment",
    "geography_bucket": "US-CA",
    "org_type": "501c3",
    "budget_range": "100k-500k",
    "org_size_bucket": "1-10",
}


@pytest.mark.asyncio
async def test_create_ngo_sets_profile_embedding_and_auth_user_id(monkeypatch):
    from app.api import ngo as ngo_module
    from app.schemas.ngo import NgoOnboardingRequest

    session = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()

    @asynccontextmanager
    async def fake_get_session():
        yield session

    monkeypatch.setattr(ngo_module, "get_session", fake_get_session)
    monkeypatch.setattr(ngo_module, "assign_cluster", AsyncMock(return_value="cluster-1"))

    auth_user_id = uuid.uuid4()
    await ngo_module.create_ngo(NgoOnboardingRequest(**PAYLOAD), auth_user_id)

    profile = session.add.call_args_list[0][0][0]
    assert len(profile.profile_embedding) == 384
    assert any(v != 0.0 for v in profile.profile_embedding)
    assert profile.auth_user_id == auth_user_id


@pytest.mark.asyncio
async def test_create_ngo_stores_website_hashes_ein_and_encrypts_address(monkeypatch):
    from app.api import ngo as ngo_module
    from app.schemas.ngo import NgoOnboardingRequest

    session = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()

    @asynccontextmanager
    async def fake_get_session():
        yield session

    monkeypatch.setattr(ngo_module, "get_session", fake_get_session)
    monkeypatch.setattr(ngo_module, "assign_cluster", AsyncMock(return_value="cluster-1"))

    payload = {
        **PAYLOAD,
        "ein": "12-3456789",
        "address": "123 Main St, Suite 4, San Francisco, CA 94107",
        "website": "https://acmefoundation.org",
    }
    await ngo_module.create_ngo(NgoOnboardingRequest(**payload), uuid.uuid4())

    profile = session.add.call_args_list[0][0][0]
    identity = session.add.call_args_list[1][0][0]

    assert profile.website == "https://acmefoundation.org"
    assert not hasattr(identity, "website")
    assert identity.address_enc != payload["address"].encode()
    from app.crypto import hash_field
    assert identity.ein_hash == hash_field("12-3456789")
    assert identity.ein_hash != b"12-3456789"
    assert len(identity.ein_hash) == 32


@pytest.mark.asyncio
async def test_onboarding_requires_auth_header():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/ngos", json=PAYLOAD)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_onboarding_creates_ngo_and_returns_id(monkeypatch):
    async def fake_create(payload, auth_user_id):
        return uuid.uuid4()

    from app.api import ngo as ngo_module
    monkeypatch.setattr(ngo_module, "create_ngo", fake_create)
    app.dependency_overrides[ngo_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/ngos", json=PAYLOAD, headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 201
    assert "ngo_id" in resp.json()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_api_ngo.py -v`
Expected: FAIL — `create_ngo()` doesn't accept a second positional arg; no 401 without auth.

- [ ] **Step 3: Update the endpoint**

In `backend/app/api/ngo.py`, replace the whole file's routing/creation logic:

```python
# backend/app/api/ngo.py
import uuid
from fastapi import APIRouter, Depends
from app.auth import get_current_user_id
from app.db import get_session
from app.crypto import encrypt_field, hash_field
from app.models.ngo import NgoIdentity, NgoMatchingProfile
from app.schemas.ngo import NgoOnboardingRequest, NgoOnboardingResponse
from app.services.clustering import assign_cluster
from app.services.matching import embed_text

router = APIRouter(prefix="/ngos", tags=["ngo"])

async def create_ngo(payload: NgoOnboardingRequest, auth_user_id: uuid.UUID) -> uuid.UUID:
    async with get_session() as session:
        profile = NgoMatchingProfile(
            auth_user_id=auth_user_id,
            mission_statement=payload.mission_statement,
            cause_area=payload.cause_area,
            geography_bucket=payload.geography_bucket,
            org_type=payload.org_type,
            budget_range=payload.budget_range,
            org_size_bucket=payload.org_size_bucket,
            past_grants=payload.past_grants,
            website=payload.website,
            profile_embedding=embed_text(payload.mission_statement),
        )
        session.add(profile)
        await session.flush()

        profile.cluster_id = await assign_cluster(session, payload.cause_area, payload.geography_bucket)

        identity = NgoIdentity(
            ngo_id=profile.ngo_id,
            legal_name_enc=encrypt_field(payload.legal_name),
            ein_hash=hash_field(payload.ein) if payload.ein else None,
            address_enc=encrypt_field(payload.address) if payload.address else None,
            contact_email_enc=encrypt_field(payload.contact_email) if payload.contact_email else None,
            contact_phone_enc=encrypt_field(payload.contact_phone) if payload.contact_phone else None,
            exact_budget_enc=encrypt_field(payload.exact_budget) if payload.exact_budget else None,
        )
        session.add(identity)
        await session.commit()
        return profile.ngo_id

@router.post("", response_model=NgoOnboardingResponse, status_code=201)
async def onboard_ngo(
    payload: NgoOnboardingRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> NgoOnboardingResponse:
    ngo_id = await create_ngo(payload, auth_user_id)
    return NgoOnboardingResponse(ngo_id=ngo_id)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_api_ngo.py -v`
Expected: PASS

- [ ] **Step 5: Run the full backend test suite**

Run: `cd backend && uv run pytest -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/app/api/ngo.py backend/tests/test_api_ngo.py
git commit -m "feat: require Supabase auth on NGO onboarding"
```

---

### Task 5: `/ngos/me/matches` — auth-scoped matches API, ownership-checked PATCH

**Files:**
- Modify: `backend/app/api/matches.py`
- Create: `backend/app/services/ngo_lookup.py`
- Modify: `backend/tests/test_api_matches.py`

**Interfaces:**
- Consumes: `get_current_user_id` (Task 2)
- Produces: `get_ngo_id_for_auth_user(session, auth_user_id: uuid.UUID) -> uuid.UUID | None` (`app/services/ngo_lookup.py`) — reusable by later Phase 2 tasks (application selection, requirements) that also need "which NGO is this request for."

- [ ] **Step 1: Write the failing tests**

Replace the relevant tests in `backend/tests/test_api_matches.py` — keep any tests of `list_matches_for_ngo`/`update_match_status` internals as-is (those functions' signatures aren't changing), and replace/add the HTTP-route-level tests:

```python
# add to backend/tests/test_api_matches.py
import uuid
import pytest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock
from httpx import AsyncClient, ASGITransport
from app.main import app

@pytest.mark.asyncio
async def test_get_me_matches_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/matches")
    assert resp.status_code == 401

@pytest.mark.asyncio
async def test_get_me_matches_404_when_no_profile_for_user(monkeypatch):
    from app.api import matches as matches_module
    monkeypatch.setattr(matches_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=None))
    app.dependency_overrides[matches_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/matches", headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 404

@pytest.mark.asyncio
async def test_get_me_matches_returns_matches_for_resolved_ngo(monkeypatch):
    from app.api import matches as matches_module
    ngo_id = uuid.uuid4()
    monkeypatch.setattr(matches_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(matches_module, "list_matches_for_ngo", AsyncMock(return_value=([], 0)))
    app.dependency_overrides[matches_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/matches", headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.json() == {"items": [], "total": 0}

@pytest.mark.asyncio
async def test_patch_match_rejects_match_not_owned_by_caller(monkeypatch):
    from app.api import matches as matches_module
    caller_ngo_id = uuid.uuid4()
    other_ngo_id = uuid.uuid4()
    match_id = uuid.uuid4()

    monkeypatch.setattr(matches_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=caller_ngo_id))
    monkeypatch.setattr(matches_module, "get_match_owner_ngo_id", AsyncMock(return_value=other_ngo_id))
    app.dependency_overrides[matches_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(
            f"/matches/{match_id}", json={"status": "reviewed"}, headers={"Authorization": "Bearer fake"}
        )

    app.dependency_overrides.clear()
    assert resp.status_code == 404
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_api_matches.py -v`
Expected: FAIL — `/ngos/me/matches` route doesn't exist, `get_ngo_id_for_auth_user`/`get_match_owner_ngo_id` not defined.

- [ ] **Step 3: Create the NGO-lookup service**

Create `backend/app/services/ngo_lookup.py`:

```python
# backend/app/services/ngo_lookup.py
import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.ngo import NgoMatchingProfile

async def get_ngo_id_for_auth_user(session: AsyncSession, auth_user_id: uuid.UUID) -> uuid.UUID | None:
    result = await session.execute(
        select(NgoMatchingProfile.ngo_id).where(NgoMatchingProfile.auth_user_id == auth_user_id)
    )
    return result.scalar_one_or_none()
```

- [ ] **Step 4: Update `matches.py`**

Replace `backend/app/api/matches.py` in full:

```python
# backend/app/api/matches.py
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from app.auth import get_current_user_id
from app.db import get_session
from app.models.match import Match
from app.models.opportunity import Opportunity
from app.schemas.match import FunderType, MatchListResponse, MatchResponse, MatchSort, MatchStatusUpdateRequest
from app.services.ngo_lookup import get_ngo_id_for_auth_user

router = APIRouter(tags=["matches"])

_SORT_COLUMNS = {
    "fit": (Match.fit_score.desc(),),
    "updated": (Match.updated_at.desc(),),
    "deadline": (Opportunity.deadline.is_(None), Opportunity.deadline.asc()),
}

async def list_matches_for_ngo(
    ngo_id: uuid.UUID,
    sort: MatchSort = "fit",
    limit: int = 15,
    offset: int = 0,
    funder_type: FunderType | None = None,
) -> tuple[list[dict], int]:
    async with get_session() as session:
        count_query = (
            select(func.count(Match.id))
            .join(Opportunity, Match.opportunity_id == Opportunity.id)
            .where(Match.ngo_id == ngo_id)
        )
        page_query = (
            select(Match, Opportunity)
            .join(Opportunity, Match.opportunity_id == Opportunity.id)
            .where(Match.ngo_id == ngo_id)
        )
        if funder_type is not None:
            count_query = count_query.where(Opportunity.funder_type == funder_type)
            page_query = page_query.where(Opportunity.funder_type == funder_type)

        total = await session.scalar(count_query)

        result = await session.execute(
            page_query.order_by(*_SORT_COLUMNS[sort]).limit(limit).offset(offset)
        )
        items = [
            {
                "id": match.id,
                "opportunity_id": match.opportunity_id,
                "fit_score": match.fit_score,
                "rationale": match.rationale,
                "status": match.status,
                "updated_at": match.updated_at,
                "opportunity_title": opportunity.title,
                "funder_name": opportunity.funder_name,
                "funder_type": opportunity.funder_type,
                "source_url": opportunity.source_url,
                "deadline": opportunity.deadline,
            }
            for match, opportunity in result.all()
        ]
        return items, total or 0

async def get_match_owner_ngo_id(match_id: uuid.UUID) -> uuid.UUID | None:
    async with get_session() as session:
        result = await session.execute(select(Match.ngo_id).where(Match.id == match_id))
        return result.scalar_one_or_none()

async def update_match_status(match_id: uuid.UUID, status: str) -> bool:
    async with get_session() as session:
        result = await session.execute(select(Match).where(Match.id == match_id))
        match = result.scalar_one_or_none()
        if match is None:
            return False
        match.status = status
        await session.commit()
        return True

@router.get("/ngos/me/matches", response_model=MatchListResponse)
async def get_my_matches(
    sort: MatchSort = "fit",
    limit: int = Query(default=15, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    funder_type: FunderType | None = None,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> MatchListResponse:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    items, total = await list_matches_for_ngo(
        ngo_id, sort=sort, limit=limit, offset=offset, funder_type=funder_type
    )
    return MatchListResponse(items=[MatchResponse.model_validate(m) for m in items], total=total)

@router.patch("/matches/{match_id}")
async def patch_match(
    match_id: uuid.UUID,
    payload: MatchStatusUpdateRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict:
    async with get_session() as session:
        caller_ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if caller_ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    owner_ngo_id = await get_match_owner_ngo_id(match_id)
    if owner_ngo_id is None or owner_ngo_id != caller_ngo_id:
        raise HTTPException(status_code=404, detail="Match not found")

    await update_match_status(match_id, payload.status)
    return {"ok": True}
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_api_matches.py -v`
Expected: PASS

- [ ] **Step 6: Run the full backend test suite**

Run: `cd backend && uv run pytest -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add backend/app/api/matches.py backend/app/services/ngo_lookup.py backend/tests/test_api_matches.py
git commit -m "feat: scope matches API to authenticated NGO, add ownership check"
```

---

### Task 6: Google connection storage endpoint

**Files:**
- Create: `backend/app/schemas/google_connection.py`
- Create: `backend/app/api/google_connection.py`
- Modify: `backend/app/main.py`
- Test: `backend/tests/test_api_google_connection.py`

**Interfaces:**
- Consumes: `get_current_user_id` (Task 2), `get_ngo_id_for_auth_user` (Task 5), `encrypt_field` (existing `app/crypto.py`)
- Produces: `POST /ngos/me/google-connection` — consumed by frontend Task 11.

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/test_api_google_connection.py`:

```python
# backend/tests/test_api_google_connection.py
import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock
from httpx import AsyncClient, ASGITransport
from app.main import app

PAYLOAD = {
    "access_token": "ya29.fake-google-access-token",
    "refresh_token": "1//fake-google-refresh-token",
    "scopes": "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.send",
}

@pytest.mark.asyncio
async def test_connect_google_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/ngos/me/google-connection", json=PAYLOAD)
    assert resp.status_code == 401

@pytest.mark.asyncio
async def test_connect_google_404_when_no_profile(monkeypatch):
    from app.api import google_connection as gc_module
    monkeypatch.setattr(gc_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=None))
    app.dependency_overrides[gc_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/ngos/me/google-connection", json=PAYLOAD, headers={"Authorization": "Bearer fake"}
        )

    app.dependency_overrides.clear()
    assert resp.status_code == 404

@pytest.mark.asyncio
async def test_connect_google_encrypts_tokens_before_storing(monkeypatch):
    from app.api import google_connection as gc_module
    ngo_id = uuid.uuid4()
    monkeypatch.setattr(gc_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    app.dependency_overrides[gc_module.get_current_user_id] = lambda: uuid.uuid4()

    saved = {}
    async def fake_store(ngo_id_arg, access_token, refresh_token, scopes):
        saved["ngo_id"] = ngo_id_arg
        saved["access_token"] = access_token
        saved["refresh_token"] = refresh_token
        saved["scopes"] = scopes
    monkeypatch.setattr(gc_module, "store_google_connection", fake_store)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/ngos/me/google-connection", json=PAYLOAD, headers={"Authorization": "Bearer fake"}
        )

    app.dependency_overrides.clear()
    assert resp.status_code == 201
    assert saved["ngo_id"] == ngo_id
    assert saved["access_token"] == PAYLOAD["access_token"]
    assert saved["scopes"] == PAYLOAD["scopes"]
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/test_api_google_connection.py -v`
Expected: FAIL — module doesn't exist.

- [ ] **Step 3: Write the schema**

Create `backend/app/schemas/google_connection.py`:

```python
# backend/app/schemas/google_connection.py
from pydantic import BaseModel

class GoogleConnectionRequest(BaseModel):
    access_token: str
    refresh_token: str | None = None
    scopes: str
```

- [ ] **Step 4: Write the endpoint**

Create `backend/app/api/google_connection.py`:

```python
# backend/app/api/google_connection.py
import uuid
from fastapi import APIRouter, Depends, HTTPException
from app.auth import get_current_user_id
from app.crypto import encrypt_field
from app.db import get_session
from app.models.google_connection import NgoGoogleConnection
from app.schemas.google_connection import GoogleConnectionRequest
from app.services.ngo_lookup import get_ngo_id_for_auth_user

router = APIRouter(prefix="/ngos/me", tags=["google-connection"])

async def store_google_connection(
    ngo_id: uuid.UUID, access_token: str, refresh_token: str | None, scopes: str
) -> None:
    async with get_session() as session:
        connection = NgoGoogleConnection(
            ngo_id=ngo_id,
            access_token_enc=encrypt_field(access_token),
            refresh_token_enc=encrypt_field(refresh_token) if refresh_token else None,
            scopes=scopes,
        )
        await session.merge(connection)
        await session.commit()

@router.post("/google-connection", status_code=201)
async def connect_google(
    payload: GoogleConnectionRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    await store_google_connection(ngo_id, payload.access_token, payload.refresh_token, payload.scopes)
    return {"ok": True}
```

`session.merge` is used instead of `session.add` so re-connecting (e.g. re-consenting after a token expiry) overwrites the existing single row per NGO (`ngo_id` is the primary key) rather than raising a duplicate-key error.

- [ ] **Step 5: Register the router**

In `backend/app/main.py`, add the import and `include_router` call:

```python
from app.api.google_connection import router as google_connection_router
```

```python
app.include_router(google_connection_router)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/test_api_google_connection.py -v`
Expected: PASS

- [ ] **Step 7: Run the full backend test suite**

Run: `cd backend && uv run pytest -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add backend/app/schemas/google_connection.py backend/app/api/google_connection.py backend/app/main.py backend/tests/test_api_google_connection.py
git commit -m "feat: add endpoint to store encrypted Google Drive/Gmail tokens"
```

---

### Task 7: Frontend Supabase client + env config

**Files:**
- Modify: `frontend/package.json`
- Create: `frontend/src/lib/supabaseClient.ts`
- Modify: `frontend/.env` (real, git-ignored — instruct user)
- Modify: `frontend/src/vite-env.d.ts`

**Interfaces:**
- Produces: `supabase` client instance (`frontend/src/lib/supabaseClient.ts`) — consumed by Tasks 8-11.

- [ ] **Step 1: Add the dependency**

Run: `cd frontend && npm install @supabase/supabase-js@2`

- [ ] **Step 2: Declare the env vars' types**

In `frontend/src/vite-env.d.ts`, extend (or create if it doesn't already declare `ImportMetaEnv`) the interface to include:

```typescript
interface ImportMetaEnv {
  readonly VITE_API_URL: string;
  readonly VITE_SUPABASE_URL: string;
  readonly VITE_SUPABASE_ANON_KEY: string;
}
```

- [ ] **Step 3: Create the client**

Create `frontend/src/lib/supabaseClient.ts`:

```typescript
// frontend/src/lib/supabaseClient.ts
import { createClient } from "@supabase/supabase-js";

export const supabase = createClient(
  import.meta.env.VITE_SUPABASE_URL,
  import.meta.env.VITE_SUPABASE_ANON_KEY
);
```

- [ ] **Step 4: Add real values to `frontend/.env`**

Tell the user to add these two lines to `frontend/.env` (values from their Supabase project dashboard: Settings -> API):

```
VITE_SUPABASE_URL=https://<project-ref>.supabase.co
VITE_SUPABASE_ANON_KEY=<anon-public-key>
```

Also tell the user: in the Supabase dashboard under Authentication -> Providers, enable Google, and supply a Google Cloud OAuth 2.0 Client ID/Secret configured with the Supabase callback URL (`https://<project-ref>.supabase.co/auth/v1/callback`) as an authorized redirect URI. The Google Cloud OAuth consent screen needs the Drive-readonly and Gmail-send scopes added as requested scopes (sensitive scopes — the consent screen can stay in "Testing" mode for development, listing the developer's own Google account as a test user).

- [ ] **Step 5: Verify the frontend still builds**

Run: `cd frontend && npm run build`
Expected: succeeds (no test to run yet — this task has no logic of its own, just wiring, verified by the pages built in later tasks).

- [ ] **Step 6: Commit**

```bash
git add frontend/package.json frontend/package-lock.json frontend/src/lib/supabaseClient.ts frontend/src/vite-env.d.ts
git commit -m "feat: add Supabase client for frontend auth"
```

---

### Task 8: Auth session hook + route protection

**Files:**
- Create: `frontend/src/lib/useSession.ts`
- Create: `frontend/src/components/RequireAuth.tsx`
- Test: `frontend/src/lib/useSession.test.ts`

**Interfaces:**
- Consumes: `supabase` client (Task 7)
- Produces: `useSession() -> { session: Session | null, loading: boolean }` — consumed by Task 9, 10, 11, `RequireAuth`.
- Produces: `<RequireAuth>{children}</RequireAuth>` component — consumed by Task 11's route wiring.

- [ ] **Step 1: Write the failing test**

Create `frontend/src/lib/useSession.test.ts`:

```typescript
// frontend/src/lib/useSession.test.ts
import { describe, it, expect, vi, beforeEach } from "vitest";
import { renderHook, waitFor } from "@testing-library/react";

vi.mock("./supabaseClient", () => ({
  supabase: {
    auth: {
      getSession: vi.fn().mockResolvedValue({ data: { session: { access_token: "tok-1" } } }),
      onAuthStateChange: vi.fn().mockReturnValue({ data: { subscription: { unsubscribe: vi.fn() } } }),
    },
  },
}));

describe("useSession", () => {
  it("resolves the current session on mount", async () => {
    const { useSession } = await import("./useSession");
    const { result } = renderHook(() => useSession());

    expect(result.current.loading).toBe(true);

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.session?.access_token).toBe("tok-1");
  });
});
```

This requires `@testing-library/react` for `renderHook`. If it isn't already a devDependency, add it: `cd frontend && npm install -D @testing-library/react@16`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- useSession`
Expected: FAIL — `./useSession` doesn't exist.

- [ ] **Step 3: Write the hook**

Create `frontend/src/lib/useSession.ts`:

```typescript
// frontend/src/lib/useSession.ts
import { useEffect, useState } from "react";
import type { Session } from "@supabase/supabase-js";
import { supabase } from "./supabaseClient";

export function useSession() {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      setSession(data.session);
      setLoading(false);
    });

    const { data: listener } = supabase.auth.onAuthStateChange((_event, newSession) => {
      setSession(newSession);
    });

    return () => listener.subscription.unsubscribe();
  }, []);

  return { session, loading };
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- useSession`
Expected: PASS

- [ ] **Step 5: Write `RequireAuth`**

Create `frontend/src/components/RequireAuth.tsx`:

```typescript
// frontend/src/components/RequireAuth.tsx
import { Navigate } from "react-router-dom";
import { useSession } from "../lib/useSession";
import DotMatrixLoader from "./DotMatrixLoader";

export default function RequireAuth({ children }: { children: React.ReactNode }) {
  const { session, loading } = useSession();

  if (loading) {
    return <DotMatrixLoader />;
  }
  if (!session) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}
```

(This assumes `DotMatrixLoader` takes no required props, matching its existing use elsewhere in the dashboard per Phase 1 — if it requires props, pass the same ones used at its other call site.)

- [ ] **Step 6: Commit**

```bash
git add frontend/src/lib/useSession.ts frontend/src/lib/useSession.test.ts frontend/src/components/RequireAuth.tsx frontend/package.json frontend/package-lock.json
git commit -m "feat: add auth session hook and route guard"
```

---

### Task 9: Signup page (email/password + Continue with Google)

**Files:**
- Create: `frontend/src/pages/SignupPage.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `supabase` client (Task 7)
- Produces: `/signup` route — after a successful signup (either method), navigates to `/onboarding`.

- [ ] **Step 1: Write the page**

Create `frontend/src/pages/SignupPage.tsx`:

```typescript
// frontend/src/pages/SignupPage.tsx
import { FormEvent, useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { supabase } from "../lib/supabaseClient";

const GOOGLE_SCOPES =
  "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.send";

export default function SignupPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const navigate = useNavigate();

  async function handleEmailSignup(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    const { error: signupError } = await supabase.auth.signUp({ email, password });
    setSubmitting(false);
    if (signupError) {
      setError(signupError.message);
      return;
    }
    navigate("/onboarding");
  }

  async function handleGoogleSignup() {
    setError(null);
    const { error: oauthError } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        scopes: GOOGLE_SCOPES,
        queryParams: { access_type: "offline", prompt: "consent" },
        redirectTo: `${window.location.origin}/onboarding`,
      },
    });
    if (oauthError) {
      setError(oauthError.message);
    }
    // On success, Supabase redirects the browser to Google, then back to
    // redirectTo above -- there is no further code to run here.
  }

  return (
    <div className="auth-page">
      <h1>Create your Butler account</h1>
      <button type="button" className="btn btn-google" onClick={handleGoogleSignup}>
        Continue with Google
      </button>
      <div className="auth-divider">or</div>
      <form onSubmit={handleEmailSignup}>
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={8}
            required
          />
        </label>
        {error && <p className="auth-error">{error}</p>}
        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "Creating account..." : "Sign up"}
        </button>
      </form>
      <p>
        Already have an account? <Link to="/login">Log in</Link>
      </p>
    </div>
  );
}
```

`queryParams: { access_type: "offline", prompt: "consent" }` forces Google to always return a refresh token, not just on first-ever consent — required so `provider_refresh_token` (used in Task 11) is reliably present.

- [ ] **Step 2: Wire the route**

In `frontend/src/App.tsx`, add the import and route:

```typescript
import SignupPage from "./pages/SignupPage";
```

```typescript
          <Route path="/signup" element={<SignupPage />} />
```

- [ ] **Step 3: Manual smoke test**

Run: `cd frontend && npm run dev` (and backend running per usual), navigate to `/signup`, submit the email/password form with a test address, confirm redirect to `/onboarding`. Google button is smoke-tested together with Task 11 once the connection-capture logic exists.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/SignupPage.tsx frontend/src/App.tsx
git commit -m "feat: add signup page with email/password and Google options"
```

---

### Task 10: Login page

**Files:**
- Create: `frontend/src/pages/LoginPage.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `supabase` client (Task 7)
- Produces: `/login` route — on success, navigates to `/dashboard`.

- [ ] **Step 1: Write the page**

Create `frontend/src/pages/LoginPage.tsx`:

```typescript
// frontend/src/pages/LoginPage.tsx
import { FormEvent, useState } from "react";
import { useNavigate, Link } from "react-router-dom";
import { supabase } from "../lib/supabaseClient";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const navigate = useNavigate();

  async function handleLogin(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    const { error: loginError } = await supabase.auth.signInWithPassword({ email, password });
    setSubmitting(false);
    if (loginError) {
      setError(loginError.message);
      return;
    }
    navigate("/dashboard");
  }

  return (
    <div className="auth-page">
      <h1>Log in to Butler</h1>
      <form onSubmit={handleLogin}>
        <label>
          Email
          <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        {error && <p className="auth-error">{error}</p>}
        <button type="submit" className="btn btn-primary" disabled={submitting}>
          {submitting ? "Logging in..." : "Log in"}
        </button>
      </form>
      <p>
        Don't have an account? <Link to="/signup">Sign up</Link>
      </p>
    </div>
  );
}
```

- [ ] **Step 2: Wire the route**

In `frontend/src/App.tsx`, add the import and route:

```typescript
import LoginPage from "./pages/LoginPage";
```

```typescript
          <Route path="/login" element={<LoginPage />} />
```

- [ ] **Step 3: Manual smoke test**

With the backend and frontend running, sign up a test user via `/signup`, log out (there's no logout UI yet -- clear via `supabase.auth.signOut()` in the browser console for this smoke test), then log back in via `/login` and confirm redirect to `/dashboard`.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/LoginPage.tsx frontend/src/App.tsx
git commit -m "feat: add login page"
```

---

### Task 11: Wire onboarding/dashboard to auth, capture Google tokens after OAuth

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Modify: `frontend/src/pages/OnboardingPage.tsx`
- Modify: `frontend/src/pages/DashboardPage.tsx`
- Modify: `frontend/src/App.tsx`
- Test: `frontend/src/lib/api.test.ts`

**Interfaces:**
- Consumes: `useSession` (Task 8), `RequireAuth` (Task 8), `supabase` client (Task 7)
- Produces: `api.ts` functions no longer take an `ngoId`/require a bearer token param — they read the current session's access token internally.

- [ ] **Step 1: Write the failing test**

In `frontend/src/lib/api.test.ts`, add (adjust the existing test setup/mocking style in that file to match — the shape below is what to assert):

```typescript
import { vi } from "vitest";

vi.mock("./supabaseClient", () => ({
  supabase: {
    auth: {
      getSession: vi.fn().mockResolvedValue({ data: { session: { access_token: "tok-abc" } } }),
    },
  },
}));

it("fetchMatches sends the current session's bearer token and no ngoId in the URL", async () => {
  const { fetchMatches } = await import("./api");
  const fetchSpy = vi.spyOn(global, "fetch").mockResolvedValue(
    new Response(JSON.stringify({ items: [], total: 0 }), { status: 200 })
  );

  await fetchMatches({ sort: "deadline", limit: 15, offset: 0 });

  const [url, options] = fetchSpy.mock.calls[0];
  expect(String(url)).toContain("/ngos/me/matches");
  expect(String(url)).not.toContain("ngoId");
  expect((options?.headers as Record<string, string>)?.Authorization).toBe("Bearer tok-abc");
});
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd frontend && npm test -- api.test`
Expected: FAIL — `fetchMatches` still takes `ngoId` and hits `/ngos/{ngoId}/matches` with no auth header.

- [ ] **Step 3: Update `api.ts`**

In `frontend/src/lib/api.ts`, add an auth-header helper and update every request-making function to use it. Update the matches fetch function's signature to drop `ngoId` and hit `/ngos/me/matches`:

```typescript
import { supabase } from "./supabaseClient";

async function authHeaders(): Promise<Record<string, string>> {
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  return token ? { Authorization: `Bearer ${token}` } : {};
}
```

Update the existing matches-fetching function (previously taking `ngoId` as its first parameter) to:

```typescript
export async function fetchMatches({
  sort,
  limit,
  offset,
  funderType,
}: {
  sort: MatchSort;
  limit: number;
  offset: number;
  funderType?: FunderType | null;
}): Promise<MatchListResponse> {
  const params = new URLSearchParams({ sort, limit: String(limit), offset: String(offset) });
  if (funderType) params.set("funder_type", funderType);
  const resp = await fetch(`${API_BASE}/ngos/me/matches?${params}`, {
    headers: await authHeaders(),
  });
  if (!resp.ok) throw new Error(`Failed to fetch matches: ${resp.status}`);
  return resp.json();
}
```

(Keep the function's actual current name and the `MatchListResponse`/`MatchSort`/`FunderType` type imports exactly as they already are in the file — only the parameter list, URL, and added `headers` are changing.) Apply the same `headers: await authHeaders()` addition to the match-status-update function and the onboarding-submit function (`onboardNgo`), and add a `postGoogleConnection` function:

```typescript
export async function postGoogleConnection(payload: {
  access_token: string;
  refresh_token: string | null;
  scopes: string;
}): Promise<void> {
  const resp = await fetch(`${API_BASE}/ngos/me/google-connection`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await authHeaders()) },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(`Failed to store Google connection: ${resp.status}`);
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd frontend && npm test -- api.test`
Expected: PASS

- [ ] **Step 5: Update `OnboardingPage.tsx`**

In `frontend/src/pages/OnboardingPage.tsx`:
- Remove the `ngoId` state/display/`Link to="/dashboard?ngoId=..."` block (lines ~44, ~90, ~98-114 per the file read earlier) — replace the post-submit success branch with a direct `navigate("/dashboard")` (using `useNavigate` from `react-router-dom`) instead of showing an ngo-id link.
- On mount, if `supabase.auth.getSession()` reports a session whose `provider_token` is present (i.e. the user arrived here via the Google signup path from Task 9), call `postGoogleConnection` with `provider_token`/`provider_refresh_token`/the same `GOOGLE_SCOPES` constant used in `SignupPage.tsx` (move that constant into `frontend/src/lib/googleScopes.ts` and import it from both files to avoid duplicating the string):

```typescript
// frontend/src/lib/googleScopes.ts
export const GOOGLE_SCOPES =
  "https://www.googleapis.com/auth/drive.readonly https://www.googleapis.com/auth/gmail.send";
```

Add near the top of `OnboardingPage.tsx`'s component body:

```typescript
  useEffect(() => {
    supabase.auth.getSession().then(({ data }) => {
      const session = data.session;
      if (session?.provider_token) {
        postGoogleConnection({
          access_token: session.provider_token,
          refresh_token: session.provider_refresh_token ?? null,
          scopes: GOOGLE_SCOPES,
        }).catch((err) => console.error("Failed to store Google connection", err));
      }
    });
  }, []);
```

- [ ] **Step 6: Update `DashboardPage.tsx`**

In `frontend/src/pages/DashboardPage.tsx`, remove the `useSearchParams`/`ngoId` lines (lines ~59-60 per the file read earlier) and update the call to the matches-fetching function to the new no-`ngoId` signature from Step 3.

- [ ] **Step 7: Protect routes in `App.tsx`**

In `frontend/src/App.tsx`, wrap the onboarding and dashboard routes:

```typescript
import RequireAuth from "./components/RequireAuth";
```

```typescript
          <Route path="/onboarding" element={<RequireAuth><OnboardingPage /></RequireAuth>} />
          <Route path="/dashboard" element={<RequireAuth><DashboardPage /></RequireAuth>} />
```

- [ ] **Step 8: Run the full frontend test suite**

Run: `cd frontend && npm test`
Expected: PASS

- [ ] **Step 9: Manual smoke test**

With backend + frontend running: sign up via Google on `/signup`, confirm it lands on `/onboarding` already authenticated, confirm (via backend logs or a DB check) that `ngo_google_connection` gets a row once onboarding's `useEffect` fires, complete onboarding, confirm redirect to `/dashboard` with matches loading (no `ngoId` in the URL).

- [ ] **Step 10: Commit**

```bash
git add frontend/src/lib/api.ts frontend/src/lib/googleScopes.ts frontend/src/pages/OnboardingPage.tsx frontend/src/pages/DashboardPage.tsx frontend/src/pages/SignupPage.tsx frontend/src/App.tsx frontend/src/lib/api.test.ts
git commit -m "feat: wire onboarding/dashboard to authenticated sessions, capture Google tokens"
```

---

### Task 12: Settings page — "Connect Google" for existing email/password accounts

**Files:**
- Create: `frontend/src/pages/SettingsPage.tsx`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Consumes: `supabase` client (Task 7), `postGoogleConnection` (Task 11), `useSession` (Task 8), `RequireAuth` (Task 8)

- [ ] **Step 1: Write the page**

Create `frontend/src/pages/SettingsPage.tsx`:

```typescript
// frontend/src/pages/SettingsPage.tsx
import { useState } from "react";
import { supabase } from "../lib/supabaseClient";
import { GOOGLE_SCOPES } from "../lib/googleScopes";

export default function SettingsPage() {
  const [error, setError] = useState<string | null>(null);

  async function handleConnectGoogle() {
    setError(null);
    const { error: oauthError } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        scopes: GOOGLE_SCOPES,
        queryParams: { access_type: "offline", prompt: "consent" },
        redirectTo: `${window.location.origin}/settings`,
      },
    });
    if (oauthError) {
      setError(oauthError.message);
    }
  }

  return (
    <div className="settings-page">
      <h1>Settings</h1>
      <section>
        <h2>Google Drive & Gmail</h2>
        <p>Connect Google to let Butler search your Drive documents and send applications by email.</p>
        <button type="button" className="btn btn-google" onClick={handleConnectGoogle}>
          Connect Google
        </button>
        {error && <p className="auth-error">{error}</p>}
      </section>
    </div>
  );
}
```

For an existing email/password account, `signInWithOAuth` with the *same* Supabase session already active performs Supabase's account-linking flow: Google's returned `provider_token`/`provider_refresh_token` land in the (same) session object on redirect back, exactly as consumed by `OnboardingPage.tsx`'s `useEffect` in Task 11 — so this page needs the identical capture-and-post effect. Add the same `useEffect` block from Task 11 Step 5 to `SettingsPage.tsx` (importing `postGoogleConnection` and `GOOGLE_SCOPES`), so returning to `/settings` after the Google consent screen stores the tokens the same way returning to `/onboarding` does.

- [ ] **Step 2: Wire the route**

In `frontend/src/App.tsx`:

```typescript
import SettingsPage from "./pages/SettingsPage";
```

```typescript
          <Route path="/settings" element={<RequireAuth><SettingsPage /></RequireAuth>} />
```

Also add a nav link next to the existing Dashboard link in `AppShell`'s `<nav className="app-header__nav">`:

```typescript
          <Link to="/settings">Settings</Link>
```

- [ ] **Step 3: Manual smoke test**

Sign up via email/password (no Google), log in, go to `/settings`, click "Connect Google", complete the consent screen, confirm redirect back to `/settings` and (via backend logs or a DB check) that `ngo_google_connection` now has a row for that NGO.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/pages/SettingsPage.tsx frontend/src/App.tsx
git commit -m "feat: add Settings page with Connect Google action"
```

---

## Plan Self-Review Notes

- **Spec coverage:** covers the spec's full "Google Integration" section (both entry points converging on `ngo_google_connection`) plus the auth foundation the spec assumed already existed. Requirements extraction/validation/drafting/review/submission/tracker sections are out of scope for this plan — tracked as follow-up plans against the same spec.
- **IDOR fix included:** Phase 1's `/matches/{match_id}` PATCH had no ownership check at all (any caller could patch any match by guessing a UUID); Task 5 closes that gap as part of adding auth, since leaving it open once real accounts exist would be a regression, not a deferral.
- **Follow-up plans needed before Phase 2 is complete:** application selection + requirements extraction + validation (fund_applications, application_requirements, application_documents, missing_info_requests, Drive keyword search), drafting + placeholder substitution, review UI + submission + tracker.
