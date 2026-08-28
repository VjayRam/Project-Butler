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


@pytest.mark.asyncio
async def test_get_profile_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/profile")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_get_profile_404_when_no_profile(monkeypatch):
    from app.api import ngo as ngo_module
    monkeypatch.setattr(ngo_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=None))
    app.dependency_overrides[ngo_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/profile", headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_profile_returns_decrypted_fields_never_raw_ein(monkeypatch):
    from app.api import ngo as ngo_module
    from app.schemas.ngo import NgoProfileResponse

    ngo_id = uuid.uuid4()
    monkeypatch.setattr(ngo_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    fake_response = NgoProfileResponse(
        legal_name="Acme Foundation",
        has_ein=True,
        address="123 Main St",
        contact_email="hi@acme.org",
        contact_phone=None,
        exact_budget=None,
        website="https://acme.org",
        mission_statement="We help.",
        cause_area="environment",
        geography_bucket="US-CA",
        org_type="501c3",
        budget_range="100k-500k",
        org_size_bucket="1-10",
        past_grants=None,
    )
    monkeypatch.setattr(ngo_module, "fetch_ngo_profile", AsyncMock(return_value=fake_response))
    app.dependency_overrides[ngo_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/profile", headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 200
    body = resp.json()
    assert body["legal_name"] == "Acme Foundation"
    assert body["has_ein"] is True
    assert body["address"] == "123 Main St"
    assert "ein" not in body


@pytest.mark.asyncio
async def test_fetch_ngo_profile_decrypts_identity_fields(monkeypatch):
    from app.api import ngo as ngo_module
    from app.models.ngo import NgoMatchingProfile, NgoIdentity
    from app.crypto import encrypt_field, hash_field

    ngo_id = uuid.uuid4()
    profile = NgoMatchingProfile(
        ngo_id=ngo_id,
        mission_statement="We help.",
        cause_area="environment",
        geography_bucket="US-CA",
        org_type="501c3",
        budget_range="100k-500k",
        org_size_bucket="1-10",
        website="https://acme.org",
    )
    identity = NgoIdentity(
        ngo_id=ngo_id,
        legal_name_enc=encrypt_field("Acme Foundation"),
        ein_hash=hash_field("12-3456789"),
        address_enc=encrypt_field("123 Main St"),
        contact_email_enc=encrypt_field("hi@acme.org"),
    )

    profile_result = MagicMock()
    profile_result.scalar_one_or_none.return_value = profile
    identity_result = MagicMock()
    identity_result.scalar_one_or_none.return_value = identity

    session = MagicMock()
    session.execute = AsyncMock(side_effect=[profile_result, identity_result])

    @asynccontextmanager
    async def fake_get_session():
        yield session

    monkeypatch.setattr(ngo_module, "get_session", fake_get_session)

    result = await ngo_module.fetch_ngo_profile(ngo_id)

    assert result.legal_name == "Acme Foundation"
    assert result.has_ein is True
    assert result.address == "123 Main St"
    assert result.contact_email == "hi@acme.org"
    assert result.contact_phone is None


@pytest.mark.asyncio
async def test_patch_profile_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch("/ngos/me/profile", json=PAYLOAD)
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_patch_profile_404_when_no_profile(monkeypatch):
    from app.api import ngo as ngo_module
    monkeypatch.setattr(ngo_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=None))
    app.dependency_overrides[ngo_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch("/ngos/me/profile", json=PAYLOAD, headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_patch_profile_calls_update_with_resolved_ngo_id(monkeypatch):
    from app.api import ngo as ngo_module
    ngo_id = uuid.uuid4()
    monkeypatch.setattr(ngo_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))

    saved = {}

    async def fake_update(ngo_id_arg, payload):
        saved["ngo_id"] = ngo_id_arg
        saved["mission_statement"] = payload.mission_statement

    monkeypatch.setattr(ngo_module, "update_ngo_profile", fake_update)
    app.dependency_overrides[ngo_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch("/ngos/me/profile", json=PAYLOAD, headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert saved["ngo_id"] == ngo_id
    assert saved["mission_statement"] == PAYLOAD["mission_statement"]


@pytest.mark.asyncio
async def test_update_ngo_profile_re_encrypts_and_refreshes_embedding(monkeypatch):
    from app.api import ngo as ngo_module
    from app.models.ngo import NgoMatchingProfile, NgoIdentity
    from app.schemas.ngo import NgoProfileUpdateRequest
    from app.crypto import encrypt_field, hash_field

    ngo_id = uuid.uuid4()
    profile = NgoMatchingProfile(
        ngo_id=ngo_id,
        mission_statement="Old mission.",
        cause_area="environment",
        geography_bucket="US-CA",
        org_type="501c3",
        budget_range="100k-500k",
        org_size_bucket="1-10",
        profile_embedding=[0.0] * 384,
    )
    identity = NgoIdentity(
        ngo_id=ngo_id,
        legal_name_enc=encrypt_field("Old Name"),
        ein_hash=hash_field("11-1111111"),
    )

    profile_result = MagicMock()
    profile_result.scalar_one_or_none.return_value = profile
    identity_result = MagicMock()
    identity_result.scalar_one_or_none.return_value = identity

    session = MagicMock()
    session.execute = AsyncMock(side_effect=[profile_result, identity_result])
    session.commit = AsyncMock()

    @asynccontextmanager
    async def fake_get_session():
        yield session

    monkeypatch.setattr(ngo_module, "get_session", fake_get_session)
    monkeypatch.setattr(ngo_module, "assign_cluster", AsyncMock(return_value="cluster-1"))

    payload = NgoProfileUpdateRequest(
        legal_name="New Name",
        address="456 New St",
        mission_statement="New mission statement.",
        cause_area="education",
        geography_bucket="US-TX",
        org_type="501c3",
        budget_range="500k-1m",
        org_size_bucket="10-50",
    )

    await ngo_module.update_ngo_profile(ngo_id, payload)

    assert profile.mission_statement == "New mission statement."
    assert profile.cause_area == "education"
    assert profile.cluster_id == "cluster-1"
    assert any(v != 0.0 for v in profile.profile_embedding)
    from app.crypto import decrypt_field
    assert decrypt_field(identity.legal_name_enc) == "New Name"
    assert decrypt_field(identity.address_enc) == "456 New St"
    # EIN not supplied in this update -> existing hash must be left untouched.
    assert identity.ein_hash == hash_field("11-1111111")
    assert session.commit.called


@pytest.mark.asyncio
async def test_update_ngo_profile_rehashes_ein_when_provided(monkeypatch):
    from app.api import ngo as ngo_module
    from app.models.ngo import NgoMatchingProfile, NgoIdentity
    from app.schemas.ngo import NgoProfileUpdateRequest
    from app.crypto import encrypt_field, hash_field

    ngo_id = uuid.uuid4()
    profile = NgoMatchingProfile(
        ngo_id=ngo_id,
        mission_statement="Mission.",
        cause_area="environment",
        geography_bucket="US-CA",
        org_type="501c3",
        budget_range="100k-500k",
        org_size_bucket="1-10",
    )
    identity = NgoIdentity(
        ngo_id=ngo_id,
        legal_name_enc=encrypt_field("Acme"),
        ein_hash=hash_field("11-1111111"),
    )

    profile_result = MagicMock()
    profile_result.scalar_one_or_none.return_value = profile
    identity_result = MagicMock()
    identity_result.scalar_one_or_none.return_value = identity

    session = MagicMock()
    session.execute = AsyncMock(side_effect=[profile_result, identity_result])
    session.commit = AsyncMock()

    @asynccontextmanager
    async def fake_get_session():
        yield session

    monkeypatch.setattr(ngo_module, "get_session", fake_get_session)
    monkeypatch.setattr(ngo_module, "assign_cluster", AsyncMock(return_value="cluster-1"))

    payload = NgoProfileUpdateRequest(
        legal_name="Acme",
        ein="22-2222222",
        mission_statement="Mission.",
        cause_area="environment",
        geography_bucket="US-CA",
        org_type="501c3",
        budget_range="100k-500k",
        org_size_bucket="1-10",
    )

    await ngo_module.update_ngo_profile(ngo_id, payload)

    assert identity.ein_hash == hash_field("22-2222222")
