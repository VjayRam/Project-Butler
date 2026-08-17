# backend/app/services/ingestion_grants_gov.py
from datetime import datetime, date, timezone
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import Opportunity
from app.services import dedup

SOURCE_NAME = "grants_gov"
API_URL = "https://api.grants.gov/v1/api/search2"

def _source_url(opp_id: str) -> str:
    return f"https://www.grants.gov/search-results-detail/{opp_id}"

async def sync_grants_gov(session: AsyncSession, http_client: httpx.AsyncClient) -> int:
    last_synced = await dedup.get_last_synced_at(session, SOURCE_NAME)
    payload: dict = {"rows": 100}
    if last_synced:
        payload["postedFrom"] = last_synced.strftime("%m/%d/%Y")

    resp = await http_client.post(API_URL, json=payload, timeout=30)
    resp.raise_for_status()
    hits = resp.json().get("data", {}).get("oppHits", [])

    count = 0
    for hit in hits:
        url = _source_url(hit["id"])
        result = await session.execute(select(Opportunity).where(Opportunity.source_url == url))
        existing = result.scalar_one_or_none()

        close_date = None
        if hit.get("closeDate"):
            close_date = datetime.strptime(hit["closeDate"], "%Y-%m-%d").date()

        if existing is None:
            session.add(Opportunity(
                source_url=url,
                source_type="structured_feed",
                funder_name=hit.get("agencyName"),
                title=hit["title"],
                description=hit.get("description"),
                deadline=close_date,
            ))
            count += 1
        else:
            existing.title = hit["title"]
            existing.deadline = close_date
            existing.description = hit.get("description")

    await dedup.set_last_synced_at(session, SOURCE_NAME, datetime.now(timezone.utc))
    return count
