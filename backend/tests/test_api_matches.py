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

@pytest.mark.asyncio
async def test_update_match_status_rejects_unknown_status(monkeypatch):
    """I8: an out-of-range status must 422 at the schema, not 500 on the DB CHECK."""
    from app.api import matches as matches_module
    update = AsyncMock(return_value=True)
    monkeypatch.setattr(matches_module, "update_match_status", update)

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.patch(f"/matches/{uuid.uuid4()}", json={"status": "banana"})

    assert resp.status_code == 422
    update.assert_not_awaited()
