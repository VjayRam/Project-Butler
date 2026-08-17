# backend/app/services/dedup.py
import hashlib
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.opportunity import SeenUrl, SourceSyncState

# Query params that only ever carry campaign/click attribution, never meaning.
_TRACKING_PARAMS = {
    "gclid", "fbclid", "msclkid", "yclid", "igshid",
    "mc_cid", "mc_eid", "_ga", "_gl", "vero_id", "s_kwcid",
}


def normalize_url(url: str) -> str:
    """Canonicalise a URL so `opportunities.source_url` is a stable unique key.

    Lowercases scheme + host, drops the default port, strips a trailing slash
    from the path, removes `utm_*` and other well-known tracking params, and
    drops the fragment. Path case, meaningful query params and their order are
    preserved because those can be semantically significant.
    """
    if not url:
        return url

    parts = urlsplit(url.strip())
    scheme = parts.scheme.lower()
    netloc = parts.netloc.lower()
    if (scheme == "http" and netloc.endswith(":80")) or (scheme == "https" and netloc.endswith(":443")):
        netloc = netloc.rsplit(":", 1)[0]

    path = parts.path
    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    kept = [
        (key, value)
        for key, value in parse_qsl(parts.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_PARAMS
    ]
    query = urlencode(kept)

    return urlunsplit((scheme, netloc, path, query, ""))


def hash_content(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

async def should_skip_url(session: AsyncSession, url: str, content: str) -> bool:
    url = normalize_url(url)
    new_hash = hash_content(content)
    result = await session.execute(select(SeenUrl).where(SeenUrl.url == url))
    existing = result.scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if existing is not None:
        unchanged = existing.content_hash == new_hash
        existing.content_hash = new_hash
        existing.last_checked_at = now
        if not unchanged:
            existing.last_seen_at = now
        return unchanged

    session.add(SeenUrl(url=url, content_hash=new_hash, last_seen_at=now, last_checked_at=now))
    return False

async def get_last_synced_at(session: AsyncSession, source_name: str) -> datetime | None:
    result = await session.execute(
        select(SourceSyncState.last_synced_at).where(SourceSyncState.source_name == source_name)
    )
    return result.scalar_one_or_none()

async def set_last_synced_at(session: AsyncSession, source_name: str, when: datetime) -> None:
    result = await session.execute(
        select(SourceSyncState).where(SourceSyncState.source_name == source_name)
    )
    state = result.scalar_one_or_none()
    if state is None:
        session.add(SourceSyncState(source_name=source_name, last_synced_at=when))
    else:
        state.last_synced_at = when
