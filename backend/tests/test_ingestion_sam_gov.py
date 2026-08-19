# backend/tests/test_ingestion_sam_gov.py
import pytest
import respx
import httpx
from datetime import datetime, timezone
from unittest.mock import AsyncMock
from sqlalchemy.dialects import postgresql
from app.services import ingestion_sam_gov
from app.services.ingestion_sam_gov import sync_sam_gov


def _mock_api(listings):
    respx.get("https://api.sam.gov/assistance-listings/v1/search").mock(
        return_value=httpx.Response(200, json={"assistanceListings": listings})
    )


LISTING = {
    "assistanceListingId": "93.123",
    "title": "Community Health Assistance",
    "publisherAgency": "HHS",
    "description": "Funding for community health programs",
}


@pytest.mark.asyncio
@respx.mock
async def test_sync_sam_gov_upserts_new_opportunities(monkeypatch):
    _mock_api([LISTING])

    from app.services import dedup
    monkeypatch.setattr(dedup, "get_last_synced_at", AsyncMock(return_value=None))
    monkeypatch.setattr(dedup, "set_last_synced_at", AsyncMock())

    upsert = AsyncMock(return_value=("opp-id", True))
    monkeypatch.setattr(ingestion_sam_gov, "upsert_opportunity", upsert)

    session = AsyncMock()
    async with httpx.AsyncClient() as client:
        count = await sync_sam_gov(session, client)

    assert count == 1
    _, url, fields = upsert.await_args[0]
    assert "93.123" in url
    assert fields["title"] == "Community Health Assistance"


@pytest.mark.asyncio
@respx.mock
async def test_sync_sam_gov_writes_description_embedding(monkeypatch):
    """C1: the real upsert path must populate description_embedding."""
    _mock_api([LISTING])

    from app.services import dedup
    monkeypatch.setattr(dedup, "get_last_synced_at", AsyncMock(return_value=None))
    monkeypatch.setattr(dedup, "set_last_synced_at", AsyncMock())

    captured = {}

    async def fake_execute(stmt, *a, **kw):
        captured["params"] = stmt.compile(dialect=postgresql.dialect()).params
        raise AssertionError("stop-after-capture")

    session = AsyncMock()
    session.execute = fake_execute

    async with httpx.AsyncClient() as client:
        with pytest.raises(AssertionError):
            await sync_sam_gov(session, client)

    embedding = captured["params"]["description_embedding"]
    assert len(embedding) == 384
    assert any(v != 0.0 for v in embedding)


@pytest.mark.asyncio
@respx.mock
async def test_sync_sam_gov_does_not_skip_past_a_full_page(monkeypatch):
    """I6: with a full page, the cursor may only advance to the newest
    updatedDate processed, not to 'now'."""
    _mock_api([
        {**LISTING, "assistanceListingId": f"93.{i}", "updatedDate": "2026-08-05"}
        for i in range(ingestion_sam_gov.PAGE_SIZE)
    ])

    from app.services import dedup
    monkeypatch.setattr(
        dedup, "get_last_synced_at", AsyncMock(return_value=datetime(2026, 8, 1, tzinfo=timezone.utc))
    )
    set_cursor = AsyncMock()
    monkeypatch.setattr(dedup, "set_last_synced_at", set_cursor)
    monkeypatch.setattr(
        ingestion_sam_gov, "upsert_opportunity", AsyncMock(return_value=("id", True))
    )

    session = AsyncMock()
    async with httpx.AsyncClient() as client:
        await sync_sam_gov(session, client)

    assert set_cursor.await_args[0][2] == datetime(2026, 8, 5, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_sync_sam_gov_skips_when_no_api_key_configured(monkeypatch):
    """SAM.gov's Assistance Listings API requires a personal api_key; without
    one, sync must no-op rather than firing an unauthenticated request that
    the API gateway 404s (not a clean 401), which would otherwise raise."""
    monkeypatch.delenv("SAM_GOV_API_KEY", raising=False)
    from app.config import get_settings
    get_settings.cache_clear()

    upsert = AsyncMock()
    monkeypatch.setattr(ingestion_sam_gov, "upsert_opportunity", upsert)

    session = AsyncMock()
    async with httpx.AsyncClient() as client:
        count = await sync_sam_gov(session, client)

    assert count == 0
    upsert.assert_not_awaited()
