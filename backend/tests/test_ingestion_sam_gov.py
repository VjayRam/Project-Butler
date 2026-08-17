# backend/tests/test_ingestion_sam_gov.py
import pytest
import respx
import httpx
from unittest.mock import AsyncMock, MagicMock
from app.services.ingestion_sam_gov import sync_sam_gov

@pytest.mark.asyncio
@respx.mock
async def test_sync_sam_gov_upserts_new_opportunities(monkeypatch):
    respx.get("https://api.sam.gov/prod/assistancelisting/v2/search").mock(
        return_value=httpx.Response(200, json={
            "assistanceListings": [
                {
                    "programNumber": "93.123",
                    "title": "Community Health Assistance",
                    "publisherAgency": "HHS",
                    "description": "Funding for community health programs",
                }
            ]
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
        count = await sync_sam_gov(session, client)

    assert count == 1
    session.add.assert_called_once()
    added = session.add.call_args[0][0]
    assert "93.123" in added.source_url
