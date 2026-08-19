# backend/app/services/ingestion_grants_gov.py
import logging
from datetime import datetime, date, timezone
import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from app.services import dedup
from app.services.opportunity_upsert import upsert_opportunity

logger = logging.getLogger(__name__)

SOURCE_NAME = "grants_gov"
API_URL = "https://api.grants.gov/v1/api/search2"
PAGE_SIZE = 100

_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y")

def _source_url(opp_id: str) -> str:
    return f"https://www.grants.gov/search-results-detail/{opp_id}"

def _parse_date(value) -> date | None:
    if not value:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date()
        except (ValueError, TypeError):
            continue
    logger.warning("could not parse grants.gov date %r", value)
    return None

async def sync_grants_gov(session: AsyncSession, http_client: httpx.AsyncClient) -> int:
    last_synced = await dedup.get_last_synced_at(session, SOURCE_NAME)
    payload: dict = {"rows": PAGE_SIZE}
    if last_synced:
        payload["postedFrom"] = last_synced.strftime("%m/%d/%Y")

    resp = await http_client.post(API_URL, json=payload, timeout=30)
    resp.raise_for_status()
    hits = resp.json().get("data", {}).get("oppHits", [])

    count = 0
    max_posted: date | None = None
    for hit in hits:
        close_date = _parse_date(hit.get("closeDate"))
        posted_date = _parse_date(hit.get("postedDate") or hit.get("openDate"))
        if posted_date and (max_posted is None or posted_date > max_posted):
            max_posted = posted_date

        _, created = await upsert_opportunity(session, _source_url(hit["id"]), {
            "source_type": "structured_feed",
            "funder_type": "government",
            "funder_name": hit.get("agencyName"),
            "title": hit["title"],
            "description": hit.get("description"),
            "deadline": close_date,
        })
        if created:
            count += 1

    cursor = _next_cursor(hits, max_posted, last_synced)
    if cursor is not None:
        await dedup.set_last_synced_at(session, SOURCE_NAME, cursor)
    return count

def _next_cursor(hits: list, max_posted: date | None, last_synced: datetime | None) -> datetime | None:
    """Advance the sync cursor only as far as we can prove we processed.

    The API is queried with a single `rows=PAGE_SIZE` page. If we got a full
    page back, more records for this window almost certainly exist, so jumping
    the cursor to "now" would silently drop them forever. In that case we move
    the cursor only to the newest posted date actually seen in the batch (and
    leave it untouched if no batch date was parseable), so the next run re-reads
    the remainder. Upserts make the overlap harmless.

    Returns None when the cursor must not move at all.
    """
    if len(hits) < PAGE_SIZE:
        return datetime.now(timezone.utc)
    if max_posted is not None:
        return datetime.combine(max_posted, datetime.min.time(), tzinfo=timezone.utc)
    return last_synced
