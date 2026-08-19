import pytest
import uuid
from datetime import date, datetime, timezone
from httpx import AsyncClient, ASGITransport
from unittest.mock import AsyncMock, MagicMock
from app.main import app

@pytest.mark.asyncio
async def test_list_matches_returns_ranked_results(monkeypatch):
    from app.api import matches as matches_module

    match_row = {
        "id": uuid.uuid4(), "opportunity_id": uuid.uuid4(), "fit_score": 90,
        "rationale": "Great fit", "status": "new", "updated_at": datetime.now(timezone.utc),
        "opportunity_title": "Water Access Grant", "funder_name": "Example Fund",
        "funder_type": "corporate", "source_url": "https://example.org/grant",
        "deadline": date(2026, 12, 1),
    }
    monkeypatch.setattr(
        matches_module, "list_matches_for_ngo", AsyncMock(return_value=([match_row], 42))
    )

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(f"/ngos/{uuid.uuid4()}/matches")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 42
    assert body["items"][0]["fit_score"] == 90
    assert body["items"][0]["opportunity_title"] == "Water Access Grant"
    assert body["items"][0]["deadline"] == "2026-12-01"
    assert body["items"][0]["funder_type"] == "corporate"
    assert body["items"][0]["source_url"] == "https://example.org/grant"

@pytest.mark.asyncio
async def test_list_matches_passes_sort_limit_offset_funder_type_through(monkeypatch):
    from app.api import matches as matches_module

    list_fn = AsyncMock(return_value=([], 0))
    monkeypatch.setattr(matches_module, "list_matches_for_ngo", list_fn)
    ngo_id = uuid.uuid4()

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        resp = await client.get(
            f"/ngos/{ngo_id}/matches?sort=deadline&limit=15&offset=15&funder_type=government"
        )

    assert resp.status_code == 200
    list_fn.assert_awaited_once_with(
        ngo_id, sort="deadline", limit=15, offset=15, funder_type="government"
    )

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
