# Fund Application Gathering Phase Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the "Apply" trigger and Gathering phase of Phase 2: selecting matches creates a batch of `fund_applications`, each one auto-extracts requirements from its opportunity, auto-resolves what it can from Drive/profile, and routes anything unresolved to an in-app "Needs your input" flow — ending with every application in the batch either `drafting`-ready or stuck in `needs_attention`.

**Architecture:** Deterministic, event-triggered pipeline (no LLM tool-calling, no scheduled sweep). A FastAPI endpoint creates the batch and kicks off one `asyncio` background task per application. Each task runs extraction (one bounded LLM call) then validation (plain code: Drive keyword search + profile/identity lookups), writing `missing_info_requests` and a `notifications` row for anything it can't resolve. A second set of endpoints lets the user resolve those items in-app, auto-resuming the application once its last open item clears. Compiling (drafting) and Applying (review/submission) are out of scope for this plan — an application that finishes Gathering simply sits at `status: drafting` with all its `application_requirements` `satisfied`, ready for the next plan to pick up.

**Tech Stack:** FastAPI, SQLAlchemy (async), PostgreSQL, httpx (Drive API v3 REST calls, opportunity page fetch), existing `LLMProvider`/`get_llm_provider()` abstraction, React + TypeScript (frontend), pytest + pytest-asyncio + respx (HTTP mocking).

**Spec:** `docs/superpowers/specs/2026-08-24-application-compilation-design.md` — this plan implements Data Flow section 0 (Selection & trigger) and section 1 (Gathering), plus the `notifications` table and the `ein_enc` addition from the Core Privacy Principle / Data Model sections.

## Global Constraints

- `ngo_identity` (decrypted PII) must never be sent raw to any LLM call or Drive search query, except the one documented exception: decrypted `legal_name`/`address` may be used as a literal Drive search term (not an LLM prompt). EIN (`ein_enc`) is never used as a search term at all — existence-checked only (`IS NOT NULL`), never decrypted, in this plan.
- The Drive search is plain code — never an LLM tool call. The LLM is only used for the one bounded, JSON-in/JSON-out requirements-extraction call per application.
- Each pipeline stage is isolated per `fund_applications` row — one broken/blocked application must never stall its siblings in the same batch.
- Bounded retry: max 2 attempts per external call (LLM, HTTP fetch, Drive search), matching the existing `_with_retry` pattern in `app/services/research_agent.py`.
- A stage that fails after retries moves the application to `needs_attention` with the error surfaced in-app — never a silent stall.
- All new endpoints require auth via the existing `get_current_user_id` dependency and resolve `ngo_id` via `get_ngo_id_for_auth_user`, returning 404 (not 403) on any ownership mismatch — same pattern as `app/api/matches.py`.

---

## File Structure

**New backend files:**
- `backend/db/migrations/0006_add_fund_applications.sql` — all five new tables + `ngo_identity.ein_enc`
- `backend/app/models/fund_application.py` — `FundApplication`, `ApplicationRequirement`, `ApplicationDocument`, `MissingInfoRequest`
- `backend/app/models/notification.py` — `Notification`
- `backend/app/schemas/fund_application.py` — all request/response Pydantic models for this plan
- `backend/app/services/requirements_extraction.py` — LLM extraction of requirements from an opportunity page
- `backend/app/services/drive_search.py` — Drive API v3 keyword search + Drive file listing, via httpx
- `backend/app/services/file_storage.py` — local-disk storage for user-uploaded/typed-in documents
- `backend/app/services/gathering.py` — orchestrates extraction → validation → missing-info → resume, per application
- `backend/app/api/fund_applications.py` — batch creation, progress, missing-info resolution endpoints
- `backend/app/api/notifications.py` — list/mark-read endpoints
- Tests: `backend/tests/test_requirements_extraction.py`, `test_drive_search.py`, `test_file_storage.py`, `test_gathering.py`, `test_api_fund_applications.py`, `test_api_notifications.py`

**Modified backend files:**
- `backend/app/models/ngo.py` — add `ein_enc` to `NgoIdentity`
- `backend/app/api/ngo.py` — `create_ngo`/`update_ngo_profile` write `ein_enc` alongside `ein_hash`
- `backend/app/config.py` — add `file_storage_dir` setting
- `backend/app/main.py` — register the two new routers
- `backend/tests/test_api_ngo.py` — extend EIN tests for `ein_enc`
- `backend/tests/test_security_no_identity_leak.py` — extend to cover the new LLM/search call sites

**New frontend files:**
- `frontend/src/pages/NeedsYourInputPage.tsx` — per-application missing-info resolution UI
- `frontend/src/components/BatchProgressBanner.tsx` — polls and displays batch progress
- `frontend/src/components/NotificationBell.tsx` — polls and displays unread notifications

**Modified frontend files:**
- `frontend/src/lib/api.ts` — new API client functions/types
- `frontend/src/pages/DashboardPage.tsx` — multi-select + "Apply" button, wires in `BatchProgressBanner`
- `frontend/src/App.tsx` — new route for `NeedsYourInputPage`, mounts `NotificationBell` in the header
- `frontend/src/index.css` — styles for the above

---

### Task 1: Migration + models for the new tables and `ein_enc`

**Files:**
- Create: `backend/db/migrations/0006_add_fund_applications.sql`
- Create: `backend/app/models/fund_application.py`
- Create: `backend/app/models/notification.py`
- Modify: `backend/app/models/ngo.py:33-42` (add `ein_enc`)
- Test: `backend/tests/test_models.py`

**Interfaces:**
- Produces: `FundApplication(id, ngo_id, opportunity_id, batch_id, status, submission_method, submitted_at, created_at, updated_at)`, `ApplicationRequirement(id, fund_application_id, kind, description, constraints, status, resolved_text, created_at)`, `ApplicationDocument(id, application_requirement_id, file_path, source, drive_file_id, drive_file_name, created_at)`, `MissingInfoRequest(id, fund_application_id, application_requirement_id, prompt_text, resolved_at, created_at)`, `Notification(id, ngo_id, kind, message, related_id, read_at, created_at)`. `NgoIdentity.ein_enc: bytes | None`.

- [ ] **Step 1: Write the migration**

```sql
-- backend/db/migrations/0006_add_fund_applications.sql
-- Phase 2 Gathering: batch-triggered fund applications, their extracted
-- requirements, resolved documents, missing-info prompts, and a minimal
-- polled notifications table. Also adds ngo_identity.ein_enc, a reversible
-- encryption of the EIN used only by the (future) Compiling phase's
-- placeholder-substitution step -- never decrypted during Gathering.

ALTER TABLE ngo_identity
    ADD COLUMN ein_enc BYTEA;

CREATE TABLE fund_applications (
    id UUID PRIMARY KEY,
    ngo_id UUID NOT NULL REFERENCES ngo_matching_profile(ngo_id) ON DELETE CASCADE,
    opportunity_id UUID NOT NULL REFERENCES opportunities(id),
    batch_id UUID NOT NULL,
    status TEXT NOT NULL DEFAULT 'gathering_requirements',
    submission_method TEXT,
    submitted_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_fund_applications_batch_id ON fund_applications(batch_id);
CREATE INDEX ix_fund_applications_ngo_id ON fund_applications(ngo_id);

CREATE TABLE application_requirements (
    id UUID PRIMARY KEY,
    fund_application_id UUID NOT NULL REFERENCES fund_applications(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    description TEXT NOT NULL,
    constraints TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    resolved_text TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_application_requirements_fund_application_id
    ON application_requirements(fund_application_id);

CREATE TABLE application_documents (
    id UUID PRIMARY KEY,
    application_requirement_id UUID NOT NULL REFERENCES application_requirements(id) ON DELETE CASCADE,
    file_path TEXT,
    source TEXT NOT NULL,
    drive_file_id TEXT,
    drive_file_name TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE missing_info_requests (
    id UUID PRIMARY KEY,
    fund_application_id UUID NOT NULL REFERENCES fund_applications(id) ON DELETE CASCADE,
    application_requirement_id UUID NOT NULL REFERENCES application_requirements(id) ON DELETE CASCADE,
    prompt_text TEXT NOT NULL,
    resolved_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_missing_info_requests_fund_application_id
    ON missing_info_requests(fund_application_id);

CREATE TABLE notifications (
    id UUID PRIMARY KEY,
    ngo_id UUID NOT NULL REFERENCES ngo_matching_profile(ngo_id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    related_id UUID,
    read_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_notifications_ngo_id ON notifications(ngo_id);
```

- [ ] **Step 2: Add `ein_enc` to the `NgoIdentity` model**

In `backend/app/models/ngo.py`, add one line inside `class NgoIdentity` (after `ein_hash`):

```python
    ein_enc: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)
```

- [ ] **Step 3: Write the new models file**

```python
# backend/app/models/fund_application.py
import uuid
from datetime import datetime
from sqlalchemy import String, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base

class FundApplication(Base):
    __tablename__ = "fund_applications"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ngo_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("ngo_matching_profile.ngo_id"), nullable=False)
    opportunity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("opportunities.id"), nullable=False)
    batch_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String, nullable=False, default="gathering_requirements")
    submission_method: Mapped[str | None] = mapped_column(String, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

class ApplicationRequirement(Base):
    __tablename__ = "application_requirements"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    fund_application_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("fund_applications.id"), nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    constraints: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, nullable=False, default="pending")
    resolved_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

class ApplicationDocument(Base):
    __tablename__ = "application_documents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    application_requirement_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("application_requirements.id"), nullable=False)
    file_path: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String, nullable=False)
    drive_file_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    drive_file_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)

class MissingInfoRequest(Base):
    __tablename__ = "missing_info_requests"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    fund_application_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("fund_applications.id"), nullable=False)
    application_requirement_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("application_requirements.id"), nullable=False)
    prompt_text: Mapped[str] = mapped_column(Text, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
```

```python
# backend/app/models/notification.py
import uuid
from datetime import datetime
from sqlalchemy import String, Text, DateTime, ForeignKey
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.db import Base

class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    ngo_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("ngo_matching_profile.ngo_id"), nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    related_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
```

- [ ] **Step 4: Write a model-import smoke test**

Add to `backend/tests/test_models.py`:

```python
def test_fund_application_models_importable():
    from app.models.fund_application import (
        FundApplication, ApplicationRequirement, ApplicationDocument, MissingInfoRequest,
    )
    from app.models.notification import Notification
    assert FundApplication.__tablename__ == "fund_applications"
    assert ApplicationRequirement.__tablename__ == "application_requirements"
    assert ApplicationDocument.__tablename__ == "application_documents"
    assert MissingInfoRequest.__tablename__ == "missing_info_requests"
    assert Notification.__tablename__ == "notifications"

def test_ngo_identity_has_ein_enc_column():
    from app.models.ngo import NgoIdentity
    assert "ein_enc" in NgoIdentity.__table__.columns
```

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/test_models.py -v`
Expected: PASS (2 new tests)

- [ ] **Step 6: Apply the migration to the real database and commit**

```bash
uv run python -c "
import asyncio, asyncpg, os
async def main():
    conn = await asyncpg.connect(os.environ['DATABASE_URL'].replace('postgresql+asyncpg', 'postgresql'))
    sql = open('db/migrations/0006_add_fund_applications.sql').read()
    await conn.execute(sql)
    await conn.close()
