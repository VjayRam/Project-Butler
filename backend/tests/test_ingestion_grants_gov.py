# backend/tests/test_ingestion_grants_gov.py
import pytest
import respx
import httpx
from datetime import date, datetime, timezone
from unittest.mock import AsyncMock
from app.services import ingestion_grants_gov
from app.services.ingestion_grants_gov import sync_grants_gov


def _mock_api(hits):
    respx.post("https://api.grants.gov/v1/api/search2").mock(
        return_value=httpx.Response(200, json={"data": {"oppHits": hits}})
    )


@pytest.mark.asyncio
@respx.mock
async def test_sync_grants_gov_upserts_new_opportunities(monkeypatch):
    _mock_api([
        {
            "id": "GG-123",
            "title": "Clean Water Initiative Grant",
            "agencyName": "EPA",
            "closeDate": "2026-12-01",
            "postedDate": "2026-08-01",
            "description": "Funding for clean water projects",
        }
    ])

    from app.services import dedup
    monkeypatch.setattr(dedup, "get_last_synced_at", AsyncMock(return_value=None))
    set_cursor = AsyncMock()
    monkeypatch.setattr(dedup, "set_last_synced_at", set_cursor)

    upsert = AsyncMock(return_value=("opp-id", True))
    monkeypatch.setattr(ingestion_grants_gov, "upsert_opportunity", upsert)

    session = AsyncMock()
    async with httpx.AsyncClient() as client:
        count = await sync_grants_gov(session, client)

    assert count == 1
    upsert.assert_awaited_once()
    _, url, fields = upsert.await_args[0]
    assert "GG-123" in url
    assert fields["source_type"] == "structured_feed"
    assert fields["deadline"] == date(2026, 12, 1)
    # C1: partial page -> cursor advances to "now"
    assert set_cursor.await_args[0][2] is not None


@pytest.mark.asyncio
@respx.mock
async def test_sync_grants_gov_writes_description_embedding(monkeypatch):
    """C1: the real upsert path must populate description_embedding."""
    _mock_api([
        {
            "id": "GG-123",
            "title": "Clean Water Initiative Grant",
            "agencyName": "EPA",
            "description": "Funding for clean water projects",
        }
    ])

    from app.services import dedup
    monkeypatch.setattr(dedup, "get_last_synced_at", AsyncMock(return_value=None))
    monkeypatch.setattr(dedup, "set_last_synced_at", AsyncMock())

    captured = {}

    from sqlalchemy.dialects import postgresql

    async def fake_execute(stmt, *a, **kw):
        captured["params"] = stmt.compile(dialect=postgresql.dialect()).params
        raise AssertionError("stop-after-capture")

    session = AsyncMock()
    session.execute = fake_execute

    async with httpx.AsyncClient() as client:
        with pytest.raises(AssertionError):
            await sync_grants_gov(session, client)

    embedding = captured["params"]["description_embedding"]
    assert len(embedding) == 384
    assert any(v != 0.0 for v in embedding)


@pytest.mark.asyncio
@respx.mock
async def test_sync_grants_gov_does_not_skip_past_a_full_page(monkeypatch):
    """I6: a full page means records were probably truncated, so the cursor may
    only advance to the newest postedDate actually processed, never to now."""
    hits = [
        {
            "id": f"GG-{i}",
            "title": f"Grant {i}",
            "postedDate": "2026-08-05",
        }
        for i in range(ingestion_grants_gov.PAGE_SIZE)
    ]
    _mock_api(hits)

    from app.services import dedup
    previous = datetime(2026, 8, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(dedup, "get_last_synced_at", AsyncMock(return_value=previous))
    set_cursor = AsyncMock()
    monkeypatch.setattr(dedup, "set_last_synced_at", set_cursor)
    monkeypatch.setattr(
        ingestion_grants_gov, "upsert_opportunity", AsyncMock(return_value=("id", True))
    )

    session = AsyncMock()
    async with httpx.AsyncClient() as client:
        await sync_grants_gov(session, client)

    cursor = set_cursor.await_args[0][2]
    assert cursor == datetime(2026, 8, 5, tzinfo=timezone.utc)
    assert cursor < datetime.now(timezone.utc)


@pytest.mark.asyncio
@respx.mock
async def test_sync_grants_gov_leaves_cursor_when_full_page_has_no_dates(monkeypatch):
    hits = [{"id": f"GG-{i}", "title": f"Grant {i}"} for i in range(ingestion_grants_gov.PAGE_SIZE)]
    _mock_api(hits)

    from app.services import dedup
    monkeypatch.setattr(dedup, "get_last_synced_at", AsyncMock(return_value=None))
    set_cursor = AsyncMock()
    monkeypatch.setattr(dedup, "set_last_synced_at", set_cursor)
    monkeypatch.setattr(
        ingestion_grants_gov, "upsert_opportunity", AsyncMock(return_value=("id", True))
    )

    session = AsyncMock()
    async with httpx.AsyncClient() as client:
        await sync_grants_gov(session, client)

    set_cursor.assert_not_awaited()
