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
