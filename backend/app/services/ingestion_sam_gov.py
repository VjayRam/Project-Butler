# backend/app/services/ingestion_sam_gov.py
from datetime import datetime, timezone
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import Opportunity
from app.services import dedup

SOURCE_NAME = "sam_gov"
API_URL = "https://api.sam.gov/prod/assistancelisting/v2/search"

def _source_url(program_number: str) -> str:
    return f"https://sam.gov/fal/{program_number}"

async def sync_sam_gov(session: AsyncSession, http_client: httpx.AsyncClient) -> int:
    last_synced = await dedup.get_last_synced_at(session, SOURCE_NAME)
    params: dict = {"limit": 100}
    if last_synced:
        params["updatedFrom"] = last_synced.strftime("%m/%d/%Y")

    resp = await http_client.get(API_URL, params=params, timeout=30)
    resp.raise_for_status()
    listings = resp.json().get("assistanceListings", [])

    count = 0
    for item in listings:
        url = _source_url(item["programNumber"])
        result = await session.execute(select(Opportunity).where(Opportunity.source_url == url))
        existing = result.scalar_one_or_none()

        if existing is None:
            session.add(Opportunity(
                source_url=url,
                source_type="structured_feed",
                funder_name=item.get("publisherAgency"),
                title=item["title"],
                description=item.get("description"),
            ))
            count += 1
        else:
            existing.title = item["title"]
            existing.description = item.get("description")

    await dedup.set_last_synced_at(session, SOURCE_NAME, datetime.now(timezone.utc))
    return count
