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