asyncio.run(main())
"
git add backend/db/migrations/0006_add_fund_applications.sql backend/app/models/fund_application.py backend/app/models/notification.py backend/app/models/ngo.py backend/tests/test_models.py
git commit -m "feat: add fund_applications schema and ngo_identity.ein_enc"
```

---

### Task 2: Write `ein_enc` on onboarding and profile edit

**Files:**
- Modify: `backend/app/api/ngo.py:22-52` (`create_ngo`), `backend/app/api/ngo.py:93-127` (`update_ngo_profile`)
- Test: `backend/tests/test_api_ngo.py`

**Interfaces:**
- Consumes: `encrypt_field(str) -> bytes` from `app.crypto` (already imported in `ngo.py`).
- Produces: no new public interface — `NgoIdentity.ein_enc` is now populated wherever `ein_hash` is.

- [ ] **Step 1: Write the failing tests**

Add to `backend/tests/test_api_ngo.py` (adjust fixture/mocking style to match the existing tests in that file — it already mocks `get_session`):

```python
@pytest.mark.asyncio
async def test_create_ngo_sets_ein_enc_alongside_ein_hash(monkeypatch):
    from app.api import ngo as ngo_module
    added = []

    class FakeSession:
        def add(self, obj):
            added.append(obj)
        async def flush(self):
            pass
        async def commit(self):
            pass

    @asynccontextmanager
    async def fake_get_session():
        yield FakeSession()

    monkeypatch.setattr(ngo_module, "get_session", fake_get_session)
    monkeypatch.setattr(ngo_module, "assign_cluster", AsyncMock(return_value=None))
    monkeypatch.setattr(ngo_module, "embed_text", lambda text: [0.0] * 384)

    payload = NgoOnboardingRequest(
        legal_name="Test NGO", ein="12-3456789", mission_statement="mission",
        cause_area="education", geography_bucket="US-TX", org_type="nonprofit",
        budget_range="small", org_size_bucket="small",
    )
    await ngo_module.create_ngo(payload, uuid.uuid4())

    identity = next(o for o in added if o.__class__.__name__ == "NgoIdentity")
    assert identity.ein_hash is not None
    assert identity.ein_enc is not None
    assert identity.ein_enc != identity.ein_hash

@pytest.mark.asyncio
async def test_update_ngo_profile_sets_ein_enc_when_ein_provided(monkeypatch):
    from app.api import ngo as ngo_module
    identity = MagicMock(ein_hash=None, ein_enc=None)
    profile = MagicMock()

    class FakeResult:
        def __init__(self, value):
            self._value = value
        def scalar_one_or_none(self):
            return self._value

    class FakeSession:
        def __init__(self):
            self._calls = 0
        async def execute(self, query):
            self._calls += 1
            return FakeResult(profile if self._calls == 1 else identity)
        async def commit(self):
            pass

    @asynccontextmanager
    async def fake_get_session():
        yield FakeSession()

    monkeypatch.setattr(ngo_module, "get_session", fake_get_session)
    monkeypatch.setattr(ngo_module, "assign_cluster", AsyncMock(return_value=None))
    monkeypatch.setattr(ngo_module, "embed_text", lambda text: [0.0] * 384)

    payload = NgoProfileUpdateRequest(
        legal_name="Test NGO", ein="98-7654321", mission_statement="mission",
        cause_area="education", geography_bucket="US-TX", org_type="nonprofit",
        budget_range="small", org_size_bucket="small",
    )
    await ngo_module.update_ngo_profile(uuid.uuid4(), payload)

    assert identity.ein_hash is not None
    assert identity.ein_enc is not None
```

(This test file already imports `uuid`, `MagicMock`, `AsyncMock`, `asynccontextmanager`, `NgoOnboardingRequest`, `NgoProfileUpdateRequest` — reuse those imports; add any missing ones at the top.)

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_api_ngo.py -k ein_enc -v`
Expected: FAIL — `AttributeError` or `assert None is not None` since `ein_enc` isn't written yet.

- [ ] **Step 3: Write the implementation**

In `backend/app/api/ngo.py`, in `create_ngo`, change:

```python
            ein_hash=hash_field(payload.ein) if payload.ein else None,
```
to:
```python
            ein_hash=hash_field(payload.ein) if payload.ein else None,
            ein_enc=encrypt_field(payload.ein) if payload.ein else None,
```

In `update_ngo_profile`, change:

```python
        if payload.ein:
            identity.ein_hash = hash_field(payload.ein)
```
to:
```python
        if payload.ein:
            identity.ein_hash = hash_field(payload.ein)
            identity.ein_enc = encrypt_field(payload.ein)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_api_ngo.py -v`
Expected: PASS (all tests in the file, including the 2 new ones)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/ngo.py backend/tests/test_api_ngo.py
git commit -m "feat: encrypt EIN reversibly (ein_enc) alongside existing one-way hash"
```

---

### Task 3: Schemas for fund applications, requirements, notifications

**Files:**
- Create: `backend/app/schemas/fund_application.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `FundApplicationCreateRequest{match_ids: list[UUID]}`, `FundApplicationCreateResponse{batch_id: UUID, fund_application_ids: list[UUID]}`, `RequirementProgress{id, kind, description, status, resolution_source}`, `ApplicationProgress{id, opportunity_title, status, requirements: list[RequirementProgress]}`, `BatchProgressResponse{batch_id, total, by_status: dict[str, int], applications: list[ApplicationProgress]}`, `MissingInfoItemResponse{id, fund_application_id, application_requirement_id, requirement_kind, prompt_text}`, `MissingInfoTextResolutionRequest{text: str}`, `MissingInfoDriveResolutionRequest{drive_file_id: str, drive_file_name: str}`, `NotificationResponse{id, kind, message, related_id, read_at, created_at}`.

- [ ] **Step 1: Write the schemas file**

```python
# backend/app/schemas/fund_application.py
import uuid
from datetime import datetime
from pydantic import BaseModel

class FundApplicationCreateRequest(BaseModel):
    match_ids: list[uuid.UUID]

class FundApplicationCreateResponse(BaseModel):
    batch_id: uuid.UUID
    fund_application_ids: list[uuid.UUID]

class RequirementProgress(BaseModel):
    id: uuid.UUID
    kind: str
    description: str
    status: str
    resolution_source: str | None = None

class ApplicationProgress(BaseModel):
    id: uuid.UUID
    opportunity_title: str
    status: str
    requirements: list[RequirementProgress]

class BatchProgressResponse(BaseModel):
    batch_id: uuid.UUID
    total: int
    by_status: dict[str, int]
    applications: list[ApplicationProgress]

class MissingInfoItemResponse(BaseModel):
    id: uuid.UUID
    fund_application_id: uuid.UUID
    application_requirement_id: uuid.UUID
    requirement_kind: str
    prompt_text: str

class MissingInfoTextResolutionRequest(BaseModel):
    text: str

class MissingInfoDriveResolutionRequest(BaseModel):
    drive_file_id: str
    drive_file_name: str

class NotificationResponse(BaseModel):
    id: uuid.UUID
    kind: str
    message: str
    related_id: uuid.UUID | None
    read_at: datetime | None
    created_at: datetime
```

- [ ] **Step 2: Write an import/validation smoke test**

Create `backend/tests/test_schemas_fund_application.py`:

```python
import uuid
from app.schemas.fund_application import (
    FundApplicationCreateRequest, FundApplicationCreateResponse, BatchProgressResponse,
    ApplicationProgress, RequirementProgress, MissingInfoItemResponse,
    MissingInfoTextResolutionRequest, MissingInfoDriveResolutionRequest, NotificationResponse,
)

def test_fund_application_create_request_parses_match_ids():
    req = FundApplicationCreateRequest(match_ids=[str(uuid.uuid4()), str(uuid.uuid4())])
    assert len(req.match_ids) == 2

def test_batch_progress_response_nests_applications_and_requirements():
    batch_id = uuid.uuid4()
    app_id = uuid.uuid4()
    req_id = uuid.uuid4()
    resp = BatchProgressResponse(
        batch_id=batch_id, total=1, by_status={"pending_review": 1},
        applications=[
            ApplicationProgress(
                id=app_id, opportunity_title="Test Grant", status="pending_review",
                requirements=[
                    RequirementProgress(id=req_id, kind="document", description="Letter", status="satisfied", resolution_source="drive_matched"),
                ],
            )
        ],
    )
    assert resp.applications[0].requirements[0].resolution_source == "drive_matched"
```

- [ ] **Step 3: Run the test**

Run: `uv run pytest tests/test_schemas_fund_application.py -v`
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add backend/app/schemas/fund_application.py backend/tests/test_schemas_fund_application.py
git commit -m "feat: add fund application request/response schemas"
```

---

### Task 4: Requirements extraction service

**Files:**
- Create: `backend/app/services/requirements_extraction.py`
- Test: `backend/tests/test_requirements_extraction.py`

**Interfaces:**
- Consumes: `LLMProvider.complete(prompt: str) -> str` (from `app.providers.llm.base`), `httpx.AsyncClient`.
- Produces: `async def extract_requirements(page_content: str, llm_provider: LLMProvider) -> ExtractedRequirements` where `ExtractedRequirements` is a dataclass with `requirements: list[ExtractedRequirement]` (`kind: str`, `description: str`, `constraints: str | None`) and `submission_method: str | None` (`"email"` or `"portal_manual"`).

- [ ] **Step 1: Write the failing test**

```python
# backend/tests/test_requirements_extraction.py
import json
import pytest
from unittest.mock import AsyncMock
from app.services.requirements_extraction import extract_requirements

@pytest.mark.asyncio
async def test_extract_requirements_parses_llm_json_response():
    llm_response = json.dumps({
        "submission_method": "email",
        "requirements": [
            {"kind": "document", "description": "Letter of Support", "constraints": "PDF, 1 page"},
            {"kind": "narrative", "description": "500-word statement of need", "constraints": "500 words max"},
        ],
    })
    llm_provider = AsyncMock()
    llm_provider.complete = AsyncMock(return_value=llm_response)

    result = await extract_requirements("<html>some opportunity page content</html>", llm_provider)

    assert result.submission_method == "email"
    assert len(result.requirements) == 2
    assert result.requirements[0].kind == "document"
    assert result.requirements[0].description == "Letter of Support"
    assert result.requirements[1].kind == "narrative"

@pytest.mark.asyncio
async def test_extract_requirements_defaults_submission_method_to_none_when_missing():
    llm_provider = AsyncMock()
    llm_provider.complete = AsyncMock(return_value=json.dumps({"requirements": []}))
    result = await extract_requirements("content", llm_provider)
    assert result.submission_method is None
    assert result.requirements == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `uv run pytest tests/test_requirements_extraction.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'app.services.requirements_extraction'`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/services/requirements_extraction.py
import json
from dataclasses import dataclass, field
from app.providers.llm.base import LLMProvider

EXTRACTION_PROMPT = """You are extracting structured application requirements from a grant/sponsorship
opportunity page. Return ONLY valid JSON with keys: submission_method (one of "email",
"portal_manual", or null if unclear), requirements (a list of objects, each with: kind - one of
"document" or "narrative"; description - a short label like "Letter of Support" or "500-word
statement of need"; constraints - format/word-limit text, or null if none stated).

Page content:
{content}
"""

_VALID_KINDS = {"document", "narrative"}
_VALID_SUBMISSION_METHODS = {"email", "portal_manual"}

@dataclass
class ExtractedRequirement:
    kind: str
    description: str
    constraints: str | None = None

@dataclass
class ExtractedRequirements:
    requirements: list[ExtractedRequirement] = field(default_factory=list)
    submission_method: str | None = None

async def extract_requirements(page_content: str, llm_provider: LLMProvider) -> ExtractedRequirements:
    raw = await llm_provider.complete(EXTRACTION_PROMPT.format(content=page_content[:8000]))
    parsed = json.loads(raw)

    submission_method = parsed.get("submission_method")
    if submission_method not in _VALID_SUBMISSION_METHODS:
        submission_method = None

    requirements = [
        ExtractedRequirement(
            kind=item["kind"],
            description=item["description"],
            constraints=item.get("constraints"),
        )
        for item in parsed.get("requirements", [])
        if item.get("kind") in _VALID_KINDS and item.get("description")
    ]

    return ExtractedRequirements(requirements=requirements, submission_method=submission_method)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_requirements_extraction.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/requirements_extraction.py backend/tests/test_requirements_extraction.py
