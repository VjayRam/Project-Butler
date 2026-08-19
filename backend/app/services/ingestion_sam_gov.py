# backend/app/services/ingestion_sam_gov.py
"""SAM.gov Assistance Listings ingestion.

NOTE on the response schema: SAM.gov's Assistance Listings API requires a
personal api_key tied to a SAM.gov account (see https://open.gsa.gov/api/assistance-listings-api/),
which this codebase has no way to obtain or test against. The endpoint URL,
query params, and required api_key below are taken directly from GSA's
published docs and verified as a real, routable endpoint. The exact JSON
field names parsed below (assistanceListingId/title/description/agency)
are a best-effort mapping based on the historical CFDA/Assistance-Listings
data dictionary and are UNVERIFIED against a live authenticated response.
If ingestion silently upserts opportunities with missing title/description
once a real SAM_GOV_API_KEY is configured, check the actual response shape
and adjust the field names in `_parse_item` accordingly.
"""
import logging
from datetime import datetime, date, timezone
import httpx
from sqlalchemy.ext.asyncio import AsyncSession
from app.config import get_settings
from app.services import dedup
from app.services.opportunity_upsert import upsert_opportunity

logger = logging.getLogger(__name__)

SOURCE_NAME = "sam_gov"
API_URL = "https://api.sam.gov/assistance-listings/v1/search"
PAGE_SIZE = 100

_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%Y-%m-%dT%H:%M:%S")

def _source_url(assistance_listing_id: str) -> str:
    return f"https://sam.gov/fal/{assistance_listing_id}"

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

def _first(item: dict, *keys: str):
    for key in keys:
        value = item.get(key)
        if value is not None:
            return value
    return None

def _parse_item(item: dict) -> dict | None:
    """Best-effort field mapping — see module docstring for the caveat."""
    listing_id = _first(item, "assistanceListingId", "programNumber", "id")
    title = _first(item, "title", "programTitle", "assistanceListingTitle")
    if not listing_id or not title:
        logger.warning("sam.gov item missing id or title, skipping: keys=%s", list(item.keys()))
        return None
    agency = _first(item, "publisherAgency", "federalAgency", "agencyName")
    if isinstance(agency, dict):
        agency = agency.get("name") or agency.get("agencyName")
    return {
        "id": listing_id,
        "title": title,
        "agency": agency,
        "description": _first(item, "description", "objectives", "programDescription"),
        "updated": _first(item, "updatedDate", "lastUpdatedDate", "publishedDate"),
    }

async def sync_sam_gov(session: AsyncSession, http_client: httpx.AsyncClient) -> int:
    api_key = get_settings().sam_gov_api_key
    if not api_key:
        logger.warning("SAM_GOV_API_KEY not configured, skipping SAM.gov sync")
        return 0

    last_synced = await dedup.get_last_synced_at(session, SOURCE_NAME)
    params: dict = {"api_key": api_key, "pageSize": PAGE_SIZE, "pageNumber": 0, "status": "Active"}
    if last_synced:
        params["publishedDateFrom"] = last_synced.strftime("%Y-%m-%d")

    resp = await http_client.get(API_URL, params=params, timeout=30)
    resp.raise_for_status()
    body = resp.json()
    raw_listings = body if isinstance(body, list) else body.get("assistanceListings") or body.get("data") or []

    count = 0
    max_updated: date | None = None
    for raw in raw_listings:
        parsed = _parse_item(raw)
        if parsed is None:
            continue

        updated = _parse_date(parsed["updated"])
        if updated and (max_updated is None or updated > max_updated):
            max_updated = updated

        _, created = await upsert_opportunity(session, _source_url(parsed["id"]), {
            "source_type": "structured_feed",
            "funder_type": "government",
            "funder_name": parsed["agency"],
            "title": parsed["title"],
            "description": parsed["description"],
        })
        if created:
            count += 1

    cursor = _next_cursor(raw_listings, max_updated, last_synced)
    if cursor is not None:
        await dedup.set_last_synced_at(session, SOURCE_NAME, cursor)
    return count

def _next_cursor(listings: list, max_updated: date | None, last_synced: datetime | None) -> datetime | None:
    """Advance the cursor only as far as we can prove we processed.

    A full page back means the `pageSize=PAGE_SIZE` cap probably truncated the
    window, so we move the cursor only to the newest updated date actually seen
    (or not at all if none was parseable) rather than to "now". The next run
    re-reads the remainder; upserts make the overlap harmless.
    """
    if len(listings) < PAGE_SIZE:
        return datetime.now(timezone.utc)
    if max_updated is not None:
        return datetime.combine(max_updated, datetime.min.time(), tzinfo=timezone.utc)
    return last_synced
