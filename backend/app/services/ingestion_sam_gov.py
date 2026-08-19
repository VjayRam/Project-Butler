# backend/app/services/ingestion_sam_gov.py
import logging
from datetime import datetime, date, timezone
import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from app.services import dedup
from app.services.opportunity_upsert import upsert_opportunity

logger = logging.getLogger(__name__)

SOURCE_NAME = "sam_gov"
API_URL = "https://api.sam.gov/prod/assistancelisting/v2/search"
PAGE_SIZE = 100

_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%dT%H:%M:%S")

def _source_url(program_number: str) -> str:
    return f"https://sam.gov/fal/{program_number}"

def _parse_date(value) -> date | None:
    if not value:
        return None
    text = str(value).replace("Z", "").split(".")[0]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except (ValueError, TypeError):
            continue
    logger.warning("could not parse sam.gov date %r", value)
    return None

async def sync_sam_gov(session: AsyncSession, http_client: httpx.AsyncClient) -> int:
    last_synced = await dedup.get_last_synced_at(session, SOURCE_NAME)
    params: dict = {"limit": PAGE_SIZE}
    if last_synced:
        params["updatedFrom"] = last_synced.strftime("%m/%d/%Y")

    resp = await http_client.get(API_URL, params=params, timeout=30)
    resp.raise_for_status()
    listings = resp.json().get("assistanceListings", [])

    count = 0
    max_updated: date | None = None
    for item in listings:
        updated = _parse_date(item.get("updatedDate") or item.get("lastUpdatedDate"))
        if updated and (max_updated is None or updated > max_updated):
            max_updated = updated

        _, created = await upsert_opportunity(session, _source_url(item["programNumber"]), {
            "source_type": "structured_feed",
            "funder_type": "government",
            "funder_name": item.get("publisherAgency"),
            "title": item["title"],
            "description": item.get("description"),
        })
        if created:
            count += 1

    cursor = _next_cursor(listings, max_updated, last_synced)
    if cursor is not None:
        await dedup.set_last_synced_at(session, SOURCE_NAME, cursor)
    return count

def _next_cursor(listings: list, max_updated: date | None, last_synced: datetime | None) -> datetime | None:
    """Advance the cursor only as far as we can prove we processed.

    A full page back means the `limit=PAGE_SIZE` cap probably truncated the
    window, so we move the cursor only to the newest updated date actually seen
    (or not at all if none was parseable) rather than to "now". The next run
    re-reads the remainder; upserts make the overlap harmless.
    """
    if len(listings) < PAGE_SIZE:
        return datetime.now(timezone.utc)
    if max_updated is not None:
        return datetime.combine(max_updated, datetime.min.time(), tzinfo=timezone.utc)
    return last_synced