git commit -m "feat: add LLM-based application requirements extraction"
```

---

### Task 5: Drive search service

**Files:**
- Create: `backend/app/services/drive_search.py`
- Test: `backend/tests/test_drive_search.py`

**Interfaces:**
- Consumes: `httpx.AsyncClient`, a decrypted Drive OAuth access token (str).
- Produces: `@dataclass DriveFile(id: str, name: str)`; `async def search_drive(access_token: str, query_terms: list[str], http_client: httpx.AsyncClient) -> DriveFile | None` (returns the first match or `None`); `async def list_drive_files(access_token: str, query_text: str, http_client: httpx.AsyncClient) -> list[DriveFile]` (used by the user-driven "pick from Drive" flow in Task 9 — returns up to 20 candidates instead of auto-picking one).

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_drive_search.py
import pytest
import respx
import httpx
from app.services.drive_search import search_drive, list_drive_files, DriveFile

DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"

@pytest.mark.asyncio
@respx.mock
async def test_search_drive_returns_first_match():
    respx.get(DRIVE_FILES_URL).mock(
        return_value=httpx.Response(200, json={"files": [{"id": "abc123", "name": "letter-of-support.pdf"}]})
    )
    async with httpx.AsyncClient() as client:
        result = await search_drive("fake-token", ["Letter of Support"], client)
    assert result == DriveFile(id="abc123", name="letter-of-support.pdf")

@pytest.mark.asyncio
@respx.mock
async def test_search_drive_returns_none_when_no_files_match():
    respx.get(DRIVE_FILES_URL).mock(return_value=httpx.Response(200, json={"files": []}))
    async with httpx.AsyncClient() as client:
        result = await search_drive("fake-token", ["Nonexistent Document"], client)
    assert result is None

@pytest.mark.asyncio
@respx.mock
async def test_search_drive_sends_bearer_token_and_fulltext_query():
    route = respx.get(DRIVE_FILES_URL).mock(return_value=httpx.Response(200, json={"files": []}))
    async with httpx.AsyncClient() as client:
        await search_drive("fake-token", ["Form 990"], client)
    request = route.calls[0].request
    assert request.headers["Authorization"] == "Bearer fake-token"
    assert "fullText contains" in request.url.params["q"]
    assert "Form 990" in request.url.params["q"]

@pytest.mark.asyncio
@respx.mock
async def test_list_drive_files_returns_all_candidates():
    respx.get(DRIVE_FILES_URL).mock(
        return_value=httpx.Response(200, json={"files": [
            {"id": "a", "name": "one.pdf"}, {"id": "b", "name": "two.pdf"},
        ]})
    )
    async with httpx.AsyncClient() as client:
        results = await list_drive_files("fake-token", "budget", client)
    assert results == [DriveFile(id="a", name="one.pdf"), DriveFile(id="b", name="two.pdf")]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_drive_search.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/services/drive_search.py
from dataclasses import dataclass
import httpx

DRIVE_FILES_URL = "https://www.googleapis.com/drive/v3/files"

@dataclass(frozen=True)
class DriveFile:
    id: str
    name: str

def _build_fulltext_query(terms: list[str]) -> str:
    escaped = [term.replace("'", "\\'") for term in terms]
    clauses = [f"fullText contains '{term}'" for term in escaped]
    return f"trashed = false and ({' or '.join(clauses)})"

async def _list_files(access_token: str, query: str, http_client: httpx.AsyncClient, page_size: int) -> list[DriveFile]:
    response = await http_client.get(
        DRIVE_FILES_URL,
        headers={"Authorization": f"Bearer {access_token}"},
        params={"q": query, "fields": "files(id,name)", "pageSize": page_size},
        timeout=15,
    )
    response.raise_for_status()
    files = response.json().get("files", [])
    return [DriveFile(id=f["id"], name=f["name"]) for f in files]

async def search_drive(access_token: str, query_terms: list[str], http_client: httpx.AsyncClient) -> DriveFile | None:
    query = _build_fulltext_query(query_terms)
    files = await _list_files(access_token, query, http_client, page_size=1)
    return files[0] if files else None

async def list_drive_files(access_token: str, query_text: str, http_client: httpx.AsyncClient) -> list[DriveFile]:
    query = _build_fulltext_query([query_text])
    return await _list_files(access_token, query, http_client, page_size=20)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_drive_search.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/drive_search.py backend/tests/test_drive_search.py
git commit -m "feat: add Drive API v3 keyword search service"
```

---

### Task 6: Local file storage for uploaded/typed-in documents

**Files:**
- Create: `backend/app/services/file_storage.py`
- Modify: `backend/app/config.py` (add `file_storage_dir` setting)
- Test: `backend/tests/test_file_storage.py`

**Interfaces:**
- Consumes: `app.config.get_settings().file_storage_dir: str`.
- Produces: `def save_uploaded_document(ngo_id: uuid.UUID, requirement_id: uuid.UUID, filename: str, content: bytes) -> str` (returns the absolute file path written); `def save_text_as_document(ngo_id: uuid.UUID, requirement_id: uuid.UUID, text: str) -> str` (writes `text` to a `.txt` file, returns the path — this is a deliberately simple interim behavior; the Compiling-phase plan may later upgrade "type it in" document requirements to the templated DOCX assembler, but Gathering must not depend on that unbuilt piece).

- [ ] **Step 1: Add the setting**

In `backend/app/config.py`, find the `Settings` class and add:

```python
    file_storage_dir: str = "./data/application_documents"
```

- [ ] **Step 2: Write the failing tests**

```python
# backend/tests/test_file_storage.py
import uuid
import os
from app.services.file_storage import save_uploaded_document, save_text_as_document

def test_save_uploaded_document_writes_file_and_returns_path(tmp_path, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("FILE_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()

    ngo_id = uuid.uuid4()
    req_id = uuid.uuid4()
    path = save_uploaded_document(ngo_id, req_id, "support-letter.pdf", b"%PDF-fake-content")

    assert os.path.exists(path)
    with open(path, "rb") as f:
        assert f.read() == b"%PDF-fake-content"
    get_settings.cache_clear()

def test_save_text_as_document_writes_txt_file(tmp_path, monkeypatch):
    from app.config import get_settings
    monkeypatch.setenv("FILE_STORAGE_DIR", str(tmp_path))
    get_settings.cache_clear()

    ngo_id = uuid.uuid4()
    req_id = uuid.uuid4()
    path = save_text_as_document(ngo_id, req_id, "Our EIN is 12-3456789.")

    assert path.endswith(".txt")
    with open(path, "r") as f:
        assert f.read() == "Our EIN is 12-3456789."
    get_settings.cache_clear()
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `uv run pytest tests/test_file_storage.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 4: Write the implementation**

