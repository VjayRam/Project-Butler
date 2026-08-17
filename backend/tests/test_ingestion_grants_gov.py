# backend/tests/test_ingestion_grants_gov.py
import pytest
import respx
import httpx
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from app.services.ingestion_grants_gov import sync_grants_gov

@pytest.mark.asyncio
@respx.mock
async def test_sync_grants_gov_upserts_new_opportunities(monkeypatch):
    respx.post("https://api.grants.gov/v1/api/search2").mock(
        return_value=httpx.Response(200, json={
            "data": {
                "oppHits": [
                    {
                        "id": "GG-123",
                        "title": "Clean Water Initiative Grant",
                        "agencyName": "EPA",
                        "closeDate": "2026-12-01",
                        "description": "Funding for clean water projects",
                    }
                ]
            }
        })
    )

    from app.services import dedup
    monkeypatch.setattr(dedup, "get_last_synced_at", AsyncMock(return_value=None))
    monkeypatch.setattr(dedup, "set_last_synced_at", AsyncMock())

    session = AsyncMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = None
    session.execute.return_value = result

    async with httpx.AsyncClient() as client:
        count = await sync_grants_gov(session, client)

    assert count == 1
    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert "GG-123" in added.source_url
    assert added.source_type == "structured_feed"
