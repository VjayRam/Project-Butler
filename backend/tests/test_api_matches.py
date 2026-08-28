import pytest
import uuid
from datetime import date, datetime, timezone
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock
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
async def test_get_me_matches_returns_ranked_results_for_resolved_ngo(monkeypatch):
    from app.api import matches as matches_module

    ngo_id = uuid.uuid4()
    match_row = {
        "id": uuid.uuid4(), "opportunity_id": uuid.uuid4(), "fit_score": 90,
        "rationale": "Great fit", "status": "new", "updated_at": datetime.now(timezone.utc),
        "opportunity_title": "Water Access Grant", "funder_name": "Example Fund",
        "funder_type": "corporate", "source_url": "https://example.org/grant",
        "deadline": date(2026, 12, 1), "source_type": "ai_research",
    }
    monkeypatch.setattr(matches_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    list_fn = AsyncMock(return_value=([match_row], 42))
    monkeypatch.setattr(matches_module, "list_matches_for_ngo", list_fn)
    app.dependency_overrides[matches_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            "/ngos/me/matches?sort=deadline&limit=15&offset=15&funder_type=government",
            headers={"Authorization": "Bearer fake"},
        )

    app.dependency_overrides.clear()
    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 42
    assert body["items"][0]["fit_score"] == 90
    assert body["items"][0]["opportunity_title"] == "Water Access Grant"
    assert body["items"][0]["deadline"] == "2026-12-01"
    assert body["items"][0]["funder_type"] == "corporate"
    assert body["items"][0]["source_url"] == "https://example.org/grant"
    assert body["items"][0]["source_type"] == "ai_research"
    list_fn.assert_awaited_once_with(
        ngo_id, sort="deadline", limit=15, offset=15, funder_type="government"
    )

@pytest.mark.asyncio
async def test_patch_match_requires_auth():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(f"/matches/{uuid.uuid4()}", json={"status": "applied"})
    assert resp.status_code == 401

@pytest.mark.asyncio
async def test_patch_match_404_when_no_profile_for_caller(monkeypatch):
    from app.api import matches as matches_module
    monkeypatch.setattr(matches_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=None))
    app.dependency_overrides[matches_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(
            f"/matches/{uuid.uuid4()}", json={"status": "applied"}, headers={"Authorization": "Bearer fake"}
        )

    app.dependency_overrides.clear()
    assert resp.status_code == 404

@pytest.mark.asyncio
async def test_patch_match_rejects_match_not_owned_by_caller(monkeypatch):
    from app.api import matches as matches_module
    caller_ngo_id = uuid.uuid4()
    other_ngo_id = uuid.uuid4()
    match_id = uuid.uuid4()

    monkeypatch.setattr(matches_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=caller_ngo_id))
    monkeypatch.setattr(matches_module, "get_match_owner_ngo_id", AsyncMock(return_value=other_ngo_id))
    update = AsyncMock(return_value=True)
    monkeypatch.setattr(matches_module, "update_match_status", update)
    app.dependency_overrides[matches_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(
            f"/matches/{match_id}", json={"status": "reviewed"}, headers={"Authorization": "Bearer fake"}
        )

    app.dependency_overrides.clear()
    assert resp.status_code == 404
    update.assert_not_awaited()

@pytest.mark.asyncio
async def test_patch_match_rejects_nonexistent_match(monkeypatch):
    from app.api import matches as matches_module
    caller_ngo_id = uuid.uuid4()

    monkeypatch.setattr(matches_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=caller_ngo_id))
    monkeypatch.setattr(matches_module, "get_match_owner_ngo_id", AsyncMock(return_value=None))
    update = AsyncMock(return_value=True)
    monkeypatch.setattr(matches_module, "update_match_status", update)
    app.dependency_overrides[matches_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(
            f"/matches/{uuid.uuid4()}", json={"status": "reviewed"}, headers={"Authorization": "Bearer fake"}
        )

    app.dependency_overrides.clear()
    assert resp.status_code == 404
    update.assert_not_awaited()

@pytest.mark.asyncio
async def test_update_match_status(monkeypatch):
    from app.api import matches as matches_module
    ngo_id = uuid.uuid4()
    match_id = uuid.uuid4()
    monkeypatch.setattr(matches_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(matches_module, "get_match_owner_ngo_id", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(matches_module, "update_match_status", AsyncMock(return_value=True))
    app.dependency_overrides[matches_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(
            f"/matches/{match_id}", json={"status": "applied"}, headers={"Authorization": "Bearer fake"}
        )

    app.dependency_overrides.clear()
    assert resp.status_code == 200

@pytest.mark.asyncio
async def test_update_match_status_rejects_unknown_status(monkeypatch):
    """I8: an out-of-range status must 422 at the schema, not 500 on the DB CHECK."""
    from app.api import matches as matches_module
    ngo_id = uuid.uuid4()
    match_id = uuid.uuid4()
    monkeypatch.setattr(matches_module, "get_ngo_id_for_auth_user", AsyncMock(return_value=ngo_id))
    monkeypatch.setattr(matches_module, "get_match_owner_ngo_id", AsyncMock(return_value=ngo_id))
    update = AsyncMock(return_value=True)
    monkeypatch.setattr(matches_module, "update_match_status", update)
    app.dependency_overrides[matches_module.get_current_user_id] = lambda: uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(
            f"/matches/{match_id}", json={"status": "banana"}, headers={"Authorization": "Bearer fake"}
        )

    app.dependency_overrides.clear()
    assert resp.status_code == 422
    update.assert_not_awaited()