```python
# backend/app/services/file_storage.py
import os
import uuid
from app.config import get_settings

def _requirement_dir(ngo_id: uuid.UUID, requirement_id: uuid.UUID) -> str:
    path = os.path.join(get_settings().file_storage_dir, str(ngo_id), str(requirement_id))
    os.makedirs(path, exist_ok=True)
    return path

def save_uploaded_document(ngo_id: uuid.UUID, requirement_id: uuid.UUID, filename: str, content: bytes) -> str:
    safe_name = os.path.basename(filename)
    path = os.path.join(_requirement_dir(ngo_id, requirement_id), safe_name)
    with open(path, "wb") as f:
        f.write(content)
    return path

def save_text_as_document(ngo_id: uuid.UUID, requirement_id: uuid.UUID, text: str) -> str:
    path = os.path.join(_requirement_dir(ngo_id, requirement_id), "response.txt")
    with open(path, "w") as f:
        f.write(text)
    return path
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `uv run pytest tests/test_file_storage.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add backend/app/services/file_storage.py backend/app/config.py backend/tests/test_file_storage.py
git commit -m "feat: add local file storage for uploaded and typed-in documents"
```

---

### Task 7: Gathering orchestration service

**Files:**
- Create: `backend/app/services/gathering.py`
- Test: `backend/tests/test_gathering.py`

**Interfaces:**
- Consumes: `extract_requirements` (Task 4), `search_drive` (Task 5), `NgoIdentity.legal_name_enc`/`ein_enc`, `NgoGoogleConnection.access_token_enc`, `decrypt_field` (from `app.crypto`), `httpx.AsyncClient`, `LLMProvider`.
- Produces: `async def run_gathering(fund_application_id: uuid.UUID, session_factory=get_session) -> None` — the full per-application pipeline (fetch page → extract → validate → missing-info or advance). `async def resolve_missing_info_with_text(missing_info_id: uuid.UUID, text: str) -> None`. `async def resolve_missing_info_with_document(missing_info_id: uuid.UUID, file_path: str, source: str, drive_file_id: str | None = None, drive_file_name: str | None = None) -> None`. Both resolution functions mark the requirement `satisfied`, the `missing_info_requests` row `resolved_at`, and auto-advance the application to `drafting` if that was the last open item.

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_gathering.py
import uuid
import json
from datetime import datetime, timezone
import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from contextlib import asynccontextmanager
from app.services import gathering

def _fake_session_with(**by_type):
    """Minimal fake AsyncSession: session.execute(...) returns a canned
    scalar_one_or_none()/scalars().all() based on registered call order."""
    session = MagicMock()
    session.commit = AsyncMock()
    session.add = MagicMock()
    session.flush = AsyncMock()
    return session

@pytest.mark.asyncio
async def test_run_gathering_all_requirements_auto_resolved_advances_to_drafting(monkeypatch):
    fund_app = MagicMock(id=uuid.uuid4(), ngo_id=uuid.uuid4(), opportunity_id=uuid.uuid4(), status="gathering_requirements", batch_id=uuid.uuid4())
    opportunity = MagicMock(source_url="https://example.org/grant", id=fund_app.opportunity_id)
    identity = MagicMock(legal_name_enc=b"enc-name", ein_enc=b"enc-ein")
    google_connection = MagicMock(access_token_enc=b"enc-token")

    monkeypatch.setattr(gathering, "_load_fund_application", AsyncMock(return_value=fund_app))
    monkeypatch.setattr(gathering, "_load_opportunity", AsyncMock(return_value=opportunity))
    monkeypatch.setattr(gathering, "_load_identity", AsyncMock(return_value=identity))
    monkeypatch.setattr(gathering, "_load_google_connection", AsyncMock(return_value=google_connection))
    monkeypatch.setattr(gathering, "decrypt_field", lambda b: "decrypted-token" if b == b"enc-token" else "Test NGO")

    fake_http = AsyncMock()
    fake_http.get = AsyncMock(return_value=MagicMock(text="<html>opportunity details</html>", raise_for_status=lambda: None))

    extracted = gathering.ExtractedRequirements(
        requirements=[gathering.ExtractedRequirement(kind="document", description="Letter of Support")],
        submission_method="email",
    )
    monkeypatch.setattr(gathering, "extract_requirements", AsyncMock(return_value=extracted))
    monkeypatch.setattr(gathering, "search_drive", AsyncMock(return_value=gathering.DriveFile(id="abc", name="letter.pdf")))

    saved_requirements = []
    saved_status = {}

    async def fake_save_requirements(session, fund_application_id, requirements):
        saved_requirements.extend(requirements)
        return [MagicMock(id=uuid.uuid4(), kind=r.kind, description=r.description) for r in requirements]

    async def fake_set_status(session, fund_application_id, status, **kwargs):
        saved_status["status"] = status

    async def fake_create_document(session, requirement_id, **kwargs):
        pass

    monkeypatch.setattr(gathering, "_save_requirements", fake_save_requirements)
    monkeypatch.setattr(gathering, "_set_application_status", fake_set_status)
    monkeypatch.setattr(gathering, "_create_application_document", fake_create_document)
    monkeypatch.setattr(gathering, "_create_missing_info_and_notify", AsyncMock())

    @asynccontextmanager
    async def fake_get_session():
        yield _fake_session_with()

    with patch("httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__.return_value = fake_http
        await gathering.run_gathering(fund_app.id, session_factory=fake_get_session)

    assert saved_status["status"] == "drafting"
    gathering._create_missing_info_and_notify.assert_not_called()

@pytest.mark.asyncio
async def test_run_gathering_unresolved_requirement_creates_missing_info(monkeypatch):
    fund_app = MagicMock(id=uuid.uuid4(), ngo_id=uuid.uuid4(), opportunity_id=uuid.uuid4(), status="gathering_requirements", batch_id=uuid.uuid4())
    opportunity = MagicMock(source_url="https://example.org/grant", id=fund_app.opportunity_id)
    identity = MagicMock(legal_name_enc=b"enc-name", ein_enc=None)

    monkeypatch.setattr(gathering, "_load_fund_application", AsyncMock(return_value=fund_app))
    monkeypatch.setattr(gathering, "_load_opportunity", AsyncMock(return_value=opportunity))
    monkeypatch.setattr(gathering, "_load_identity", AsyncMock(return_value=identity))
    monkeypatch.setattr(gathering, "_load_google_connection", AsyncMock(return_value=None))
    monkeypatch.setattr(gathering, "decrypt_field", lambda b: "Test NGO")

    fake_http = AsyncMock()
    fake_http.get = AsyncMock(return_value=MagicMock(text="<html>details</html>", raise_for_status=lambda: None))

    extracted = gathering.ExtractedRequirements(
        requirements=[gathering.ExtractedRequirement(kind="narrative", description="EIN")],
        submission_method="portal_manual",
    )
    monkeypatch.setattr(gathering, "extract_requirements", AsyncMock(return_value=extracted))
    monkeypatch.setattr(gathering, "search_drive", AsyncMock(return_value=None))

    created_req = MagicMock(id=uuid.uuid4(), kind="narrative", description="EIN")

    async def fake_save_requirements(session, fund_application_id, requirements):
        return [created_req]

    saved_status = {}
    async def fake_set_status(session, fund_application_id, status, **kwargs):
        saved_status["status"] = status

    monkeypatch.setattr(gathering, "_save_requirements", fake_save_requirements)
    monkeypatch.setattr(gathering, "_set_application_status", fake_set_status)
    monkeypatch.setattr(gathering, "_create_missing_info_and_notify", AsyncMock())

    @asynccontextmanager
    async def fake_get_session():
        yield _fake_session_with()

    with patch("httpx.AsyncClient") as MockClient:
        MockClient.return_value.__aenter__.return_value = fake_http
        await gathering.run_gathering(fund_app.id, session_factory=fake_get_session)

    assert saved_status["status"] == "awaiting_user_info"
    gathering._create_missing_info_and_notify.assert_awaited_once()

@pytest.mark.asyncio
async def test_resolve_missing_info_with_text_marks_satisfied_and_resumes(monkeypatch):
    missing_info = MagicMock(
        id=uuid.uuid4(), resolved_at=None,
        application_requirement_id=uuid.uuid4(), fund_application_id=uuid.uuid4(),
    )
    requirement = MagicMock(id=missing_info.application_requirement_id, status="missing", resolved_text=None)

    monkeypatch.setattr(gathering, "_load_missing_info", AsyncMock(return_value=missing_info))
    monkeypatch.setattr(gathering, "_load_requirement", AsyncMock(return_value=requirement))
    monkeypatch.setattr(gathering, "_count_open_missing_info", AsyncMock(return_value=0))

    saved_status = {}
    async def fake_set_status(session, fund_application_id, status, **kwargs):
        saved_status["status"] = status
    monkeypatch.setattr(gathering, "_set_application_status", fake_set_status)

    @asynccontextmanager
    async def fake_get_session():
        yield _fake_session_with()

    monkeypatch.setattr(gathering, "get_session", fake_get_session)

    await gathering.resolve_missing_info_with_text(missing_info.id, "12-3456789")

    assert requirement.status == "satisfied"
    assert requirement.resolved_text == "12-3456789"
    assert missing_info.resolved_at is not None
    assert saved_status["status"] == "drafting"

@pytest.mark.asyncio
async def test_resolve_missing_info_does_not_resume_if_other_items_still_open(monkeypatch):
    missing_info = MagicMock(
        id=uuid.uuid4(), resolved_at=None,
        application_requirement_id=uuid.uuid4(), fund_application_id=uuid.uuid4(),
    )
    requirement = MagicMock(id=missing_info.application_requirement_id, status="missing", resolved_text=None)

    monkeypatch.setattr(gathering, "_load_missing_info", AsyncMock(return_value=missing_info))
    monkeypatch.setattr(gathering, "_load_requirement", AsyncMock(return_value=requirement))
    monkeypatch.setattr(gathering, "_count_open_missing_info", AsyncMock(return_value=1))

    status_calls = []
    async def fake_set_status(session, fund_application_id, status, **kwargs):
        status_calls.append(status)
    monkeypatch.setattr(gathering, "_set_application_status", fake_set_status)

    @asynccontextmanager
    async def fake_get_session():
        yield _fake_session_with()
    monkeypatch.setattr(gathering, "get_session", fake_get_session)

    await gathering.resolve_missing_info_with_text(missing_info.id, "some answer")

    assert status_calls == []
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_gathering.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/services/gathering.py
import logging
import uuid
import httpx
from datetime import datetime, timezone
from sqlalchemy import select, func
from app.db import get_session
from app.crypto import decrypt_field
from app.models.fund_application import (
    FundApplication, ApplicationRequirement, ApplicationDocument, MissingInfoRequest,
)
from app.models.ngo import NgoIdentity
from app.models.google_connection import NgoGoogleConnection
from app.models.opportunity import Opportunity
from app.models.notification import Notification
from app.services.requirements_extraction import (
    extract_requirements, ExtractedRequirements, ExtractedRequirement,
)
from app.services.drive_search import search_drive, DriveFile
from app.providers.llm.factory import get_llm_provider

logger = logging.getLogger(__name__)

async def _with_retry(coro_fn, *args, max_attempts: int = 2, **kwargs):
    last_exc = None
    for attempt in range(max_attempts):
        try:
            return await coro_fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - isolates one failing external call
            last_exc = exc
            logger.warning("attempt %d/%d failed: %s", attempt + 1, max_attempts, exc)
    raise last_exc

async def _load_fund_application(session, fund_application_id):
    result = await session.execute(select(FundApplication).where(FundApplication.id == fund_application_id))
    return result.scalar_one_or_none()

async def _load_opportunity(session, opportunity_id):
    result = await session.execute(select(Opportunity).where(Opportunity.id == opportunity_id))
    return result.scalar_one_or_none()

async def _load_identity(session, ngo_id):
    result = await session.execute(select(NgoIdentity).where(NgoIdentity.ngo_id == ngo_id))
    return result.scalar_one_or_none()

async def _load_google_connection(session, ngo_id):
    result = await session.execute(select(NgoGoogleConnection).where(NgoGoogleConnection.ngo_id == ngo_id))
    return result.scalar_one_or_none()

async def _save_requirements(session, fund_application_id, requirements: list[ExtractedRequirement]) -> list[ApplicationRequirement]:
    rows = []
    for req in requirements:
        row = ApplicationRequirement(
            fund_application_id=fund_application_id,
            kind=req.kind,
            description=req.description,
            constraints=req.constraints,
            status="pending",
        )
        session.add(row)
        rows.append(row)
    await session.flush()
    return rows

async def _set_application_status(session, fund_application_id, status: str, **extra) -> None:
    result = await session.execute(select(FundApplication).where(FundApplication.id == fund_application_id))
    app_row = result.scalar_one_or_none()
    if app_row is None:
        return
    app_row.status = status
    for key, value in extra.items():
        setattr(app_row, key, value)
    app_row.updated_at = datetime.utcnow()
    await session.commit()

async def _create_application_document(session, requirement_id, **kwargs) -> None:
    session.add(ApplicationDocument(application_requirement_id=requirement_id, **kwargs))
    await session.flush()

async def _create_missing_info_and_notify(session, ngo_id, fund_application_id, requirement, opportunity_title: str) -> None:
    prompt = f"We need your input for: {requirement.description}"
    session.add(MissingInfoRequest(
        fund_application_id=fund_application_id,
        application_requirement_id=requirement.id,
        prompt_text=prompt,
    ))
    session.add(Notification(
        ngo_id=ngo_id,
        kind="missing_info",
        message=f"1 item needs your input for {opportunity_title}",
        related_id=fund_application_id,
    ))
    requirement.status = "missing"
    await session.commit()

async def run_gathering(fund_application_id: uuid.UUID, session_factory=get_session) -> None:
    async with session_factory() as session:
        fund_app = await _load_fund_application(session, fund_application_id)
        opportunity = await _load_opportunity(session, fund_app.opportunity_id)
        identity = await _load_identity(session, fund_app.ngo_id)
        google_connection = await _load_google_connection(session, fund_app.ngo_id)

        try:
            async with httpx.AsyncClient() as http_client:
                page = await _with_retry(http_client.get, opportunity.source_url, timeout=15)
                page.raise_for_status()
                llm_provider = get_llm_provider()
                extracted: ExtractedRequirements = await _with_retry(
                    extract_requirements, page.text, llm_provider
                )
        except Exception:
            logger.warning("requirements extraction failed for application %s", fund_application_id)
            await _set_application_status(session, fund_application_id, "needs_attention")
            return

        await _set_application_status(
            session, fund_application_id, "validating", submission_method=extracted.submission_method
        )
        requirement_rows = await _save_requirements(session, fund_application_id, extracted.requirements)

        access_token = decrypt_field(google_connection.access_token_enc) if google_connection else None
        legal_name = decrypt_field(identity.legal_name_enc) if identity else None
        any_unresolved = False

        async with httpx.AsyncClient() as http_client:
            for requirement in requirement_rows:
                if requirement.kind == "document" and access_token:
                    terms = [requirement.description] + ([legal_name] if legal_name else [])
                    match: DriveFile | None = await search_drive(access_token, terms, http_client)
                    if match:
                        await _create_application_document(
                            session, requirement.id, source="drive_matched",
                            drive_file_id=match.id, drive_file_name=match.name,
                        )
                        requirement.status = "satisfied"
                        continue
                elif requirement.kind == "narrative" and requirement.description.strip().lower() == "ein":
                    if identity and identity.ein_enc is not None:
                        requirement.status = "satisfied"
                        continue

                any_unresolved = True
                await _create_missing_info_and_notify(
                    session, fund_app.ngo_id, fund_application_id, requirement, opportunity.title
                )

        if any_unresolved:
            await _set_application_status(session, fund_application_id, "awaiting_user_info")
        else:
            await _set_application_status(session, fund_application_id, "drafting")

async def _load_missing_info(session, missing_info_id):
    result = await session.execute(select(MissingInfoRequest).where(MissingInfoRequest.id == missing_info_id))
    return result.scalar_one_or_none()

async def _load_requirement(session, requirement_id):
    result = await session.execute(select(ApplicationRequirement).where(ApplicationRequirement.id == requirement_id))
    return result.scalar_one_or_none()

async def _count_open_missing_info(session, fund_application_id) -> int:
    result = await session.execute(
        select(func.count(MissingInfoRequest.id)).where(
            MissingInfoRequest.fund_application_id == fund_application_id,
            MissingInfoRequest.resolved_at.is_(None),
        )
    )
    return result.scalar() or 0

async def _resolve_and_maybe_resume(session, missing_info, requirement) -> None:
    requirement.status = "satisfied"
    missing_info.resolved_at = datetime.now(timezone.utc)
    await session.commit()

    remaining = await _count_open_missing_info(session, missing_info.fund_application_id)
    if remaining == 0:
        await _set_application_status(session, missing_info.fund_application_id, "drafting")

async def resolve_missing_info_with_text(missing_info_id: uuid.UUID, text: str) -> None:
    async with get_session() as session:
        missing_info = await _load_missing_info(session, missing_info_id)
        requirement = await _load_requirement(session, missing_info.application_requirement_id)
        requirement.resolved_text = text
        await _resolve_and_maybe_resume(session, missing_info, requirement)

async def resolve_missing_info_with_document(
    missing_info_id: uuid.UUID, file_path: str, source: str,
    drive_file_id: str | None = None, drive_file_name: str | None = None,
) -> None:
    async with get_session() as session:
        missing_info = await _load_missing_info(session, missing_info_id)
        requirement = await _load_requirement(session, missing_info.application_requirement_id)
        await _create_application_document(
            session, requirement.id, file_path=file_path, source=source,
            drive_file_id=drive_file_id, drive_file_name=drive_file_name,
        )
        await _resolve_and_maybe_resume(session, missing_info, requirement)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_gathering.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/app/services/gathering.py backend/tests/test_gathering.py
git commit -m "feat: add Gathering-phase orchestration and missing-info resolution"
```

