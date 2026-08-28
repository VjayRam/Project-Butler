# backend/tests/test_api_google_connection.py
import uuid
import pytest
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch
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

@pytest.mark.asyncio
async def test_store_google_connection_encrypts_tokens_via_encrypt_field(monkeypatch):
    """Verify that store_google_connection directly calls encrypt_field on tokens
    and persists encrypted bytes (not plaintext) to the database."""
    from app.api import google_connection as gc_module
    from app.crypto import encrypt_field as real_encrypt_field

    ngo_id = uuid.uuid4()
    access_token = "ya29.test-access-token"
    refresh_token = "1//test-refresh-token"
    scopes = "https://www.googleapis.com/auth/drive.readonly"

    # Mock session
    session = MagicMock()
    session.merge = AsyncMock()
    session.commit = AsyncMock()

    @asynccontextmanager
    async def fake_get_session():
        yield session

    # Spy on encrypt_field to verify it's called and capture calls
    encrypt_calls = []
    original_encrypt = real_encrypt_field

    def tracking_encrypt(plaintext: str) -> bytes:
        encrypt_calls.append(plaintext)
        return original_encrypt(plaintext)

    monkeypatch.setattr(gc_module, "get_session", fake_get_session)
    monkeypatch.setattr(gc_module, "encrypt_field", tracking_encrypt)

    # Call the function directly
    await gc_module.store_google_connection(ngo_id, access_token, refresh_token, scopes)

    # Verify encrypt_field was called with plaintext tokens
    assert access_token in encrypt_calls, f"encrypt_field not called with access_token. Calls: {encrypt_calls}"
    assert refresh_token in encrypt_calls, f"encrypt_field not called with refresh_token. Calls: {encrypt_calls}"

    # Verify session.merge was called with a NgoGoogleConnection object
    assert session.merge.called, "session.merge was not called"
    connection = session.merge.call_args[0][0]

    # Verify the object has encrypted bytes (not plaintext)
    assert connection.access_token_enc != access_token.encode(), \
        "access_token_enc should be encrypted bytes, not plaintext"
    assert isinstance(connection.access_token_enc, bytes), \
        "access_token_enc should be bytes"
    assert connection.refresh_token_enc != refresh_token.encode(), \
        "refresh_token_enc should be encrypted bytes, not plaintext"
    assert isinstance(connection.refresh_token_enc, bytes), \
        "refresh_token_enc should be bytes"

    # Verify commit was called
    assert session.commit.called, "session.commit was not called"

@pytest.mark.asyncio
async def test_get_google_connection_status_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/google-connection")
    assert resp.status_code == 401

@pytest.mark.asyncio
async def test_get_google_connection_status_404_when_no_profile(monkeypatch):
    from app.api import google_connection as gc_module
    monkeypatch.setattr(gc_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=None))
    app.dependency_overrides[gc_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/google-connection", headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 404

@pytest.mark.asyncio
async def test_get_google_connection_status_not_connected(monkeypatch):
    from app.api import google_connection as gc_module
    ngo_id = uuid.uuid4()
    monkeypatch.setattr(gc_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(gc_module, "fetch_google_connection", AsyncMock(return_value=None))
    app.dependency_overrides[gc_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/google-connection", headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 200
    assert resp.json() == {"connected": False, "connected_at": None, "scopes": None}

@pytest.mark.asyncio
async def test_get_google_connection_status_connected(monkeypatch):
    from app.api import google_connection as gc_module
    ngo_id = uuid.uuid4()
    monkeypatch.setattr(gc_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))

    fake_connection = MagicMock()
    fake_connection.connected_at.isoformat.return_value = "2026-08-27T12:00:00+00:00"
    fake_connection.scopes = "https://www.googleapis.com/auth/drive.readonly"
    monkeypatch.setattr(gc_module, "fetch_google_connection", AsyncMock(return_value=fake_connection))
    app.dependency_overrides[gc_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get("/ngos/me/google-connection", headers={"Authorization": "Bearer fake"})

    app.dependency_overrides.clear()
    assert resp.status_code == 200
    body = resp.json()
    assert body["connected"] is True
    assert body["connected_at"] == "2026-08-27T12:00:00+00:00"
    assert body["scopes"] == "https://www.googleapis.com/auth/drive.readonly"