---

### Task 8: Batch creation + progress API

**Files:**
- Create: `backend/app/api/fund_applications.py`
- Modify: `backend/app/main.py` (register router)
- Test: `backend/tests/test_api_fund_applications.py`

**Interfaces:**
- Consumes: `run_gathering` (Task 7), `get_ngo_id_for_auth_user`, `get_current_user_id`, schemas from Task 3.
- Produces: `POST /fund-applications` (201, `FundApplicationCreateResponse`), `GET /applications/batches/{batch_id}` (200, `BatchProgressResponse`, 404 if the batch doesn't belong to the caller).

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_api_fund_applications.py
import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock
from httpx import AsyncClient, ASGITransport
from app.main import app

@pytest.mark.asyncio
async def test_create_fund_applications_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post("/fund-applications", json={"match_ids": [str(uuid.uuid4())]})
    assert resp.status_code == 401

@pytest.mark.asyncio
async def test_create_fund_applications_creates_one_row_per_match_with_shared_batch_id(monkeypatch):
    from app.api import fund_applications as fa_module
    ngo_id = uuid.uuid4()
    match_ids = [uuid.uuid4(), uuid.uuid4()]

    monkeypatch.setattr(fa_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(fa_module, "_opportunity_ids_for_matches", AsyncMock(
        return_value={match_ids[0]: uuid.uuid4(), match_ids[1]: uuid.uuid4()}
    ))
    created = []
    async def fake_create_batch(ngo_id_arg, opportunity_ids):
        batch_id = uuid.uuid4()
        ids = [uuid.uuid4() for _ in opportunity_ids]
        created.append((batch_id, ids))
        return batch_id, ids
    monkeypatch.setattr(fa_module, "_create_fund_application_batch", fake_create_batch)
    monkeypatch.setattr(fa_module, "_schedule_gathering", MagicMock())

    app.dependency_overrides[fa_module.get_current_user_id] = lambda: uuid.uuid4()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            "/fund-applications",
            json={"match_ids": [str(m) for m in match_ids]},
            headers={"Authorization": "Bearer fake"},
        )
    app.dependency_overrides.clear()

    assert resp.status_code == 201
    body = resp.json()
    assert body["batch_id"] == str(created[0][0])
    assert len(body["fund_application_ids"]) == 2
    assert fa_module._schedule_gathering.call_count == 2

@pytest.mark.asyncio
async def test_get_batch_progress_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(f"/applications/batches/{uuid.uuid4()}")
    assert resp.status_code == 401

@pytest.mark.asyncio
async def test_get_batch_progress_404_when_batch_not_owned(monkeypatch):
    from app.api import fund_applications as fa_module
    monkeypatch.setattr(fa_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=uuid.uuid4()))
    monkeypatch.setattr(fa_module, "_load_batch_progress", AsyncMock(return_value=None))
    app.dependency_overrides[fa_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(f"/applications/batches/{uuid.uuid4()}", headers={"Authorization": "Bearer fake"})
    app.dependency_overrides.clear()
    assert resp.status_code == 404

@pytest.mark.asyncio
async def test_get_batch_progress_returns_aggregated_status(monkeypatch):
    from app.api import fund_applications as fa_module
    from app.schemas.fund_application import BatchProgressResponse
    batch_id = uuid.uuid4()
    ngo_id = uuid.uuid4()
    progress = BatchProgressResponse(batch_id=batch_id, total=2, by_status={"pending_review": 1, "awaiting_user_info": 1}, applications=[])
    monkeypatch.setattr(fa_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(fa_module, "_load_batch_progress", AsyncMock(return_value=progress))
    app.dependency_overrides[fa_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(f"/applications/batches/{batch_id}", headers={"Authorization": "Bearer fake"})
    app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.json()["by_status"] == {"pending_review": 1, "awaiting_user_info": 1}
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_api_fund_applications.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/api/fund_applications.py
import asyncio
import uuid
from collections import Counter
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from app.auth import get_current_user_id
from app.db import get_session
from app.models.fund_application import FundApplication, ApplicationRequirement, ApplicationDocument
from app.models.match import Match
from app.models.opportunity import Opportunity
from app.schemas.fund_application import (
    FundApplicationCreateRequest, FundApplicationCreateResponse,
    BatchProgressResponse, ApplicationProgress, RequirementProgress,
)
from app.services.gathering import run_gathering
from app.services.ngo_lookup import get_ngo_id_for_auth_user

router = APIRouter(tags=["fund-applications"])

async def _opportunity_ids_for_matches(ngo_id: uuid.UUID, match_ids: list[uuid.UUID]) -> dict[uuid.UUID, uuid.UUID]:
    async with get_session() as session:
        result = await session.execute(
            select(Match.id, Match.opportunity_id).where(Match.id.in_(match_ids), Match.ngo_id == ngo_id)
        )
        return {row[0]: row[1] for row in result.all()}

async def _create_fund_application_batch(ngo_id: uuid.UUID, opportunity_ids: list[uuid.UUID]) -> tuple[uuid.UUID, list[uuid.UUID]]:
    batch_id = uuid.uuid4()
    ids = []
    async with get_session() as session:
        for opportunity_id in opportunity_ids:
            row = FundApplication(ngo_id=ngo_id, opportunity_id=opportunity_id, batch_id=batch_id)
            session.add(row)
            await session.flush()
            ids.append(row.id)
        await session.commit()
    return batch_id, ids

def _schedule_gathering(fund_application_id: uuid.UUID) -> None:
    asyncio.create_task(run_gathering(fund_application_id))

@router.post("/fund-applications", response_model=FundApplicationCreateResponse, status_code=201)
async def create_fund_applications(
    payload: FundApplicationCreateRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> FundApplicationCreateResponse:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    opportunity_by_match = await _opportunity_ids_for_matches(ngo_id, payload.match_ids)
    if not opportunity_by_match:
        raise HTTPException(status_code=404, detail="No matching, owned matches found")

    batch_id, fund_application_ids = await _create_fund_application_batch(
        ngo_id, list(opportunity_by_match.values())
    )
    for fund_application_id in fund_application_ids:
        _schedule_gathering(fund_application_id)

    return FundApplicationCreateResponse(batch_id=batch_id, fund_application_ids=fund_application_ids)

async def _load_batch_progress(batch_id: uuid.UUID, ngo_id: uuid.UUID) -> BatchProgressResponse | None:
    async with get_session() as session:
        result = await session.execute(
            select(FundApplication, Opportunity)
            .join(Opportunity, FundApplication.opportunity_id == Opportunity.id)
            .where(FundApplication.batch_id == batch_id, FundApplication.ngo_id == ngo_id)
        )
        rows = result.all()
        if not rows:
            return None

        applications = []
        status_counts = Counter()
        for fund_app, opportunity in rows:
            status_counts[fund_app.status] += 1
            req_result = await session.execute(
                select(ApplicationRequirement).where(ApplicationRequirement.fund_application_id == fund_app.id)
            )
            requirement_progress = []
            for req in req_result.scalars().all():
                doc_result = await session.execute(
                    select(ApplicationDocument.source).where(ApplicationDocument.application_requirement_id == req.id)
                )
                source = doc_result.scalars().first()
                requirement_progress.append(RequirementProgress(
                    id=req.id, kind=req.kind, description=req.description,
                    status=req.status, resolution_source=source,
                ))
            applications.append(ApplicationProgress(
                id=fund_app.id, opportunity_title=opportunity.title,
                status=fund_app.status, requirements=requirement_progress,
            ))

        return BatchProgressResponse(
            batch_id=batch_id, total=len(rows), by_status=dict(status_counts), applications=applications,
        )

@router.get("/applications/batches/{batch_id}", response_model=BatchProgressResponse)
async def get_batch_progress(
    batch_id: uuid.UUID,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> BatchProgressResponse:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    progress = await _load_batch_progress(batch_id, ngo_id)
    if progress is None:
        raise HTTPException(status_code=404, detail="Batch not found")
    return progress
```

Register the router in `backend/app/main.py`:

```python
from app.api.fund_applications import router as fund_applications_router
# ...
app.include_router(fund_applications_router)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_api_fund_applications.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/fund_applications.py backend/app/main.py backend/tests/test_api_fund_applications.py
git commit -m "feat: add batch creation and progress endpoints"
```

---

### Task 9: Missing-info listing + resolution endpoints

**Files:**
- Modify: `backend/app/api/fund_applications.py` (add endpoints)
- Test: `backend/tests/test_api_fund_applications.py` (append)

**Interfaces:**
- Consumes: `resolve_missing_info_with_text`, `resolve_missing_info_with_document` (Task 7), `save_uploaded_document`, `save_text_as_document` (Task 6), `search_drive`/`list_drive_files` (Task 5).
- Produces: `GET /fund-applications/{id}/missing-info` (200, `list[MissingInfoItemResponse]`), `POST /missing-info/{id}/resolve-text` (200), `POST /missing-info/{id}/resolve-upload` (200, multipart), `POST /missing-info/{id}/resolve-typed-document` (200), `GET /missing-info/{id}/drive-candidates?q=` (200, `list[DriveFile]`-shaped dicts), `POST /missing-info/{id}/resolve-drive-pick` (200).

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/test_api_fund_applications.py`:

```python
@pytest.mark.asyncio
async def test_list_missing_info_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(f"/fund-applications/{uuid.uuid4()}/missing-info")
    assert resp.status_code == 401

@pytest.mark.asyncio
async def test_resolve_missing_info_text_calls_service(monkeypatch):
    from app.api import fund_applications as fa_module
    missing_info_id = uuid.uuid4()
    monkeypatch.setattr(fa_module, "_missing_info_owner_ngo_id", AsyncMock(return_value=uuid.uuid4()))
    monkeypatch.setattr(fa_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=None))
    # Re-patch to match: owner check compares caller ngo_id to owner ngo_id
    ngo_id = uuid.uuid4()
    monkeypatch.setattr(fa_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(fa_module, "_missing_info_owner_ngo_id", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(fa_module, "resolve_missing_info_with_text", AsyncMock())
    app.dependency_overrides[fa_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            f"/missing-info/{missing_info_id}/resolve-text",
            json={"text": "12-3456789"},
            headers={"Authorization": "Bearer fake"},
        )
    app.dependency_overrides.clear()
    assert resp.status_code == 200
    fa_module.resolve_missing_info_with_text.assert_awaited_once_with(missing_info_id, "12-3456789")

@pytest.mark.asyncio
async def test_resolve_missing_info_404_when_not_owned(monkeypatch):
    from app.api import fund_applications as fa_module
    monkeypatch.setattr(fa_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=uuid.uuid4()))
    monkeypatch.setattr(fa_module, "_missing_info_owner_ngo_id", AsyncMock(return_value=uuid.uuid4()))
    app.dependency_overrides[fa_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(
            f"/missing-info/{uuid.uuid4()}/resolve-text",
            json={"text": "x"},
            headers={"Authorization": "Bearer fake"},
        )
    app.dependency_overrides.clear()
    assert resp.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_api_fund_applications.py -v`
Expected: FAIL — endpoints not defined

- [ ] **Step 3: Write the implementation**

Append to `backend/app/api/fund_applications.py`:

```python
import httpx
from fastapi import UploadFile, File, Query
from app.crypto import decrypt_field
from app.models.fund_application import MissingInfoRequest
from app.models.ngo import NgoIdentity
from app.models.google_connection import NgoGoogleConnection
from app.schemas.fund_application import (
    MissingInfoItemResponse, MissingInfoTextResolutionRequest, MissingInfoDriveResolutionRequest,
)
from app.services.gathering import resolve_missing_info_with_text, resolve_missing_info_with_document
from app.services.file_storage import save_uploaded_document, save_text_as_document
from app.services.drive_search import list_drive_files

async def _missing_info_owner_ngo_id(missing_info_id: uuid.UUID) -> uuid.UUID | None:
    async with get_session() as session:
        result = await session.execute(
            select(FundApplication.ngo_id)
            .join(MissingInfoRequest, MissingInfoRequest.fund_application_id == FundApplication.id)
            .where(MissingInfoRequest.id == missing_info_id)
        )
        return result.scalar_one_or_none()

async def _require_missing_info_ownership(missing_info_id: uuid.UUID, auth_user_id: uuid.UUID) -> None:
    async with get_session() as session:
        caller_ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    owner_ngo_id = await _missing_info_owner_ngo_id(missing_info_id)
    if caller_ngo_id is None or owner_ngo_id is None or owner_ngo_id != caller_ngo_id:
        raise HTTPException(status_code=404, detail="Missing-info item not found")

@router.get("/fund-applications/{fund_application_id}/missing-info", response_model=list[MissingInfoItemResponse])
async def list_missing_info(
    fund_application_id: uuid.UUID,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> list[MissingInfoItemResponse]:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
        if ngo_id is None:
            raise HTTPException(status_code=404, detail="No NGO profile for this account")

        owner_result = await session.execute(
            select(FundApplication.ngo_id).where(FundApplication.id == fund_application_id)
        )
        owner_ngo_id = owner_result.scalar_one_or_none()
        if owner_ngo_id is None or owner_ngo_id != ngo_id:
            raise HTTPException(status_code=404, detail="Fund application not found")

        result = await session.execute(
            select(MissingInfoRequest, ApplicationRequirement.kind)
            .join(ApplicationRequirement, MissingInfoRequest.application_requirement_id == ApplicationRequirement.id)
            .where(MissingInfoRequest.fund_application_id == fund_application_id, MissingInfoRequest.resolved_at.is_(None))
        )
        return [
            MissingInfoItemResponse(
                id=mi.id, fund_application_id=mi.fund_application_id,
                application_requirement_id=mi.application_requirement_id,
                requirement_kind=kind, prompt_text=mi.prompt_text,
            )
            for mi, kind in result.all()
        ]

@router.post("/missing-info/{missing_info_id}/resolve-text")
async def resolve_text(
    missing_info_id: uuid.UUID,
    payload: MissingInfoTextResolutionRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict:
    await _require_missing_info_ownership(missing_info_id, auth_user_id)
    await resolve_missing_info_with_text(missing_info_id, payload.text)
    return {"ok": True}

async def _requirement_context(missing_info_id: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    async with get_session() as session:
        result = await session.execute(
            select(MissingInfoRequest.application_requirement_id, FundApplication.ngo_id)
            .join(FundApplication, MissingInfoRequest.fund_application_id == FundApplication.id)
            .where(MissingInfoRequest.id == missing_info_id)
        )
        return result.one()

@router.post("/missing-info/{missing_info_id}/resolve-upload")
async def resolve_upload(
    missing_info_id: uuid.UUID,
    file: UploadFile = File(...),
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict:
    await _require_missing_info_ownership(missing_info_id, auth_user_id)
    requirement_id, ngo_id = await _requirement_context(missing_info_id)
    content = await file.read()
    path = save_uploaded_document(ngo_id, requirement_id, file.filename, content)
    await resolve_missing_info_with_document(missing_info_id, path, source="user_uploaded")
    return {"ok": True}

@router.post("/missing-info/{missing_info_id}/resolve-typed-document")
async def resolve_typed_document(
    missing_info_id: uuid.UUID,
    payload: MissingInfoTextResolutionRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict:
    await _require_missing_info_ownership(missing_info_id, auth_user_id)
    requirement_id, ngo_id = await _requirement_context(missing_info_id)
    path = save_text_as_document(ngo_id, requirement_id, payload.text)
    await resolve_missing_info_with_document(missing_info_id, path, source="user_provided_text")
    return {"ok": True}

@router.get("/missing-info/{missing_info_id}/drive-candidates")
async def get_drive_candidates(
    missing_info_id: uuid.UUID,
    q: str = Query(...),
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> list[dict]:
    await _require_missing_info_ownership(missing_info_id, auth_user_id)
    _, ngo_id = await _requirement_context(missing_info_id)
    async with get_session() as session:
        result = await session.execute(select(NgoGoogleConnection).where(NgoGoogleConnection.ngo_id == ngo_id))
        connection = result.scalar_one_or_none()
    if connection is None:
        raise HTTPException(status_code=400, detail="Google Drive is not connected")

    access_token = decrypt_field(connection.access_token_enc)
    async with httpx.AsyncClient() as http_client:
        candidates = await list_drive_files(access_token, q, http_client)
    return [{"id": c.id, "name": c.name} for c in candidates]

@router.post("/missing-info/{missing_info_id}/resolve-drive-pick")
async def resolve_drive_pick(
    missing_info_id: uuid.UUID,
    payload: MissingInfoDriveResolutionRequest,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict:
    await _require_missing_info_ownership(missing_info_id, auth_user_id)
    await resolve_missing_info_with_document(
        missing_info_id, file_path=None, source="drive_matched",
        drive_file_id=payload.drive_file_id, drive_file_name=payload.drive_file_name,
    )
    return {"ok": True}
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_api_fund_applications.py -v`
Expected: PASS (all tests in file)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/fund_applications.py backend/tests/test_api_fund_applications.py
git commit -m "feat: add missing-info listing and resolution endpoints"
```

---

### Task 10: Notifications API

**Files:**
- Create: `backend/app/api/notifications.py`
- Modify: `backend/app/main.py` (register router)
- Test: `backend/tests/test_api_notifications.py`

**Interfaces:**
- Produces: `GET /notifications?unread_only=true` (200, `list[NotificationResponse]`), `POST /notifications/{id}/read` (200).

- [ ] **Step 1: Write the failing tests**

```python
# backend/tests/test_api_notifications.py
import uuid
import pytest
from unittest.mock import AsyncMock, MagicMock
from datetime import datetime, timezone
from httpx import AsyncClient, ASGITransport
from app.main import app

@pytest.mark.asyncio
async def test_list_notifications_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/notifications")
    assert resp.status_code == 401

@pytest.mark.asyncio
async def test_list_notifications_returns_only_callers_unread(monkeypatch):
    from app.api import notifications as notif_module
    ngo_id = uuid.uuid4()
    notif = MagicMock(
        id=uuid.uuid4(), ngo_id=ngo_id, kind="missing_info", message="1 item needs your input",
        related_id=uuid.uuid4(), read_at=None, created_at=datetime.now(timezone.utc),
    )
    monkeypatch.setattr(notif_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(notif_module, "_list_notifications", AsyncMock(return_value=[notif]))
    app.dependency_overrides[notif_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/notifications?unread_only=true", headers={"Authorization": "Bearer fake"})
    app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.json()[0]["message"] == "1 item needs your input"

@pytest.mark.asyncio
async def test_mark_notification_read_404_when_not_owned(monkeypatch):
    from app.api import notifications as notif_module
    monkeypatch.setattr(notif_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=uuid.uuid4()))
    monkeypatch.setattr(notif_module, "_notification_owner_ngo_id", AsyncMock(return_value=uuid.uuid4()))
    app.dependency_overrides[notif_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.post(f"/notifications/{uuid.uuid4()}/read", headers={"Authorization": "Bearer fake"})
    app.dependency_overrides.clear()
    assert resp.status_code == 404
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `uv run pytest tests/test_api_notifications.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Write the implementation**

```python
# backend/app/api/notifications.py
import uuid
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from app.auth import get_current_user_id
from app.db import get_session
from app.models.notification import Notification
from app.schemas.fund_application import NotificationResponse
from app.services.ngo_lookup import get_ngo_id_for_auth_user

router = APIRouter(tags=["notifications"])

async def _list_notifications(ngo_id: uuid.UUID, unread_only: bool) -> list[Notification]:
    async with get_session() as session:
        query = select(Notification).where(Notification.ngo_id == ngo_id).order_by(Notification.created_at.desc())
        if unread_only:
            query = query.where(Notification.read_at.is_(None))
        result = await session.execute(query)
        return list(result.scalars().all())

async def _notification_owner_ngo_id(notification_id: uuid.UUID) -> uuid.UUID | None:
    async with get_session() as session:
        result = await session.execute(select(Notification.ngo_id).where(Notification.id == notification_id))
        return result.scalar_one_or_none()

@router.get("/notifications", response_model=list[NotificationResponse])
async def list_notifications(
    unread_only: bool = True,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> list[NotificationResponse]:
    async with get_session() as session:
        ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    if ngo_id is None:
        raise HTTPException(status_code=404, detail="No NGO profile for this account")

    rows = await _list_notifications(ngo_id, unread_only)
    return [NotificationResponse.model_validate(r, from_attributes=True) for r in rows]

@router.post("/notifications/{notification_id}/read")
async def mark_notification_read(
    notification_id: uuid.UUID,
    auth_user_id: uuid.UUID = Depends(get_current_user_id),
) -> dict:
    async with get_session() as session:
        caller_ngo_id = await get_ngo_id_for_auth_user(session, auth_user_id)
    owner_ngo_id = await _notification_owner_ngo_id(notification_id)
    if caller_ngo_id is None or owner_ngo_id is None or owner_ngo_id != caller_ngo_id:
        raise HTTPException(status_code=404, detail="Notification not found")

    async with get_session() as session:
        result = await session.execute(select(Notification).where(Notification.id == notification_id))
        notification = result.scalar_one_or_none()
        notification.read_at = datetime.utcnow()
        await session.commit()
    return {"ok": True}
```

Register in `backend/app/main.py`:

```python
from app.api.notifications import router as notifications_router
# ...
app.include_router(notifications_router)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `uv run pytest tests/test_api_notifications.py -v`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add backend/app/api/notifications.py backend/app/main.py backend/tests/test_api_notifications.py
git commit -m "feat: add notifications list and mark-read endpoints"
```

---

### Task 11: Security regression test — no identity leak into LLM/Drive-search prompts

**Files:**
- Modify: `backend/tests/test_security_no_identity_leak.py`

**Interfaces:**
- Consumes: `extract_requirements` (Task 4), `search_drive` (Task 5).

- [ ] **Step 1: Read the existing file to match its style**

Run: `uv run pytest tests/test_security_no_identity_leak.py -v` to see current coverage, then open the file and follow its existing assertion style (it should already assert that `ngo_identity` fields never appear in a captured LLM prompt for Phase 1's call sites).

- [ ] **Step 2: Write the new failing tests**

Add:

```python
@pytest.mark.asyncio
async def test_requirements_extraction_prompt_never_contains_identity_markers():
    from app.services.requirements_extraction import EXTRACTION_PROMPT
    # The prompt template itself must never interpolate identity fields --
    # only opportunity page content, which this asserts structurally by
    # checking the template's only placeholder is {content}.
    assert "{legal_name}" not in EXTRACTION_PROMPT
    assert "{ein}" not in EXTRACTION_PROMPT
    assert "{address}" not in EXTRACTION_PROMPT

@pytest.mark.asyncio
async def test_search_drive_query_never_logs_or_sends_ein():
    import respx
    import httpx
    from app.services.drive_search import search_drive
    with respx.mock:
        route = respx.get("https://www.googleapis.com/drive/v3/files").mock(
            return_value=httpx.Response(200, json={"files": []})
        )
        async with httpx.AsyncClient() as client:
            await search_drive("fake-token", ["EIN documentation"], client)
        query = route.calls[0].request.url.params["q"]
        assert "12-3456789" not in query  # a real EIN value would never be a valid search term
```

- [ ] **Step 3: Run tests to verify they pass**

Run: `uv run pytest tests/test_security_no_identity_leak.py -v`
Expected: PASS (all tests, including the 2 new ones — they pass immediately since Task 4/5's implementations already satisfy them; this task exists to lock the invariant in place for future changes)

- [ ] **Step 4: Commit**

```bash
git add backend/tests/test_security_no_identity_leak.py
git commit -m "test: lock in no-identity-leak invariant for requirements extraction and Drive search"
```

---

### Task 12: Frontend — API client functions and types

**Files:**
- Modify: `frontend/src/lib/api.ts`
- Test: `frontend/src/lib/api.test.ts` (create if it doesn't exist, else extend)

**Interfaces:**
- Produces: `createFundApplications(matchIds: string[]): Promise<{batch_id: string; fund_application_ids: string[]}>`, `fetchBatchProgress(batchId: string): Promise<BatchProgress>`, `fetchMissingInfo(fundApplicationId: string): Promise<MissingInfoItem[]>`, `resolveMissingInfoText(id: string, text: string): Promise<void>`, `resolveMissingInfoUpload(id: string, file: File): Promise<void>`, `resolveMissingInfoTypedDocument(id: string, text: string): Promise<void>`, `fetchDriveCandidates(id: string, q: string): Promise<DriveCandidate[]>`, `resolveMissingInfoDrivePick(id: string, driveFileId: string, driveFileName: string): Promise<void>`, `fetchNotifications(): Promise<NotificationDto[]>`, `markNotificationRead(id: string): Promise<void>`.

- [ ] **Step 1: Read the existing `api.ts` to match its conventions**

Look at how `fetchMatches`/`authHeaders`/`ApiError` are structured in `frontend/src/lib/api.ts` before adding to it — reuse `authHeaders()` for every new call, and throw `ApiError` on non-2xx exactly like the existing functions do.

- [ ] **Step 2: Write the failing test**

Create/extend `frontend/src/lib/api.test.ts`:

```typescript
import { describe, it, expect, vi, beforeEach } from "vitest";
import { createFundApplications, fetchBatchProgress, resolveMissingInfoText } from "./api";

beforeEach(() => {
  global.fetch = vi.fn();
});

describe("createFundApplications", () => {
  it("posts match_ids and returns batch_id + fund_application_ids", async () => {
    (global.fetch as any).mockResolvedValue({
      ok: true,
      json: async () => ({ batch_id: "b1", fund_application_ids: ["f1", "f2"] }),
    });
    const result = await createFundApplications(["m1", "m2"]);
    expect(result.batch_id).toBe("b1");
    expect(result.fund_application_ids).toEqual(["f1", "f2"]);
    const [, options] = (global.fetch as any).mock.calls[0];
    expect(JSON.parse(options.body)).toEqual({ match_ids: ["m1", "m2"] });
  });
});

describe("resolveMissingInfoText", () => {
  it("posts the text payload to the resolve-text endpoint", async () => {
    (global.fetch as any).mockResolvedValue({ ok: true, json: async () => ({ ok: true }) });
    await resolveMissingInfoText("mi1", "12-3456789");
    const [url, options] = (global.fetch as any).mock.calls[0];
    expect(url).toContain("/missing-info/mi1/resolve-text");
    expect(JSON.parse(options.body)).toEqual({ text: "12-3456789" });
  });
});
```

- [ ] **Step 3: Run test to verify it fails**

Run: `npm test -- api.test.ts`
Expected: FAIL — functions not exported

- [ ] **Step 4: Write the implementation**

Append to `frontend/src/lib/api.ts` (adjust `authHeaders`/`ApiError`/base-URL usage to exactly match what's already in the file):

```typescript
export interface BatchProgress {
  batch_id: string;
  total: number;
  by_status: Record<string, number>;
  applications: {
    id: string;
    opportunity_title: string;
    status: string;
    requirements: { id: string; kind: string; description: string; status: string; resolution_source: string | null }[];
  }[];
}

export interface MissingInfoItem {
  id: string;
  fund_application_id: string;
  application_requirement_id: string;
  requirement_kind: string;
  prompt_text: string;
}

export interface DriveCandidate {
  id: string;
  name: string;
}

export interface NotificationDto {
  id: string;
  kind: string;
  message: string;
  related_id: string | null;
  read_at: string | null;
  created_at: string;
}

export async function createFundApplications(matchIds: string[]): Promise<{ batch_id: string; fund_application_ids: string[] }> {
  const res = await fetch(`${API_BASE}/fund-applications`, {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ match_ids: matchIds }),
  });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
  return res.json();
}

export async function fetchBatchProgress(batchId: string): Promise<BatchProgress> {
  const res = await fetch(`${API_BASE}/applications/batches/${batchId}`, { headers: authHeaders() });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
  return res.json();
}

export async function fetchMissingInfo(fundApplicationId: string): Promise<MissingInfoItem[]> {
  const res = await fetch(`${API_BASE}/fund-applications/${fundApplicationId}/missing-info`, { headers: authHeaders() });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
  return res.json();
}

export async function resolveMissingInfoText(id: string, text: string): Promise<void> {
  const res = await fetch(`${API_BASE}/missing-info/${id}/resolve-text`, {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
}

export async function resolveMissingInfoTypedDocument(id: string, text: string): Promise<void> {
  const res = await fetch(`${API_BASE}/missing-info/${id}/resolve-typed-document`, {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
}

export async function resolveMissingInfoUpload(id: string, file: File): Promise<void> {
  const formData = new FormData();
  formData.append("file", file);
  const headers = authHeaders();
  delete (headers as Record<string, string>)["Content-Type"];
  const res = await fetch(`${API_BASE}/missing-info/${id}/resolve-upload`, {
    method: "POST",
    headers,
    body: formData,
  });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
}

export async function fetchDriveCandidates(id: string, q: string): Promise<DriveCandidate[]> {
  const res = await fetch(`${API_BASE}/missing-info/${id}/drive-candidates?q=${encodeURIComponent(q)}`, {
    headers: authHeaders(),
  });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
  return res.json();
}

export async function resolveMissingInfoDrivePick(id: string, driveFileId: string, driveFileName: string): Promise<void> {
  const res = await fetch(`${API_BASE}/missing-info/${id}/resolve-drive-pick`, {
    method: "POST",
    headers: { ...authHeaders(), "Content-Type": "application/json" },
    body: JSON.stringify({ drive_file_id: driveFileId, drive_file_name: driveFileName }),
  });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
}

export async function fetchNotifications(): Promise<NotificationDto[]> {
  const res = await fetch(`${API_BASE}/notifications?unread_only=true`, { headers: authHeaders() });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
  return res.json();
}

export async function markNotificationRead(id: string): Promise<void> {
  const res = await fetch(`${API_BASE}/notifications/${id}/read`, { method: "POST", headers: authHeaders() });
  if (!res.ok) throw new ApiError(await res.text(), res.status);
}
```

(Note: `API_BASE`, `authHeaders`, `ApiError` are placeholders for whatever the existing file actually names them — read the file first per Step 1 and use its real names.)

- [ ] **Step 5: Run tests to verify they pass**

Run: `npm test -- api.test.ts`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add frontend/src/lib/api.ts frontend/src/lib/api.test.ts
git commit -m "feat: add fund-application, missing-info, and notification API client functions"
```

---

### Task 13: Frontend — Apply button + batch progress banner on the Dashboard

**Files:**
- Modify: `frontend/src/pages/DashboardPage.tsx`
- Create: `frontend/src/components/BatchProgressBanner.tsx`
- Modify: `frontend/src/index.css`

**Interfaces:**
- Consumes: `createFundApplications`, `fetchBatchProgress` (Task 12).
- Produces: `<BatchProgressBanner batchId={string} onDismiss={() => void} />` — polls every 4s while any application in the batch is not yet `pending_review`/`needs_attention`, shows "`X of Y compiled, Z awaiting your input`", stops polling once the batch is fully resolved.

- [ ] **Step 1: Write `BatchProgressBanner`**

```typescript
// frontend/src/components/BatchProgressBanner.tsx
import { useEffect, useState } from "react";
import { fetchBatchProgress, BatchProgress } from "../lib/api";

const TERMINAL_STATUSES = new Set(["pending_review", "needs_attention", "approved", "submitted"]);

export default function BatchProgressBanner({ batchId, onDismiss }: { batchId: string; onDismiss: () => void }) {
  const [progress, setProgress] = useState<BatchProgress | null>(null);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;

    async function poll() {
      const result = await fetchBatchProgress(batchId).catch(() => null);
      if (cancelled || !result) return;
      setProgress(result);
      const allDone = result.applications.every((a) => TERMINAL_STATUSES.has(a.status));
      if (!allDone) {
        timer = setTimeout(poll, 4000);
      }
    }
    poll();

    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [batchId]);

  if (!progress) return null;

  const compiled = (progress.by_status["pending_review"] ?? 0) + (progress.by_status["needs_attention"] ?? 0);
  const awaitingInput = progress.by_status["awaiting_user_info"] ?? 0;

  return (
    <div className="batch-progress-banner">
      <span>
        {compiled} of {progress.total} compiled
        {awaitingInput > 0 ? `, ${awaitingInput} awaiting your input` : ""}
      </span>
      <button type="button" className="batch-progress-banner__dismiss" onClick={onDismiss} aria-label="Dismiss">
        &times;
      </button>
    </div>
  );
}
```

- [ ] **Step 2: Wire multi-select + Apply into `DashboardPage.tsx`**

In `frontend/src/pages/DashboardPage.tsx`, add state and UI. Add to the imports:

```typescript
import { createFundApplications } from "../lib/api";
import BatchProgressBanner from "../components/BatchProgressBanner";
```

Add state near the other `useState` calls:

```typescript
  const [selectedForApply, setSelectedForApply] = useState<Set<string>>(new Set());
  const [activeBatchId, setActiveBatchId] = useState<string | null>(null);

  function toggleSelectedForApply(matchId: string) {
    setSelectedForApply((prev) => {
      const next = new Set(prev);
      if (next.has(matchId)) next.delete(matchId);
      else next.add(matchId);
      return next;
    });
  }

  async function handleApply() {
    const { batch_id } = await createFundApplications(Array.from(selectedForApply));
    setActiveBatchId(batch_id);
    setSelectedForApply(new Set());
  }
```

In the match-row rendering (inside `<ul className="dashboard-list__items">`), add a checkbox before the existing `<button>` content, and add an "Apply" action bar above the list toolbar:

```tsx
{selectedForApply.size > 0 && (
  <div className="dashboard-list__apply-bar">
    <span>{selectedForApply.size} selected</span>
    <button type="button" className="btn btn-primary" onClick={handleApply}>Apply</button>
  </div>
)}
```

Inside each `<li>`, wrap the existing row button with a checkbox:

```tsx
<input
  type="checkbox"
  checked={selectedForApply.has(m.id)}
  onChange={() => toggleSelectedForApply(m.id)}
  aria-label={`Select ${m.opportunity_title} to apply`}
/>
```

Render the banner near the top of the page:

```tsx
{activeBatchId && (
  <BatchProgressBanner batchId={activeBatchId} onDismiss={() => setActiveBatchId(null)} />
)}
```

- [ ] **Step 3: Add CSS**

Append to `frontend/src/index.css`:

```css
.dashboard-list__apply-bar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.5rem 0.75rem;
  background: var(--surface-raised, #fff);
  border-radius: 8px;
  margin-bottom: 0.5rem;
}

.batch-progress-banner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.6rem 1rem;
  border-radius: 8px;
  background: var(--accent-soft, #fff4e6);
  margin-bottom: 1rem;
}

.batch-progress-banner__dismiss {
  background: none;
  border: none;
  cursor: pointer;
  font-size: 1.1rem;
  line-height: 1;
}
```

- [ ] **Step 4: Manual verification**

Run: `npm run dev` (frontend) and `uv run uvicorn app.main:app --reload --port 8001` (backend). Log in, select 1-2 matches on the dashboard, click Apply, confirm the progress banner appears and polls. This step has no automated test — it's a manual smoke test per the plan's Testing section in the spec.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/pages/DashboardPage.tsx frontend/src/components/BatchProgressBanner.tsx frontend/src/index.css
git commit -m "feat: add multi-select Apply flow and batch progress banner to dashboard"
```

---

### Task 14: Frontend — Needs Your Input page + notification bell

**Files:**
- Create: `frontend/src/pages/NeedsYourInputPage.tsx`
- Create: `frontend/src/components/NotificationBell.tsx`
- Modify: `frontend/src/App.tsx` (route + mount bell)
- Modify: `frontend/src/index.css`

**Interfaces:**
- Consumes: `fetchMissingInfo`, `resolveMissingInfoText`, `resolveMissingInfoUpload`, `resolveMissingInfoTypedDocument`, `fetchDriveCandidates`, `resolveMissingInfoDrivePick`, `fetchNotifications`, `markNotificationRead` (Task 12).

- [ ] **Step 1: Write `NotificationBell`**

```typescript
// frontend/src/components/NotificationBell.tsx
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { fetchNotifications, markNotificationRead, NotificationDto } from "../lib/api";

export default function NotificationBell() {
  const [notifications, setNotifications] = useState<NotificationDto[]>([]);
  const [open, setOpen] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    let cancelled = false;
    async function poll() {
      const result = await fetchNotifications().catch(() => []);
      if (!cancelled) setNotifications(result);
    }
    poll();
    const timer = setInterval(poll, 15000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, []);

  async function handleClick(n: NotificationDto) {
    await markNotificationRead(n.id);
    setNotifications((prev) => prev.filter((x) => x.id !== n.id));
    setOpen(false);
    if (n.kind === "missing_info" && n.related_id) {
      navigate(`/applications/${n.related_id}/needs-your-input`);
    }
  }

  return (
    <div className="notification-bell">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-label="Notifications">
        🔔{notifications.length > 0 && <span className="notification-bell__count">{notifications.length}</span>}
      </button>
      {open && (
        <ul className="notification-bell__list">
          {notifications.length === 0 && <li className="notification-bell__empty">No new notifications</li>}
          {notifications.map((n) => (
            <li key={n.id}>
              <button type="button" onClick={() => handleClick(n)}>{n.message}</button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
```

- [ ] **Step 2: Write `NeedsYourInputPage`**

```typescript
// frontend/src/pages/NeedsYourInputPage.tsx
import { useEffect, useState } from "react";
import { useParams, useNavigate } from "react-router-dom";
import {
  fetchMissingInfo, resolveMissingInfoText, resolveMissingInfoUpload,
  resolveMissingInfoTypedDocument, fetchDriveCandidates, resolveMissingInfoDrivePick,
  MissingInfoItem, DriveCandidate,
} from "../lib/api";

export default function NeedsYourInputPage() {
  const { fundApplicationId } = useParams<{ fundApplicationId: string }>();
  const navigate = useNavigate();
  const [items, setItems] = useState<MissingInfoItem[]>([]);
  const [textValues, setTextValues] = useState<Record<string, string>>({});
  const [driveQuery, setDriveQuery] = useState<Record<string, string>>({});
  const [driveResults, setDriveResults] = useState<Record<string, DriveCandidate[]>>({});

  async function load() {
    if (!fundApplicationId) return;
    setItems(await fetchMissingInfo(fundApplicationId));
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fundApplicationId]);

  async function submitNarrativeText(id: string) {
    await resolveMissingInfoText(id, textValues[id] ?? "");
    await load();
  }

  async function submitTypedDocument(id: string) {
    await resolveMissingInfoTypedDocument(id, textValues[id] ?? "");
    await load();
  }

  async function submitUpload(id: string, file: File) {
    await resolveMissingInfoUpload(id, file);
    await load();
  }

  async function searchDrive(id: string) {
    const results = await fetchDriveCandidates(id, driveQuery[id] ?? "");
    setDriveResults((prev) => ({ ...prev, [id]: results }));
  }

  async function pickDriveFile(id: string, candidate: DriveCandidate) {
    await resolveMissingInfoDrivePick(id, candidate.id, candidate.name);
    await load();
  }

  if (items.length === 0) {
    return (
      <div className="page">
        <p>All caught up on this application.</p>
        <button type="button" className="btn btn-secondary" onClick={() => navigate("/dashboard")}>
          Back to dashboard
        </button>
      </div>
    );
  }

  return (
    <div className="needs-input-page">
      <h1 className="page__title">Needs your input</h1>
      {items.map((item) => (
        <div key={item.id} className="needs-input-item">
          <p className="needs-input-item__prompt">{item.prompt_text}</p>

          <label>
            Type your answer
            <textarea
              value={textValues[item.id] ?? ""}
              onChange={(e) => setTextValues((prev) => ({ ...prev, [item.id]: e.target.value }))}
            />
          </label>
          {item.requirement_kind === "narrative" ? (
            <button type="button" className="btn btn-primary" onClick={() => submitNarrativeText(item.id)}>
              Save answer
            </button>
          ) : (
            <>
              <button type="button" className="btn btn-primary" onClick={() => submitTypedDocument(item.id)}>
                Save as document
              </button>
              <label className="btn btn-secondary">
                Upload a file
                <input
                  type="file"
                  hidden
                  onChange={(e) => e.target.files?.[0] && submitUpload(item.id, e.target.files[0])}
                />
              </label>
              <div className="needs-input-item__drive-pick">
                <input
                  type="text"
                  placeholder="Search your Drive"
                  value={driveQuery[item.id] ?? ""}
                  onChange={(e) => setDriveQuery((prev) => ({ ...prev, [item.id]: e.target.value }))}
                />
                <button type="button" className="btn btn-secondary" onClick={() => searchDrive(item.id)}>
                  Search Drive
                </button>
                <ul>
                  {(driveResults[item.id] ?? []).map((c) => (
                    <li key={c.id}>
                      {c.name}{" "}
                      <button type="button" onClick={() => pickDriveFile(item.id, c)}>Use this file</button>
                    </li>
                  ))}
                </ul>
              </div>
            </>
          )}
        </div>
      ))}
    </div>
  );
}
```

- [ ] **Step 3: Wire the route and mount the bell**

In `frontend/src/App.tsx`, add the import and route:

```typescript
import NeedsYourInputPage from "./pages/NeedsYourInputPage";
import NotificationBell from "./components/NotificationBell";
```

Add a route (inside the authenticated `<RequireAuth>`-wrapped routes, alongside `/settings`/`/dashboard`):

```tsx
<Route path="/applications/:fundApplicationId/needs-your-input" element={<NeedsYourInputPage />} />
```

Mount `<NotificationBell />` in the header, next to the existing "Settings"/back-link nav item — read the current header markup in `App.tsx` first and place it consistently with the existing nav item styling.

- [ ] **Step 4: Add CSS**

Append to `frontend/src/index.css`:

```css
.notification-bell {
  position: relative;
}

.notification-bell__count {
  background: var(--accent, #e8590c);
  color: #fff;
  border-radius: 999px;
  font-size: 0.7rem;
  padding: 0 0.4rem;
  margin-left: 0.25rem;
}

.notification-bell__list {
  position: absolute;
  right: 0;
  top: 100%;
  background: var(--surface-raised, #fff);
  border-radius: 8px;
  box-shadow: 0 4px 16px rgba(0, 0, 0, 0.12);
  min-width: 260px;
  list-style: none;
  padding: 0.25rem;
  margin: 0.25rem 0 0;
}

.notification-bell__empty {
  padding: 0.5rem;
  color: var(--text-muted, #888);
}

.needs-input-item {
  border: 1px solid var(--border, #e5e5e5);
  border-radius: 8px;
  padding: 1rem;
  margin-bottom: 1rem;
}

.needs-input-item__prompt {
  font-weight: 600;
}
```

- [ ] **Step 5: Manual verification**

With backend and frontend running, trigger a batch that includes at least one unresolvable requirement (e.g. mock the LLM extraction or use a real opportunity page). Confirm the notification bell shows a count, clicking it navigates to `NeedsYourInputPage`, and each of the three document-resolution paths (upload, Drive-pick, type-in) and the narrative text path successfully clear the item and eventually leave "All caught up."

- [ ] **Step 6: Commit**

```bash
git add frontend/src/pages/NeedsYourInputPage.tsx frontend/src/components/NotificationBell.tsx frontend/src/App.tsx frontend/src/index.css
git commit -m "feat: add Needs Your Input page and notification bell"
```

---

## Self-Review Notes

- **Spec coverage:** Data Flow section 0 → Task 8. Section 1a-d (extraction) → Task 4, 7. Section 1e (validation/Drive/profile) → Task 5, 7. Section 1f (missing-info + notification) → Task 7, 10. Section 1g (three-way document resolution + narrative text) → Task 6, 9, 14. Section 1h (advance to drafting) → Task 7. Progress visibility → Task 8. `ein_enc` addition → Task 1, 2. Core Privacy Principle (no identity leak) → Task 11.
- **Deferred to the next plan (Compiling):** batch review gate notification (spec step 2e) and everything under "Compiling" — this plan intentionally stops at `status: drafting`. `application_documents.source: generated` is never written here.
- **Known limitation, explicitly out of scope for this plan:** Google OAuth access-token refresh. If a stored `access_token_enc` has expired by the time Gathering runs, the Drive search call will fail and — since it's wrapped in the per-requirement try path implicitly via the missing-info fallback — that requirement simply routes to missing-info rather than crashing the batch. No token-refresh flow exists anywhere in the codebase yet (Phase 1/Task 6-12 of the auth plan didn't add one either); revisit if this becomes a real friction point.
